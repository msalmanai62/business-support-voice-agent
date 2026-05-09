"""
RAG (Retrieval Augmented Generation) functionality
Document ingestion and knowledge base querying using Pinecone
"""

import hashlib
import logging
import os
from functools import lru_cache
from typing import Optional, List, Dict, Any
from pathlib import Path

from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.documents import Document
from langchain_pinecone import PineconeVectorStore
from pinecone import Pinecone, ServerlessSpec

from voice_agent.models import DocumentType

logger = logging.getLogger(__name__)

# Configuration from environment
CHUNK_SIZE = int(os.environ.get("RAG_CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.environ.get("RAG_CHUNK_OVERLAP", "200"))
PINECONE_API_KEY = os.environ.get("PINECONE_API_KEY", "")
PINECONE_INDEX_NAME = os.environ.get("PINECONE_INDEX_NAME", "voice-agent-kb")
PINECONE_CLOUD = os.environ.get("PINECONE_CLOUD", "aws")
PINECONE_REGION = os.environ.get("PINECONE_REGION", "us-east-1")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")


def get_pinecone_client() -> Pinecone:
    """Get Pinecone client"""
    if not PINECONE_API_KEY:
        raise ValueError("PINECONE_API_KEY not set")
    return Pinecone(api_key=PINECONE_API_KEY)


def ensure_index_exists(pc: Pinecone, index_name: str) -> None:
    """Ensure the Pinecone index exists"""
    try:
        pc.describe_index(index_name)
        logger.info(f"Pinecone index '{index_name}' exists")
    except Exception:
        logger.info(f"Creating Pinecone index: {index_name}")
        pc.create_index(
            name=index_name,
            dimension=1536,  # OpenAI text-embedding-3-small
            metric="cosine",
            spec=ServerlessSpec(cloud=PINECONE_CLOUD, region=PINECONE_REGION)
        )


def _build_namespace(tenant_id: str, source_tag: Optional[str] = None) -> str:
    """Build namespace for vector store isolation"""
    if source_tag:
        return f"{tenant_id}:{source_tag}"
    return tenant_id


@lru_cache(maxsize=32)
def get_vector_store(tenant_id: str, source_tag: Optional[str] = None) -> PineconeVectorStore:
    """
    Get or create a Pinecone vector store for the tenant/source tag.
    Uses lru_cache so the same instance is reused within a process.
    """
    pc = get_pinecone_client()
    ensure_index_exists(pc, PINECONE_INDEX_NAME)
    
    index = pc.Index(PINECONE_INDEX_NAME)
    embeddings = OpenAIEmbeddings(
        api_key=OPENAI_API_KEY,
        model="text-embedding-3-small"
    )
    
    namespace = _build_namespace(tenant_id, source_tag)
    
    vector_store = PineconeVectorStore(
        embedding=embeddings,
        index=index,
        namespace=namespace,
    )
    
    logger.debug(f"[RAG] Initialized vector store for namespace={namespace}")
    return vector_store


def get_document_loader(file_path: str):
    """Get appropriate document loader based on file extension"""
    ext = Path(file_path).suffix.lower()
    
    if ext == ".pdf":
        return PyPDFLoader(file_path)
    elif ext == ".txt":
        return TextLoader(file_path)
    else:
        # Default to text loader
        return TextLoader(file_path)


def get_document_type(file_path: str) -> DocumentType:
    """Determine document type from file extension"""
    ext = Path(file_path).suffix.lower()
    
    if ext == ".pdf":
        return DocumentType.PDF
    elif ext == ".txt":
        return DocumentType.TXT
    elif ext == ".docx":
        return DocumentType.DOCX
    elif ext == ".md":
        return DocumentType.MARKDOWN
    else:
        return DocumentType.TXT


def compute_content_hash(content: str) -> str:
    """Compute SHA256 hash of content for deduplication"""
    return hashlib.sha256(content.encode('utf-8')).hexdigest()


async def ingest_documents(
    tenant_id: str,
    sources: List[str],
    source_tag: str = "uploaded_document",
    metadata: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Ingest documents into the knowledge base.
    
    Args:
        tenant_id: Unique identifier for the tenant
        sources: List of file paths to ingest
        source_tag: Tag to identify the source type of documents
        metadata: Additional metadata to attach to documents
        
    Returns:
        Dictionary with ingestion results
    """
    from voice_agent.db_operations import VoiceAgentDB
    
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        add_start_index=True,
    )
    
    all_docs: List[Document] = []
    processed_sources: List[str] = []
    failed_sources: List[str] = []
    
    db = VoiceAgentDB()
    
    for src in sources:
        try:
            # Load documents based on file type
            loader = get_document_loader(src)
            raw_docs = loader.load()
            
            # Compute full content hash for deduplication
            full_content = "\n\n".join([doc.page_content for doc in raw_docs])
            content_hash = compute_content_hash(full_content)
            
            # Check if document already exists
            existing = db.get_knowledge_document_by_hash(content_hash)
            if existing:
                logger.info(f"[Ingest] Skipping duplicate document: {src}")
                continue
            
            # Enrich metadata
            doc_metadata = metadata or {}
            for doc in raw_docs:
                doc.metadata.update({
                    "source": src,
                    "source_tag": source_tag,
                    "tenant_id": tenant_id,
                    "content_hash": content_hash,
                    **doc_metadata
                })
            
            # Split documents
            chunks = splitter.split_documents(raw_docs)
            all_docs.extend(chunks)
            processed_sources.append(src)
            
            # Store in database
            doc_type = get_document_type(src)
            kb_doc = db.add_knowledge_document(
                source=src,
                source_tag=source_tag,
                document_type=doc_type,
                content_hash=content_hash,
                title=Path(src).name,
                document_metadata=doc_metadata
            )
            
            # Prepare chunks for vector store
            chunk_data = []
            for i, chunk in enumerate(chunks):
                chunk_data.append({
                    'content': chunk.page_content,
                    'chunk_index': i,
                    'start_index': chunk.metadata.get('start_index'),
                    'end_index': chunk.metadata.get('end_index')
                })
            
            db.add_knowledge_chunks(kb_doc.id, chunk_data)
            
            logger.info(f"[Ingest] Processed {len(chunks)} chunks from '{src}'")
            
        except Exception as e:
            logger.error(f"[Ingest] Failed loading '{src}': {e}")
            failed_sources.append(src)
    
    # Store all chunks in vector store
    vectors_added = 0
    if all_docs:
        try:
            vector_store = get_vector_store(tenant_id, source_tag)
            vector_store.add_documents(all_docs)
            vectors_added = len(all_docs)
            
            logger.info(
                f"[Ingest] namespace={_build_namespace(tenant_id, source_tag)} "
                f"+{len(all_docs)} chunks from {len(processed_sources)} sources"
            )
        except Exception as e:
            logger.error(f"[Ingest] Failed to add to vector store: {e}")
    
    db.close()
    
    return {
        "chunks_added": vectors_added,
        "sources_processed": processed_sources,
        "sources_failed": failed_sources,
        "namespace": _build_namespace(tenant_id, source_tag)
    }


async def query_knowledge_base(
    tenant_id: str,
    query: str,
    k: int = 5,
    source_tag: Optional[str] = None,
    metadata_filters: Optional[Dict[str, Any]] = None,
    min_score: float = 0.7
) -> List[Dict[str, Any]]:
    """
    Query the knowledge base for relevant documents.
    
    Args:
        tenant_id: Unique identifier for the tenant
        query: Search query string
        k: Number of results to return
        source_tag: Filter by source type
        metadata_filters: Additional metadata filters
        min_score: Minimum similarity score threshold
        
    Returns:
        List of dictionaries with content, source, score, and metadata
    """
    namespace = _build_namespace(tenant_id, source_tag)
    
    try:
        vector_store = get_vector_store(tenant_id, source_tag)
        
        # Build filter dictionary
        filter_dict = {}
        if metadata_filters:
            filter_dict.update(metadata_filters)
        
        # Similarity search with relevance scores
        results = await vector_store.asimilarity_search_with_score(
            query=query,
            k=k,
            filter=filter_dict if filter_dict else None
        )
        
        # Format results and filter by score
        formatted_results = []
        for doc, score in results:
            if score >= min_score:
                formatted_results.append({
                    "content": doc.page_content,
                    "source": doc.metadata.get("source", "unknown"),
                    "source_tag": doc.metadata.get("source_tag", "unknown"),
                    "score": float(score),
                    "metadata": {k: v for k, v in doc.metadata.items() if k not in ['source', 'source_tag']}
                })
        
        return formatted_results
        
    except Exception as e:
        logger.error(f"[KB Query] namespace={namespace}: {e}")
        return []


def delete_document_from_kb(
    tenant_id: str,
    source: str,
    source_tag: Optional[str] = None
) -> bool:
    """
    Delete a document from the knowledge base.
    
    Args:
        tenant_id: Unique identifier for the tenant
        source: Source file path to delete
        source_tag: Source tag for filtering
        
    Returns:
        True if successful, False otherwise
    """
    try:
        pc = get_pinecone_client()
        index = pc.Index(PINECONE_INDEX_NAME)
        namespace = _build_namespace(tenant_id, source_tag)
        
        # Delete by metadata filter
        index.delete(
            namespace=namespace,
            filter={"source": source}
        )
        
        logger.info(f"[KB Delete] Deleted document {source} from namespace {namespace}")
        return True
        
    except Exception as e:
        logger.error(f"[KB Delete] Failed to delete {source}: {e}")
        return False


def list_namespaces(tenant_id: str) -> List[str]:
    """List all namespaces for a tenant"""
    try:
        pc = get_pinecone_client()
        index = pc.Index(PINECONE_INDEX_NAME)
        
        # Get index stats
        stats = index.describe_index_stats()
        namespaces = list(stats.namespaces.keys())
        
        # Filter for tenant namespaces
        tenant_namespaces = [ns for ns in namespaces if ns.startswith(f"{tenant_id}:")]
        
        return tenant_namespaces
        
    except Exception as e:
        logger.error(f"[KB List] Failed to list namespaces: {e}")
        return []
