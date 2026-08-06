"""
DNC (Do Not Call) Router - Endpoints for managing the DNC list
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc

from app.api.schemas import (
    DNCListEntryResponse,
    DNCListFilter,
    DNCListResponse,
    AddToDNCRequest,
    RemoveFromDNCRequest,
    DNCOperationResponse,
)
from app.api.dependencies import get_db_operations
from voice_agent.db_operations import VoiceAgentDB
from voice_agent.models import DNCList as DNCListModel

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=DNCListResponse)
async def list_dnc_entries(
    params: DNCListFilter = Depends(),
    db: VoiceAgentDB = Depends(get_db_operations),
) -> DNCListResponse:
    """
    List all entries in the Do Not Call (DNC) list.
    
    Supports filtering by phone number (partial match).
    Results are paginated and ordered by creation date (newest first).
    """
    try:
        # Build query
        query = db.session.query(DNCListModel)
        
        # Apply filters
        if params.phone_filter:
            query = query.filter(DNCListModel.phone_e164.contains(params.phone_filter))
        
        # Get total count
        total = query.count()
        
        # Apply pagination and ordering
        entries = query.order_by(desc(DNCListModel.created_at)) \
                      .offset(params.offset) \
                      .limit(params.limit) \
                      .all()
        
        # Convert to response models
        entry_responses = [DNCListEntryResponse.model_validate(entry) for entry in entries]
        
        return DNCListResponse(
            items=entry_responses,
            total=total,
            limit=params.limit,
            offset=params.offset,
            has_more=(params.offset + params.limit) < total
        )
        
    except Exception as e:
        logger.error(f"Error listing DNC entries: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list DNC entries: {str(e)}"
        )
    finally:
        db.close()


@router.get("/{phone_number}", response_model=DNCListEntryResponse)
async def check_dnc_entry(
    phone_number: str,
    db: VoiceAgentDB = Depends(get_db_operations),
) -> DNCListEntryResponse:
    """
    Check if a specific phone number is on the DNC list.
    
    Returns the DNC entry details if found, otherwise raises 404.
    """
    try:
        entry = db.check_dnc_list(phone_number)
        
        if not entry:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Phone number {phone_number} is not on the DNC list"
            )
        
        return DNCListEntryResponse.model_validate(entry)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error checking DNC entry: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to check DNC entry: {str(e)}"
        )
    finally:
        db.close()


@router.post("", response_model=DNCOperationResponse, status_code=status.HTTP_201_CREATED)
async def add_to_dnc(
    request: AddToDNCRequest,
    db: VoiceAgentDB = Depends(get_db_operations),
) -> DNCOperationResponse:
    """
    Add a phone number to the Do Not Call (DNC) list.
    
    Once a number is on the DNC list, all outbound calls to that number
    will be automatically blocked.
    
    If the number is already on the list, the existing entry is returned.
    """
    try:
        # Check if already on DNC list
        existing = db.check_dnc_list(request.phone_e164)
        if existing:
            return DNCOperationResponse(
                success=True,
                message=f"Phone number {request.phone_e164} is already on the DNC list",
                phone_e164=request.phone_e164
            )
        
        # Add to DNC list
        entry = db.add_to_dnc_list(
            phone_e164=request.phone_e164,
            reason=request.reason,
            source=request.source
        )
        
        # Log the action
        db.log_audit_event(
            event_type="DNC_ADDED",
            voice_trigger_id=None,
            details={
                "phone_e164": request.phone_e164,
                "reason": request.reason,
                "source": request.source
            }
        )
        
        db.session.commit()
        
        logger.info(f"Added {request.phone_e164} to DNC list: {request.reason}")
        
        return DNCOperationResponse(
            success=True,
            message=f"Phone number {request.phone_e164} has been added to the DNC list",
            phone_e164=request.phone_e164
        )
        
    except Exception as e:
        logger.error(f"Error adding to DNC: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to add to DNC list: {str(e)}"
        )
    finally:
        db.close()


@router.delete("/{phone_number}", response_model=DNCOperationResponse)
async def remove_from_dnc(
    phone_number: str,
    db: VoiceAgentDB = Depends(get_db_operations),
) -> DNCOperationResponse:
    """
    Remove a phone number from the Do Not Call (DNC) list.
    
    After removal, outbound calls to this number will be allowed again
    (subject to other policy checks).
    """
    try:
        # Check if number exists on DNC list
        entry = db.check_dnc_list(phone_number)
        if not entry:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Phone number {phone_number} is not on the DNC list"
            )
        
        # Remove from DNC list
        success = db.remove_from_dnc_list(phone_number)
        
        if success:
            # Log the action
            db.log_audit_event(
                event_type="DNC_REMOVED",
                voice_trigger_id=None,
                details={
                    "phone_e164": phone_number,
                    "previous_reason": entry.reason,
                    "previous_source": entry.source
                }
            )
            
            db.session.commit()
            
            logger.info(f"Removed {phone_number} from DNC list")
            
            return DNCOperationResponse(
                success=True,
                message=f"Phone number {phone_number} has been removed from the DNC list",
                phone_e164=phone_number
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to remove {phone_number} from DNC list"
            )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error removing from DNC: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to remove from DNC list: {str(e)}"
        )
    finally:
        db.close()


@router.post("/remove", response_model=DNCOperationResponse)
async def remove_from_dnc_body(
    request: RemoveFromDNCRequest,
    db: VoiceAgentDB = Depends(get_db_operations),
) -> DNCOperationResponse:
    """
    Remove a phone number from the DNC list (POST alternative).
    
    This endpoint provides the same functionality as DELETE /{phone_number}
    but accepts the phone number in the request body, which may be more
    convenient for some clients.
    """
    return await remove_from_dnc(request.phone_e164, db)


@router.get("/check/{phone_number}", response_model=dict)
async def quick_check_dnc(
    phone_number: str,
    db: VoiceAgentDB = Depends(get_db_operations),
) -> dict:
    """
    Quick check if a phone number is on the DNC list.
    
    Returns a simple boolean response, useful for quick validation
    before attempting to initiate a call.
    """
    try:
        is_blocked = db.is_phone_on_dnc_list(phone_number)
        
        if is_blocked:
            entry = db.check_dnc_list(phone_number)
            return {
                "phone_e164": phone_number,
                "is_blocked": True,
                "reason": entry.reason if entry else None,
                "added_at": entry.created_at.isoformat() if entry else None
            }
        else:
            return {
                "phone_e164": phone_number,
                "is_blocked": False,
                "reason": None,
                "added_at": None
            }
        
    except Exception as e:
        logger.error(f"Error checking DNC: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to check DNC status: {str(e)}"
        )
    finally:
        db.close()
