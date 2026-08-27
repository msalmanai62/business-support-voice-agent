"""
RAG (Retrieval Augmented Generation) functionality
Document ingestion and knowledge base querying using Pinecone and Amazon Bedrock embeddings
All I/O bound blocking calls are run in thread pools using asyncio.to_thread to keep the event loop responsive.
"""

import asyncio
import hashlib
import logging
from typing import Optional, List, Dict, Any
from pathlib import Path

from langchain_aws import BedrockEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.documents import Document
from langchain_pinecone.vectorstores import Pinecone as PineconeVectorStore
from pinecone import Pinecone, ServerlessSpec

from models import DocumentType
from settings import get_settings

logger = logging.getLogger(__name__)

# Get settings
settings = get_settings()

# Configuration from settings
CHUNK_SIZE = settings.RAG_CHUNK_SIZE
CHUNK_OVERLAP = settings.RAG_CHUNK_OVERLAP
PINECONE_API_KEY = settings.PINECONE_API_KEY
PINECONE_INDEX_NAME = settings.PINECONE_INDEX_NAME
PINECONE_CLOUD = settings.PINECONE_CLOUD
PINECONE_REGION = settings.PINECONE_REGION
AWS_ACCESS_KEY_ID = settings.AWS_ACCESS_KEY_ID
AWS_SECRET_ACCESS_KEY = settings.AWS_SECRET_ACCESS_KEY
AWS_REGION = settings.AWS_REGION


def get_pinecone_client() -> Pinecone:
    """Get Pinecone client"""
    if not PINECONE_API_KEY:
        raise ValueError("PINECONE_API_KEY not set")
    return Pinecone(api_key=PINECONE_API_KEY)


async def ensure_index_exists(pc: Pinecone, index_name: str) -> None:
    """Ensure the Pinecone index exists with correct dimension (async/non-blocking)"""
    target_dimension = 1024  # Amazon Titan Embeddings dimension
    
    try:
        index_info = await asyncio.to_thread(pc.describe_index, index_name)
        current_dimension = index_info.dimension
        
        if current_dimension != target_dimension:
            logger.warning(
                f"Index '{index_name}' has dimension {current_dimension}, "
                f"but need {target_dimension} for Amazon Titan embeddings. "
                f"Deleting and recreating index..."
            )
            await asyncio.to_thread(pc.delete_index, index_name)
            # Wait a moment for deletion
            await asyncio.sleep(2)
            raise Exception("Index deleted for recreation")
        
        logger.info(f"Pinecone index '{index_name}' exists with correct dimension")
        
    except Exception as e:
        if "not found" in str(e).lower() or "Index deleted" in str(e):
            logger.info(f"Creating Pinecone index: {index_name} with dimension {target_dimension}")
            await asyncio.to_thread(
                pc.create_index,
                name=index_name,
                dimension=target_dimension,
                metric="cosine",
                spec=ServerlessSpec(cloud=PINECONE_CLOUD, region=PINECONE_REGION)
            )
        else:
            raise


_vector_stores = {}


async def get_vector_store() -> PineconeVectorStore:
    """
    Get or create the shared Pinecone vector store (async/non-blocking).
    Caches the store so the same instance is reused within a process.
    Always uses the 'default' namespace.
    """
    namespace = "default"
    if namespace in _vector_stores:
        return _vector_stores[namespace]
        
    pc = get_pinecone_client()
    await ensure_index_exists(pc, PINECONE_INDEX_NAME)
    
    index = pc.Index(PINECONE_INDEX_NAME)
    embeddings = BedrockEmbeddings(
        region_name=AWS_REGION,
        model_id="amazon.titan-embed-text-v2:0"
    )
    
    vector_store = PineconeVectorStore(
        embedding=embeddings,
        index=index,
        namespace=namespace,
    )
    
    _vector_stores[namespace] = vector_store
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
    sources: List[str],
    source_tag: str = "uploaded_document",
    metadata: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Ingest documents into the knowledge base. All file I/O and network operations
    are non-blocking.
    
    Args:
        sources: List of file paths to ingest
        source_tag: Tag to identify the source type of documents
        metadata: Additional metadata to attach to documents
        
    Returns:
        Dictionary with ingestion results
    """
    from database import get_async_db_session
    from db_operations import KnowledgeDocumentRepo
    
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        add_start_index=True,
    )
    
    all_docs: List[Document] = []
    processed_sources: List[str] = []
    failed_sources: List[str] = []
    
    async with get_async_db_session() as db:
        for src in sources:
            try:
                # Load documents based on file type in thread pool
                loader = get_document_loader(src)
                raw_docs = await asyncio.to_thread(loader.load)
                
                # Compute full content hash for deduplication
                full_content = "\n\n".join([doc.page_content for doc in raw_docs])
                content_hash = compute_content_hash(full_content)
                
                # Check if document already exists
                existing = await KnowledgeDocumentRepo.get_knowledge_document_by_hash(db, content_hash)
                if existing:
                    logger.info(f"[Ingest] Skipping duplicate document: {src}")
                    continue
                
                # Enrich metadata
                doc_metadata = metadata or {}
                for doc in raw_docs:
                    doc.metadata.update({
                        "source": src,
                        "source_tag": source_tag,
                        "content_hash": content_hash,
                        **doc_metadata
                    })
                
                # Split documents
                chunks = splitter.split_documents(raw_docs)
                all_docs.extend(chunks)
                processed_sources.append(src)
                
                # Store in database
                doc_type = get_document_type(src)
                kb_doc = await KnowledgeDocumentRepo.add_knowledge_document(
                    session=db,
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
                
                await KnowledgeDocumentRepo.add_knowledge_chunks(db, kb_doc.id, chunk_data)
                
                logger.info(f"[Ingest] Processed {len(chunks)} chunks from '{src}'")
                
            except Exception as e:
                logger.error(f"[Ingest] Failed loading '{src}': {e}")
                failed_sources.append(src)
    
    # Store all chunks in vector store asynchronously
    vectors_added = 0
    if all_docs:
        try:
            vector_store = await get_vector_store()
            # add_documents is blocking/sync for network request, run in thread pool
            await asyncio.to_thread(vector_store.add_documents, all_docs)
            vectors_added = len(all_docs)
            
            logger.info(
                f"[Ingest] namespace=default"
                f"+{len(all_docs)} chunks from {len(processed_sources)} sources"
            )
        except Exception as e:
            logger.error(f"[Ingest] Failed to add to vector store: {e}")
    
    return {
        "chunks_added": vectors_added,
        "sources_processed": processed_sources,
        "sources_failed": failed_sources,
        "namespace": "default"
    }


async def query_knowledge_base(
    query: str,
    k: Optional[int] = None,
    source_tag: Optional[str] = None,
    metadata_filters: Optional[Dict[str, Any]] = None,
    min_score: Optional[float] = None
) -> List[Dict[str, Any]]:
    """
    Query the knowledge base for relevant documents (async/non-blocking).
    
    Args:
        query: Search query string
        k: Number of results to return (defaults to RAG_TOP_K from settings)
        source_tag: Filter by source type (used for metadata filtering, not namespace)
        metadata_filters: Additional metadata filters
        min_score: Minimum similarity score threshold (defaults to RAG_MIN_SCORE from settings)
        
    Returns:
        List of dictionaries with content, source, score, and metadata
    """
    # Use settings defaults if not provided
    if k is None:
        k = settings.RAG_TOP_K
    if min_score is None:
        min_score = settings.RAG_MIN_SCORE
    
    try:
        vector_store = await get_vector_store()
        
        # Build filter dictionary
        filter_dict = {}
        if source_tag:
            filter_dict["source_tag"] = source_tag
        if metadata_filters:
            filter_dict.update(metadata_filters)
        
        # Similarity search with relevance scores is already async in langchain (asimilarity_search_with_score)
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
        logger.error(f"[KB Query]: {e}")
        return []


async def delete_document_from_kb(
    source: str,
    source_tag: Optional[str] = None
) -> bool:
    """
    Delete a document from the knowledge base (async/non-blocking).
    
    Args:
        source: Source file path to delete
        source_tag: Source tag for filtering
        
    Returns:
        True if successful, False otherwise
    """
    try:
        pc = get_pinecone_client()
        index = pc.Index(PINECONE_INDEX_NAME)
        namespace = "default"
        
        # Delete by metadata filter in thread pool
        await asyncio.to_thread(
            index.delete,
            namespace=namespace,
            filter={"source": source}
        )
        
        logger.info(f"[KB Delete] Deleted document {source} from namespace {namespace}")
        return True
        
    except Exception as e:
        logger.error(f"[KB Delete] Failed to delete {source}: {e}")
        return False


async def list_namespaces() -> List[str]:
    """List all namespaces (async/non-blocking)"""
    try:
        pc = get_pinecone_client()
        index = pc.Index(PINECONE_INDEX_NAME)
        
        # Get index stats in thread pool
        stats = await asyncio.to_thread(index.describe_index_stats)
        namespaces = list(stats.namespaces.keys())
                
        return namespaces
        
    except Exception as e:
        logger.error(f"[KB List] Failed to list namespaces: {e}")
        return []


if __name__ == "__main__":
    # Test listing namespaces
    print("\n" + "=" * 50)
    print("Listing namespaces")
    print("=" * 50)
    namespaces = asyncio.run(list_namespaces())
    print("Available namespaces:", namespaces)
    
    ## Example 2: Query knowledge base
    print("\n" + "=" * 50)
    print("EXAMPLE 2: Querying knowledge base")
    print("=" * 50)
    
    async def query_example():
        query = "What services does Codingtron provide?"
        print(f"Query: {query}")
        
        results = await query_knowledge_base(
            query=query,
            source_tag=None,
        )
        
        print(f"\nFound {len(results)} results:")
        for i, result in enumerate(results, 1):
            print(f"\n--- Result {i} (Score: {result['score']:.3f}) ---")
            print(f"Source: {result['source']}")
            print(f"Content: {result['content'][:200]}...")
    
    asyncio.run(query_example())