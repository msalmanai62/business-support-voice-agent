"""
Calls Router - Endpoints for call management
"""

import logging
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    OutboundCallRequest,
    OutboundCallResponse,
    CallSessionResponse,
    CallListResponse,
    CallStatsResponse,
    CallStatsFilter,
    CallFilterParams,
    CallDirection,
    CallStatus,
    CallChannel,
)
from app.api.dependencies import get_async_db_session
from voice_agent.db_operations import CallSessionRepo, DNCRepo
from voice_agent.models import CallSession as CallSessionModel
from voice_agent.redis_client import check_kill_switch
from voice_agent.outbound_call import initiate_outbound_call_async

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/outbound", response_model=OutboundCallResponse, status_code=status.HTTP_202_ACCEPTED)
async def make_outbound_call(
    request: OutboundCallRequest,
    db: AsyncSession = Depends(get_async_db_session),
) -> OutboundCallResponse:
    """
    Initiate an outbound call to a phone number.
    
    This endpoint:
    - Validates the phone number is not on the DNC list
    - Checks the kill switch status
    - Validates call window if specified
    - Creates a call session in the database
    - Dispatches the agent job to LiveKit
    
    The call is processed asynchronously. Use the voice_trigger_id to track status.
    """
    try:
        # Check kill switch
        if await check_kill_switch():
            logger.warning("Kill switch is ON - outbound call blocked")
            return OutboundCallResponse(
                success=False,
                status="blocked",
                error="Agent is disabled via kill switch"
            )
        
        # Check DNC list
        is_on_dnc = await DNCRepo.is_phone_on_dnc_list(db, request.contact.phone_e164)
        if is_on_dnc:
            logger.warning(f"Phone {request.contact.phone_e164} is on DNC list")
            return OutboundCallResponse(
                success=False,
                status="blocked",
                error="Phone number is on Do Not Call list"
            )
        
        # Initiate the call (async)
        result = await initiate_outbound_call_async(
            phone_number=request.contact.phone_e164,
            contact_name=request.contact.name,
            context=request.context,
        )
        
        return OutboundCallResponse(**result)
        
    except Exception as e:
        logger.error(f"Error initiating outbound call: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to initiate call: {str(e)}"
        )


@router.get("", response_model=CallListResponse)
async def list_calls(
    params: CallFilterParams = Depends(),
    db: AsyncSession = Depends(get_async_db_session),
) -> CallListResponse:
    """
    List call sessions with optional filtering.
    
    Supports filtering by:
    - Phone number (partial match)
    - Call status
    - Call direction
    - Date range
    
    Results are paginated and ordered by creation date (newest first).
    """
    try:
        # Get calls using repository
        calls = await CallSessionRepo.get_recent_calls(
            session=db,
            limit=params.limit,
            offset=params.offset,
            phone_filter=params.phone_filter,
            status_filter=params.status_filter,
            direction_filter=params.direction_filter,
            channel_filter=params.channel_filter,
            date_from=params.date_from,
            date_to=params.date_to
        )
        
        # Get total count
        from sqlalchemy import select, func
        count_stmt = select(func.count(CallSessionModel.id))
        
        if params.phone_filter:
            count_stmt = count_stmt.where(CallSessionModel.phone_e164.contains(params.phone_filter))
        
        if params.status_filter:
            count_stmt = count_stmt.where(CallSessionModel.status == params.status_filter)
            
        if params.direction_filter:
            count_stmt = count_stmt.where(CallSessionModel.direction == params.direction_filter)
        
        if params.channel_filter:
            count_stmt = count_stmt.where(CallSessionModel.channel == params.channel_filter)
        
        if params.date_from:
            count_stmt = count_stmt.where(CallSessionModel.created_at >= params.date_from)
            
        if params.date_to:
            count_stmt = count_stmt.where(CallSessionModel.created_at <= params.date_to)
        
        result = await db.execute(count_stmt)
        total = result.scalar()
        
        # Convert to response models
        call_responses = [CallSessionResponse.model_validate(call) for call in calls]
        
        return CallListResponse(
            items=call_responses,
            total=total,
            limit=params.limit,
            offset=params.offset,
            has_more=(params.offset + params.limit) < total
        )
        
    except Exception as e:
        logger.error(f"Error listing calls: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list calls: {str(e)}"
        )


@router.get("/stats", response_model=CallStatsResponse)
async def get_call_stats(
    hours: int = Query(24, ge=1, le=720, description="Hours to look back for statistics"),
    db: AsyncSession = Depends(get_async_db_session),
) -> CallStatsResponse:
    """
    Get call statistics for the specified time period.
    
    Returns:
    - Total calls initiated
    - Connected calls count
    - Completed calls count
    - Failed calls count
    - Escalated calls count
    - Connection rate percentage
    - Escalation rate percentage
    """
    try:
        # Get stats using repository
        stats = await CallSessionRepo.get_call_stats(session=db, hours=hours)
        
        # Calculate rates
        total = stats["total_calls"]
        connected = stats["connected_calls"]
        escalated = stats["escalated_calls"]
        
        connection_rate = (connected / total * 100) if total > 0 else 0.0
        escalation_rate = (escalated / total * 100) if total > 0 else 0.0
        
        return CallStatsResponse(
            total_calls=total,
            connected_calls=connected,
            completed_calls=stats["completed_calls"],
            failed_calls=stats["failed_calls"],
            escalated_calls=escalated,
            period_hours=hours,
            connection_rate=round(connection_rate, 2),
            escalation_rate=round(escalation_rate, 2)
        )
        
    except Exception as e:
        logger.error(f"Error getting call stats: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get call statistics: {str(e)}"
        )


@router.get("/{call_id}", response_model=CallSessionResponse)
async def get_call_details(
    call_id: UUID,
    db: AsyncSession = Depends(get_async_db_session),
) -> CallSessionResponse:
    """
    Get detailed information about a specific call.
    
    Includes:
    - Call metadata (status, direction)
    - Contact information
    - Call metrics (duration, connection status)
    - Transcript (if available)
    - Recording URL (if available)
    - Audit trail
    """
    try:
        call = await CallSessionRepo.get_call_session_by_id(session=db, session_id=call_id)
        
        if not call:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Call with ID {call_id} not found"
            )
        
        return CallSessionResponse.model_validate(call)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting call details: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get call details: {str(e)}"
        )


@router.get("/by-correlation/{voice_trigger_id}", response_model=CallSessionResponse)
async def get_call_by_correlation(
    voice_trigger_id: str,
    db: AsyncSession = Depends(get_async_db_session),
) -> CallSessionResponse:
    """
    Get call details by correlation ID.
    
    This is useful when you only have the voice_trigger_id from the outbound call response.
    """
    try:
        call = await CallSessionRepo.get_call_session(session=db, voice_trigger_id=voice_trigger_id)
        
        if not call:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Call with correlation ID {voice_trigger_id} not found"
            )
        
        return CallSessionResponse.model_validate(call)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting call by correlation: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get call details: {str(e)}"
        )


@router.delete("/{call_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_call(
    call_id: UUID,
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    Delete a specific call session.
    """
    try:
        call = await CallSessionRepo.get_call_session_by_id(session=db, session_id=call_id)
        if not call:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Call with ID {call_id} not found"
            )
        
        await db.delete(call)
        await db.commit()
        logger.info(f"Deleted call session {call_id} from API")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting call: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete call: {str(e)}"
        )


