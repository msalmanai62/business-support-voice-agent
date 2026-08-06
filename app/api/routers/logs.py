"""
Logs Router - Endpoints for viewing audit logs
"""

import logging
from typing import Optional
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, func, desc, distinct
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AuditLogResponse,
    AuditLogListResponse,
    AuditLogFilter,
)
from app.api.dependencies import get_async_db_session
from voice_agent.db_operations import AuditLogRepo
from voice_agent.models import AuditLog as AuditLogModel

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=AuditLogListResponse)
async def list_audit_logs(
    params: AuditLogFilter = Depends(),
    db: AsyncSession = Depends(get_async_db_session),
) -> AuditLogListResponse:
    """
    List audit logs with optional filtering.
    
    Supports filtering by:
    - Correlation ID (exact match)
    - Event type (exact match)
    - Date range
    
    Results are paginated and ordered by creation date (newest first).
    
    Common event types:
    - CALL_INITIATED: Call was started
    - AGENT_INITIATED: Agent was dispatched
    - AGENT_CONNECTED: Agent connected to call
    - CALL_TRANSFER_INITIATED: Transfer was started
    - CALL_COMPLETED: Call ended with disposition
    - DNC_ADDED: Number added to DNC list
    """
    try:
        # Build query
        stmt = select(AuditLogModel)
        
        # Apply filters
        if params.voice_trigger_id:
            stmt = stmt.where(AuditLogModel.voice_trigger_id == params.voice_trigger_id)
        
        if params.event_type:
            stmt = stmt.where(AuditLogModel.event_type == params.event_type)
        
        if params.date_from:
            stmt = stmt.where(AuditLogModel.created_at >= params.date_from)
        
        if params.date_to:
            stmt = stmt.where(AuditLogModel.created_at <= params.date_to)
        
        # Get total count
        count_stmt = select(func.count(AuditLogModel.id)).select_from(stmt.subquery())
        total_result = await db.execute(count_stmt)
        total = total_result.scalar()
        
        # Apply pagination and ordering
        stmt = stmt.order_by(desc(AuditLogModel.created_at)) \
                    .offset(params.offset) \
                    .limit(params.limit)
        result = await db.execute(stmt)
        logs = result.scalars().all()
        
        # Convert to response models
        log_responses = [AuditLogResponse.model_validate(log) for log in logs]
        
        return AuditLogListResponse(
            items=log_responses,
            total=total,
            limit=params.limit,
            offset=params.offset,
            has_more=(params.offset + params.limit) < total
        )
        
    except Exception as e:
        logger.error(f"Error listing audit logs: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list audit logs: {str(e)}"
        )


@router.get("/by-correlation/{voice_trigger_id}", response_model=AuditLogListResponse)
async def get_logs_by_correlation(
    voice_trigger_id: str,
    limit: int = Query(100, ge=1, le=500, description="Maximum number of logs to return"),
    db: AsyncSession = Depends(get_async_db_session),
) -> AuditLogListResponse:
    """
    Get all audit logs for a specific correlation ID.
    
    This returns the complete audit trail for a call in chronological order.
    Useful for debugging and understanding the full lifecycle of a call.
    """
    try:
        logs = await AuditLogRepo.get_audit_logs(
            session=db,
            voice_trigger_id=voice_trigger_id,
            limit=limit
        )
        
        total = len(logs)
        
        # Convert to response models
        log_responses = [AuditLogResponse.model_validate(log) for log in logs]
        
        return AuditLogListResponse(
            items=log_responses,
            total=total,
            limit=limit,
            offset=0,
            has_more=False
        )
        
    except Exception as e:
        logger.error(f"Error getting logs by correlation: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get logs: {str(e)}"
        )


@router.get("/event-types", response_model=list)
async def get_event_types(
    db: AsyncSession = Depends(get_async_db_session),
) -> list:
    """
    Get a list of all distinct event types in the audit logs.
    
    Useful for discovering what event types are available for filtering.
    """
    try:
        stmt = select(distinct(AuditLogModel.event_type))
        result = await db.execute(stmt)
        event_types = [
            row[0] for row in result.all()
            if row[0]
        ]
        
        return sorted(event_types)
        
    except Exception as e:
        logger.error(f"Error getting event types: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get event types: {str(e)}"
        )


@router.get("/recent", response_model=AuditLogListResponse)
async def get_recent_logs(
    minutes: int = Query(60, ge=1, le=1440, description="Minutes to look back"),
    limit: int = Query(50, ge=1, le=200, description="Maximum number of logs to return"),
    db: AsyncSession = Depends(get_async_db_session),
) -> AuditLogListResponse:
    """
    Get recent audit logs from the last N minutes.
    
    Useful for monitoring and real-time dashboards.
    """
    try:
        from datetime import timedelta
        
        cutoff = datetime.utcnow() - timedelta(minutes=minutes)
        
        stmt = select(AuditLogModel).where(AuditLogModel.created_at >= cutoff)
        
        # Get total count
        count_stmt = select(func.count(AuditLogModel.id)).where(AuditLogModel.created_at >= cutoff)
        total_result = await db.execute(count_stmt)
        total = total_result.scalar()
        
        stmt = stmt.order_by(desc(AuditLogModel.created_at)).limit(limit)
        result = await db.execute(stmt)
        logs = result.scalars().all()
        
        log_responses = [AuditLogResponse.model_validate(log) for log in logs]
        
        return AuditLogListResponse(
            items=log_responses,
            total=total,
            limit=limit,
            offset=0,
            has_more=total > limit
        )
        
    except Exception as e:
        logger.error(f"Error getting recent logs: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get recent logs: {str(e)}"
        )
