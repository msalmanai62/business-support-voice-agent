"""
DNC (Do Not Call) Router - Endpoints for Do Not Call list management
"""

import logging
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc

from app.api.schemas import (
    DNCListResponse,
    DNCListEntryResponse,
    DNCListFilter,
    DNCOperationResponse,
    AddToDNCRequest,
    RemoveFromDNCRequest,
)
from app.api.dependencies import get_async_db_session
from voice_agent.db_operations import DNCRepo
from voice_agent.models import DNCList as DNCListModel
from voice_agent.phone_utils import format_phone_number

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=DNCListResponse)
async def list_dnc_entries(
    params: DNCListFilter = Depends(),
    db: AsyncSession = Depends(get_async_db_session),
) -> DNCListResponse:
    """
    List all entries in the Do Not Call (DNC) list.
    
    Supports filtering by:
    - Phone number (partial match)
    - Source
    - Date range
    
    Results are paginated and ordered by creation date (newest first).
    """
    try:
        # Build query
        stmt = select(DNCListModel)
        
        # Apply filters
        if params.phone_filter:
            stmt = stmt.where(DNCListModel.phone_e164.contains(params.phone_filter))
        
        if params.source_filter:
            stmt = stmt.where(DNCListModel.source == params.source_filter)
        
        if params.date_from:
            stmt = stmt.where(DNCListModel.created_at >= params.date_from)
            
        if params.date_to:
            stmt = stmt.where(DNCListModel.created_at <= params.date_to)
        
        # Get total count
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total_result = await db.execute(count_stmt)
        total = total_result.scalar()
        
        # Apply pagination and ordering
        stmt = stmt.order_by(desc(DNCListModel.created_at)).offset(params.offset).limit(params.limit)
        result = await db.execute(stmt)
        entries = result.scalars().all()
        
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


@router.get("/{phone_number}", response_model=DNCListEntryResponse)
async def check_dnc_entry(
    phone_number: str,
    db: AsyncSession = Depends(get_async_db_session),
) -> DNCListEntryResponse:
    """
    Check if a specific phone number is on the DNC list.
    
    Returns the DNC entry details if found, otherwise raises 404.
    """
    try:
        entry = await DNCRepo.check_dnc_list(session=db, phone_e164=phone_number)
        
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


@router.post("", response_model=DNCOperationResponse, status_code=status.HTTP_201_CREATED)
async def add_to_dnc(
    request: AddToDNCRequest,
    db: AsyncSession = Depends(get_async_db_session),
) -> DNCOperationResponse:
    """
    Add a phone number to the Do Not Call (DNC) list.
    
    This endpoint:
    - Formats the phone number to E.164 standard
    - Checks if the number is already on the DNC list
    - Adds the entry if not present
    - Returns the created entry details
    """
    try:
        # Format phone number to E.164
        formatted_phone = format_phone_number(request.phone_number)
        
        # Check if already exists
        existing = await DNCRepo.check_dnc_list(session=db, phone_e164=formatted_phone)
        if existing:
            return DNCOperationResponse(
                success=False,
                message="Phone number is already on the DNC list",
                phone_number=formatted_phone
            )
        
        # Add to DNC list
        entry = await DNCRepo.add_to_dnc_list(
            session=db,
            phone_e164=formatted_phone,
            reason=request.reason,
            source=request.source
        )
        
        logger.info(f"Added {formatted_phone} to DNC list via API")
        
        return DNCOperationResponse(
            success=True,
            message="Successfully added to DNC list",
            phone_number=formatted_phone,
            entry=DNCListEntryResponse.model_validate(entry)
        )
        
    except ValueError as e:
        logger.error(f"Invalid phone number format: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid phone number format: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Error adding to DNC list: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to add to DNC list: {str(e)}"
        )


@router.delete("/{phone_number}", response_model=DNCOperationResponse)
async def remove_from_dnc(
    phone_number: str,
    db: AsyncSession = Depends(get_async_db_session),
) -> DNCOperationResponse:
    """
    Remove a phone number from the Do Not Call (DNC) list.
    
    Returns success even if the number was not on the list (idempotent).
    """
    try:
        # Format phone number to E.164
        formatted_phone = format_phone_number(phone_number)
        
        removed = await DNCRepo.remove_from_dnc_list(session=db, phone_e164=formatted_phone)
        
        if removed:
            logger.info(f"Removed {formatted_phone} from DNC list via API")
            return DNCOperationResponse(
                success=True,
                message="Successfully removed from DNC list",
                phone_number=formatted_phone
            )
        else:
            return DNCOperationResponse(
                success=False,
                message="Phone number was not on the DNC list",
                phone_number=formatted_phone
            )
        
    except ValueError as e:
        logger.error(f"Invalid phone number format: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid phone number format: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Error removing from DNC list: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to remove from DNC list: {str(e)}"
        )


@router.post("/remove", response_model=DNCOperationResponse)
async def remove_from_dnc_body(
    request: RemoveFromDNCRequest,
    db: AsyncSession = Depends(get_async_db_session),
) -> DNCOperationResponse:
    """
    Remove a phone number from the DNC list (POST alternative).
    
    Some systems prefer POST for all write operations.
    """
    try:
        # Format phone number to E.164
        formatted_phone = format_phone_number(request.phone_number)
        
        removed = await DNCRepo.remove_from_dnc_list(session=db, phone_e164=formatted_phone)
        
        if removed:
            logger.info(f"Removed {formatted_phone} from DNC list via API")
            return DNCOperationResponse(
                success=True,
                message="Successfully removed from DNC list",
                phone_number=formatted_phone
            )
        else:
            return DNCOperationResponse(
                success=False,
                message="Phone number was not on the DNC list",
                phone_number=formatted_phone
            )
        
    except ValueError as e:
        logger.error(f"Invalid phone number format: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid phone number format: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Error removing from DNC list: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to remove from DNC list: {str(e)}"
        )


@router.get("/check/{phone_number}", response_model=dict)
async def quick_check_dnc(
    phone_number: str,
    db: AsyncSession = Depends(get_async_db_session),
) -> dict:
    """
    Quick check if a phone number is on the DNC list.
    
    Returns a simple JSON response with boolean result.
    """
    try:
        is_on_dnc = await DNCRepo.is_phone_on_dnc_list(session=db, phone_e164=phone_number)
        
        return {
            "phone_number": phone_number,
            "is_on_dnc_list": is_on_dnc
        }
        
    except Exception as e:
        logger.error(f"Error checking DNC status: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to check DNC status: {str(e)}"
        )
