"""
Knowledge Base Router - Endpoints for document management and querying
"""

import logging
from pathlib import Path
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form
from sqlalchemy import select, func, desc, distinct
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AddDocumentRequest,
    AddDocumentResponse,
    QueryKnowledgeBaseRequest,
    QueryKnowledgeBaseResponse,
    KnowledgeBaseResult,
    KnowledgeDocumentResponse,
    KnowledgeDocumentFilter,
    KnowledgeDocumentListResponse,
)
from app.api.dependencies import get_async_db_session
from voice_agent.db_operations import KnowledgeDocumentRepo, AuditLogRepo
from voice_agent.models import KnowledgeDocument as KnowledgeDocumentModel
from voice_agent.rag import ingest_documents, query_knowledge_base, delete_document_from_kb
from voice_agent.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/documents", response_model=KnowledgeDocumentListResponse)
async def list_documents(
    params: KnowledgeDocumentFilter = Depends(),
    db: AsyncSession = Depends(get_async_db_session),
) -> KnowledgeDocumentListResponse:
    """
    List all documents in the knowledge base.
    
    Supports filtering by source tag.
    Results are paginated and ordered by creation date (newest first).
    """
    try:
        documents = await KnowledgeDocumentRepo.list_knowledge_documents(
            session=db,
            source_tag=params.source_tag,
            limit=params.limit
        )
        
        # Get total count
        count_stmt = select(func.count(KnowledgeDocumentModel.id))
        if params.source_tag:
            count_stmt = count_stmt.where(KnowledgeDocumentModel.source_tag == params.source_tag)
        total_result = await db.execute(count_stmt)
        total = total_result.scalar()
        
        # Convert to response models
        doc_responses = [KnowledgeDocumentResponse.model_validate(doc) for doc in documents]
        
        return KnowledgeDocumentListResponse(
            items=doc_responses,
            total=total,
            limit=params.limit,
            offset=params.offset,
            has_more=(params.offset + params.limit) < total
        )
        
    except Exception as e:
        logger.error(f"Error listing documents: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list documents: {str(e)}"
        )


@router.post("/documents", response_model=AddDocumentResponse)
async def add_document(
    request: AddDocumentRequest,
    db: AsyncSession = Depends(get_async_db_session),
) -> AddDocumentResponse:
    """
    Add a document to the knowledge base.
    
    The document will be:
    1. Loaded from the specified source path
    2. Chunked into smaller segments
    3. Indexed in the vector store (Pinecone)
    4. Stored in the database with metadata
    
    Supported file types: .pdf, .txt, .docx, .md
    
    Duplicate documents (based on content hash) will be skipped.
    """
    try:
        settings = get_settings()
        
        # Validate file exists
        source_path = Path(request.source)
        if not source_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"File not found: {request.source}"
            )
        
        # Ingest the document
        result = await ingest_documents(
            sources=[request.source],
            source_tag=request.source_tag,
            metadata=request.metadata or {}
        )
        
        # Log the action
        if result["chunks_added"] > 0:
            await AuditLogRepo.log_audit_event(
                session=db,
                event_type="DOCUMENT_ADDED",
                voice_trigger_id=None,
                details={
                    "source": request.source,
                    "source_tag": request.source_tag,
                    "chunks_added": result["chunks_added"],
                    "namespace": result["namespace"]
                }
            )
            await db.commit()
        
        logger.info(f"Added document {request.source} with {result['chunks_added']} chunks")
        
        return AddDocumentResponse(
            success=True,
            chunks_added=result["chunks_added"],
            source=request.source,
            source_tag=request.source_tag,
            namespace=result["namespace"],
            errors=result.get("sources_failed") or None
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error adding document: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to add document: {str(e)}"
        )


@router.post("/documents/upload", response_model=AddDocumentResponse)
async def upload_document(
    file: UploadFile = File(..., description="Document file to upload"),
    source_tag: str = Form("uploaded_document", description="Tag for the document source"),
    metadata: Optional[str] = Form(None, description="JSON metadata for the document"),
    db: AsyncSession = Depends(get_async_db_session),
) -> AddDocumentResponse:
    """
    Upload and add a document to the knowledge base.
    
    This endpoint accepts file uploads directly, saving them temporarily
    before processing them into the knowledge base.
    
    Supported file types: .pdf, .txt, .docx, .md
    Max file size: 50MB
    """
    import json
    import tempfile
    import shutil
    from pathlib import Path
    
    try:
        # Validate file type
        allowed_extensions = {'.pdf', '.txt', '.docx', '.md', '.markdown'}
        file_ext = Path(file.filename).suffix.lower()
        
        if file_ext not in allowed_extensions:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported file type: {file_ext}. Allowed: {', '.join(allowed_extensions)}"
            )
        
        # Save uploaded file to temp location
        with tempfile.NamedTemporaryFile(delete=False, suffix=file_ext) as tmp_file:
            shutil.copyfileobj(file.file, tmp_file)
            temp_path = tmp_file.name
        
        try:
            # Parse metadata if provided
            doc_metadata = {}
            if metadata:
                try:
                    doc_metadata = json.loads(metadata)
                except json.JSONDecodeError:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Invalid metadata JSON format"
                    )
            
            # Add uploaded file metadata
            doc_metadata.update({
                "original_filename": file.filename,
                "content_type": file.content_type,
                "uploaded": True
            })
                        
            # Ingest the document
            result = await ingest_documents(
                sources=[temp_path],
                source_tag=source_tag,
                metadata=doc_metadata
            )
            
            # Log the action
            if result["chunks_added"] > 0:
                await AuditLogRepo.log_audit_event(
                    session=db,
                    event_type="DOCUMENT_UPLOADED",
                    voice_trigger_id=None,
                    details={
                        "filename": file.filename,
                        "source_tag": source_tag,
                        "chunks_added": result["chunks_added"],
                        "namespace": result["namespace"]
                    }
                )
                await db.commit()
            
            logger.info(f"Uploaded document {file.filename} with {result['chunks_added']} chunks")
            
            return AddDocumentResponse(
                success=True,
                chunks_added=result["chunks_added"],
                source=file.filename,
                source_tag=source_tag,
                namespace=result["namespace"],
                errors=result.get("sources_failed") or None
            )
            
        finally:
            # Clean up temp file
            Path(temp_path).unlink(missing_ok=True)
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading document: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upload document: {str(e)}"
        )


@router.post("/query", response_model=QueryKnowledgeBaseResponse)
async def query_documents(
    request: QueryKnowledgeBaseRequest,
) -> QueryKnowledgeBaseResponse:
    """
    Query the knowledge base for relevant information.
    
    This performs a semantic search across all documents in the knowledge base
    and returns the most relevant chunks based on similarity to the query.
    
    Results are scored by relevance (0.0 to 1.0). Only results above the
    minimum score threshold are returned.
    """
    try:
        settings = get_settings()
        
        # Use settings defaults if not provided in request
        k = request.k if request.k is not None else settings.RAG_TOP_K
        min_score = request.min_score if request.min_score is not None else settings.RAG_MIN_SCORE
        
        # Query the knowledge base
        results = await query_knowledge_base(
            query=request.query,
            k=k,
            source_tag=request.source_tag,
            min_score=min_score
        )
        
        # Format results
        kb_results = [
            KnowledgeBaseResult(
                content=r["content"],
                source=r["source"],
                source_tag=r["source_tag"],
                score=r["score"],
                metadata=r["metadata"]
            )
            for r in results
        ]
        
        # Build namespace string
        namespace = "default"
        if request.source_tag:
            namespace = f"default:{request.source_tag}"
        
        logger.info(f"Knowledge base query '{request.query}' returned {len(kb_results)} results")
        
        return QueryKnowledgeBaseResponse(
            query=request.query,
            results=kb_results,
            total_results=len(kb_results),
            namespace=namespace
        )
        
    except Exception as e:
        logger.error(f"Error querying knowledge base: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to query knowledge base: {str(e)}"
        )


@router.get("/documents/{document_id}", response_model=KnowledgeDocumentResponse)
async def get_document(
    document_id: UUID,
    db: AsyncSession = Depends(get_async_db_session),
) -> KnowledgeDocumentResponse:
    """
    Get details of a specific knowledge document.
    
    Includes metadata about the document but not the full content.
    To get the content, query the knowledge base with relevant keywords.
    """
    try:
        document = await KnowledgeDocumentRepo.get_knowledge_document_with_chunks(db, document_id)
        
        if not document:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document with ID {document_id} not found"
            )
        
        return KnowledgeDocumentResponse.model_validate(document)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting document: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get document: {str(e)}"
        )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: UUID,
    db: AsyncSession = Depends(get_async_db_session),
) -> None:
    """
    Delete a document from the knowledge base.
    
    This removes:
    - The document record from the database
    - All associated chunks
    - The vectors from the vector store
    
    This action cannot be undone.
    """
    try:
        # Get document details before deletion
        stmt = select(KnowledgeDocumentModel).where(KnowledgeDocumentModel.id == document_id)
        res = await db.execute(stmt)
        document = res.scalar_one_or_none()
        
        if not document:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document with ID {document_id} not found"
            )
        
        # Delete from vector store
        vector_deleted = await delete_document_from_kb(
            source=document.source,
            source_tag=document.source_tag
        )
        
        # Delete from database
        db_deleted = await KnowledgeDocumentRepo.delete_knowledge_document(db, document_id)
        
        if db_deleted:
            # Log the action
            await AuditLogRepo.log_audit_event(
                session=db,
                event_type="DOCUMENT_DELETED",
                voice_trigger_id=None,
                details={
                    "document_id": str(document_id),
                    "source": document.source,
                    "source_tag": document.source_tag,
                    "vector_deleted": vector_deleted
                }
            )
            await db.commit()
            
            logger.info(f"Deleted document {document_id} (source: {document.source})")
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to delete document from database"
            )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting document: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete document: {str(e)}"
        )


@router.get("/source-tags", response_model=List[str])
async def get_source_tags(
    db: AsyncSession = Depends(get_async_db_session),
) -> List[str]:
    """
    Get a list of all source tags in the knowledge base.
    
    Source tags are used to categorize documents (e.g., 'support_docs', 'faq').
    """
    try:
        stmt = select(distinct(KnowledgeDocumentModel.source_tag))
        result = await db.execute(stmt)
        tags = [
            row[0] for row in result.all()
            if row[0]
        ]
        
        return sorted(tags)
        
    except Exception as e:
        logger.error(f"Error getting source tags: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get source tags: {str(e)}"
        )
