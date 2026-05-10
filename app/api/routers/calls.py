"""
Calls Router - Endpoints for call management
"""

import logging
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status, BackgroundTasks
from sqlalchemy import desc, and_, or_
from sqlalchemy.orm import Session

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
    Disposition,
)
from app.api.dependencies import get_sync_db, get_db_operations
from voice_agent.db_operations import VoiceAgentDB
from voice_agent.models import CallSession as CallSessionModel, CallDirection as ModelCallDirection
from voice_agent.redis_client import check_kill_switch
from scripts.outbound_call import initiate_outbound_call_async

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/outbound", response_model=OutboundCallResponse, status_code=status.HTTP_202_ACCEPTED)
async def make_outbound_call(
    request: OutboundCallRequest,
    background_tasks: BackgroundTasks,
    db: VoiceAgentDB = Depends(get_db_operations),
) -> OutboundCallResponse:
    """
    Initiate an outbound call to a phone number.
    
    This endpoint:
    - Validates the phone number is not on the DNC list
    - Checks the kill switch status
    - Validates call window if specified
    - Creates a call session in the database
    - Dispatches the agent job to LiveKit
    
    The call is processed asynchronously. Use the correlation_id to track status.
    """
    try:
        # Import here to avoid circular imports
        from scripts.outbound_call import initiate_outbound_call
        
        # Check kill switch
        if check_kill_switch():
            logger.warning("Kill switch is ON - outbound call blocked")
            return OutboundCallResponse(
                success=False,
                status="blocked",
                error="Agent is disabled via kill switch"
            )
        
        # Check DNC list
        if db.is_phone_on_dnc_list(request.contact.phone_e164):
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
            call_window_start=request.contact.call_window_start,
            call_window_end=request.contact.call_window_end,
            timezone=request.contact.timezone,
            skip_validation=request.skip_validation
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
    db: VoiceAgentDB = Depends(get_db_operations),
) -> CallListResponse:
    """
    List call sessions with optional filtering.
    
    Supports filtering by:
    - Phone number (partial match)
    - Call status
    - Disposition
    - Call direction
    - Date range
    
    Results are paginated and ordered by creation date (newest first).
    """
    try:
        # Build query
        query = db.session.query(CallSessionModel)
        
        # Apply filters
        if params.phone_filter:
            query = query.filter(CallSessionModel.phone_e164.contains(params.phone_filter))
        
        if params.status_filter:
            query = query.filter(CallSessionModel.status == params.status_filter)
            
        if params.disposition_filter:
            query = query.filter(CallSessionModel.disposition == params.disposition_filter)
            
        if params.direction_filter:
            query = query.filter(CallSessionModel.direction == params.direction_filter)
        
        if params.date_from:
            query = query.filter(CallSessionModel.created_at >= params.date_from)
            
        if params.date_to:
            query = query.filter(CallSessionModel.created_at <= params.date_to)
        
        # Get total count
        total = query.count()
        
        # Apply pagination and ordering
        calls = query.order_by(desc(CallSessionModel.created_at)) \
                     .offset(params.offset) \
                     .limit(params.limit) \
                     .all()
        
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
    finally:
        db.close()


@router.get("/stats", response_model=CallStatsResponse)
async def get_call_stats(
    hours: int = Query(24, ge=1, le=720, description="Hours to look back for statistics"),
    db: VoiceAgentDB = Depends(get_db_operations),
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
        from sqlalchemy import func
        from datetime import timedelta
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        # Get counts
        total = db.session.query(CallSessionModel).filter(
            CallSessionModel.created_at >= cutoff
        ).count()
        
        connected = db.session.query(CallSessionModel).filter(
            and_(
                CallSessionModel.created_at >= cutoff,
                CallSessionModel.was_connected == True
            )
        ).count()
        
        completed = db.session.query(CallSessionModel).filter(
            and_(
                CallSessionModel.created_at >= cutoff,
                CallSessionModel.status == CallStatus.COMPLETED
            )
        ).count()
        
        failed = db.session.query(CallSessionModel).filter(
            and_(
                CallSessionModel.created_at >= cutoff,
                or_(
                    CallSessionModel.status == CallStatus.FAILED,
                    CallSessionModel.status == CallStatus.NO_ANSWER
                )
            )
        ).count()
        
        escalated = db.session.query(CallSessionModel).filter(
            and_(
                CallSessionModel.created_at >= cutoff,
                CallSessionModel.escalation_required == True
            )
        ).count()
        
        # Calculate rates
        connection_rate = (connected / total * 100) if total > 0 else 0.0
        escalation_rate = (escalated / total * 100) if total > 0 else 0.0
        
        return CallStatsResponse(
            total_calls=total,
            connected_calls=connected,
            completed_calls=completed,
            failed_calls=failed,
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
    finally:
        db.close()


@router.get("/{call_id}", response_model=CallSessionResponse)
async def get_call_details(
    call_id: UUID,
    db: VoiceAgentDB = Depends(get_db_operations),
) -> CallSessionResponse:
    """
    Get detailed information about a specific call.
    
    Includes:
    - Call metadata (status, disposition, direction)
    - Contact information
    - Call metrics (duration, connection status)
    - Transcript (if available)
    - Recording URL (if available)
    - Audit trail
    """
    try:
        call = db.get_call_session_by_id(call_id)
        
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
    finally:
        db.close()


@router.get("/by-correlation/{correlation_id}", response_model=CallSessionResponse)
async def get_call_by_correlation(
    correlation_id: str,
    db: VoiceAgentDB = Depends(get_db_operations),
) -> CallSessionResponse:
    """
    Get call details by correlation ID.
    
    This is useful when you only have the correlation_id from the outbound call response.
    """
    try:
        call = db.get_call_session(correlation_id)
        
        if not call:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Call with correlation ID {correlation_id} not found"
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
    finally:
        db.close()


@router.post("/{call_id}/retry", response_model=OutboundCallResponse)
async def retry_call(
    call_id: UUID,
    db: VoiceAgentDB = Depends(get_db_operations),
) -> OutboundCallResponse:
    """
    Retry a failed call.
    
    Creates a new call session as a retry of the original call.
    Only allowed if the original call:
    - Has a retry-eligible disposition (no_answer, call_failed, no_response, voicemail_left)
    - Has not exceeded max attempts
    - Is within the timebox period
    """
    try:
        # Get original call
        original_call = db.get_call_session_by_id(call_id)
        
        if not original_call:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Call with ID {call_id} not found"
            )
        
        # Check if retry is allowed
        if not db.should_retry(original_call.correlation_id):
            validation = db.validate_call_policy(original_call.correlation_id)
            return OutboundCallResponse(
                success=False,
                status="blocked",
                correlation_id=original_call.correlation_id,
                error=validation.get('reason', 'Retry not allowed')
            )
        
        # Create retry session
        retry_session = db.create_retry_session(original_call.correlation_id)
        
        if not retry_session:
            return OutboundCallResponse(
                success=False,
                status="failed",
                correlation_id=original_call.correlation_id,
                error="Failed to create retry session"
            )
        
        # Initiate the retry call
        from scripts.outbound_call import initiate_outbound_call
        
        result = initiate_outbound_call(
            phone_number=retry_session.phone_e164,
            contact_name=retry_session.contact_name,
            context=retry_session.context,
            call_window_start=retry_session.call_window_start,
            call_window_end=retry_session.call_window_end,
            timezone=retry_session.timezone,
            skip_validation=True  # Already validated above
        )
        
        return OutboundCallResponse(**result)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error retrying call: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retry call: {str(e)}"
        )
    finally:
        db.close()
