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

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.documents import Document
from langchain_pinecone.vectorstores import Pinecone as PineconeVectorStore
from pinecone import Pinecone, ServerlessSpec
from dotenv import load_dotenv

load_dotenv(override=True)

from voice_agent.models import DocumentType

logger = logging.getLogger(__name__)

# Configuration from environment
CHUNK_SIZE = int(os.environ.get("RAG_CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.environ.get("RAG_CHUNK_OVERLAP", "200"))
PINECONE_API_KEY = os.environ.get("PINECONE_API_KEY", "")
PINECONE_INDEX_NAME = os.environ.get("PINECONE_INDEX_NAME", "voice-agent-kb")
PINECONE_CLOUD = os.environ.get("PINECONE_CLOUD", "aws")
PINECONE_REGION = os.environ.get("PINECONE_REGION", "us-east-1")
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "")


def get_pinecone_client() -> Pinecone:
    """Get Pinecone client"""
    if not PINECONE_API_KEY:
        raise ValueError("PINECONE_API_KEY not set")
    return Pinecone(api_key=PINECONE_API_KEY)


def ensure_index_exists(pc: Pinecone, index_name: str) -> None:
    """Ensure the Pinecone index exists with correct dimension"""
    target_dimension = 3072  # Gemini embedding-001 full dimension
    
    try:
        index_info = pc.describe_index(index_name)
        current_dimension = index_info.dimension
        
        if current_dimension != target_dimension:
            logger.warning(
                f"Index '{index_name}' has dimension {current_dimension}, "
                f"but need {target_dimension} for Gemini embeddings. "
                f"Deleting and recreating index..."
            )
            pc.delete_index(index_name)
            # Wait a moment for deletion
            import time
            time.sleep(2)
            raise Exception("Index deleted for recreation")
        
        logger.info(f"Pinecone index '{index_name}' exists with correct dimension")
        
    except Exception as e:
        if "not found" in str(e).lower() or "Index deleted" in str(e):
            logger.info(f"Creating Pinecone index: {index_name} with dimension {target_dimension}")
            pc.create_index(
                name=index_name,
                dimension=target_dimension,
                metric="cosine",
                spec=ServerlessSpec(cloud=PINECONE_CLOUD, region=PINECONE_REGION)
            )
        else:
            raise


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
    embeddings = GoogleGenerativeAIEmbeddings(
        google_api_key=GOOGLE_API_KEY,
        model="models/gemini-embedding-001",
        # Truncate to 768 dimensions to match existing index
        # Gemini embedding-001 outputs 3072 by default
        # Remove this if you recreate index with dimension=3072
        task_type="SEMANTIC_SIMILARITY"
    )
    
    namespace = _build_namespace(tenant_id, "codingtron")
    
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
                metadata=doc_metadata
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


if __name__ == "__main__":
    import asyncio

    ## Example 1: Ingest documents
    print("=" * 50)
    print("EXAMPLE 1: Ingesting documents")
    print("=" * 50)
    
    # result = asyncio.run(ingest_documents(
    #     tenant_id='default',
    #     sources=['codingtron.txt'],
    #     source_tag='codingtron'
    # ))
    # print(f"Ingestion result: {result}")

    # Test listing namespaces
    print("\n" + "=" * 50)
    print("Listing namespaces")
    print("=" * 50)
    namespaces = list_namespaces("default")
    print("Available namespaces:", namespaces)
    
    ## Example 2: Query knowledge base
    print("\n" + "=" * 50)
    print("EXAMPLE 2: Querying knowledge base")
    print("=" * 50)
    
    async def query_example():
        query = "What services does CodingTron provide?"
        print(f"Query: {query}")
        
        results = await query_knowledge_base(
            tenant_id='default',
            query=query,
            k=3,
            source_tag='codingtron'
        )
        
        print(f"\nFound {len(results)} results:")
        for i, result in enumerate(results, 1):
            print(f"\n--- Result {i} (Score: {result['score']:.3f}) ---")
            print(f"Source: {result['source']}")
            print(f"Content: {result['content'][:200]}...")
    
    asyncio.run(query_example())

