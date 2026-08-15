"""
API endpoints for consultation scheduling and management.
"""

import logging
from datetime import time, date
from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_async_db_session
from app.api.schemas import (
    CreateConsultationRequest,
    UpdateConsultationRequest,
    UpdateConsultationTimeRequest,
    UpdateConsultationDataRequest,
    ConsultationResponse,
    AvailabilityCheckRequest,
    AvailabilityCheckResponse,
    FindAvailableSlotsRequest,
    FindAvailableSlotsResponse,
    BusinessHoursRequest,
    BusinessHoursResponse,
    HolidayRequest,
    HolidayResponse,
)
from voice_agent.consultation_db import (
    ConsultationRepo,
    BusinessHoursRepo,
    HolidayRepo,
)
from voice_agent.models import ConsultationStatus

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/consultations", tags=["consultations"])


# ==================== Consultation CRUD ====================

@router.get("", response_model=List[ConsultationResponse])
async def list_consultations(
    phone_number: Optional[str] = Query(None, description="Filter by phone number"),
    status_filter: Optional[ConsultationStatus] = Query(None, description="Filter by status"),
    from_date: Optional[date] = Query(None, description="Filter from date (YYYY-MM-DD)"),
    to_date: Optional[date] = Query(None, description="Filter to date (YYYY-MM-DD)"),
    upcoming_only: bool = Query(True, description="Only show upcoming consultations (default: True)"),
    limit: int = Query(50, ge=1, le=100, description="Limit of records to return"),
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    List and filter consultations.
    
    By default (upcoming_only=True), it filters to show scheduled consultations
    occurring today or in the future.
    """
    try:
        from voice_agent.models import Consultation
        from sqlalchemy import select, and_
        
        stmt = select(Consultation)
        
        # By default show the upcoming consultations only
        if upcoming_only:
            today = date.today()
            stmt = stmt.where(
                and_(
                    Consultation.status == ConsultationStatus.SCHEDULED,
                    Consultation.consultation_date >= today
                )
            )
            
        if phone_number:
            stmt = stmt.where(Consultation.phone_number == phone_number)
            
        if status_filter and not upcoming_only:
            stmt = stmt.where(Consultation.status == status_filter)
            
        if from_date:
            stmt = stmt.where(Consultation.consultation_date >= from_date)
            
        if to_date:
            stmt = stmt.where(Consultation.consultation_date <= to_date)
            
        stmt = stmt.order_by(Consultation.consultation_date, Consultation.start_time).limit(limit)
        
        result = await db.execute(stmt)
        return list(result.scalars().all())
    except Exception as e:
        logger.error(f"Error listing consultations: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list consultations: {str(e)}"
        )

@router.post("/", response_model=ConsultationResponse, status_code=status.HTTP_201_CREATED)
async def create_consultation(
    request: CreateConsultationRequest,
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    Create a new consultation.
    
    This endpoint checks availability before creating the consultation.
    """
    # Calculate end time
    from datetime import datetime, timedelta
    end_datetime = datetime.combine(
        datetime.min, request.start_time
    ) + timedelta(minutes=request.duration_minutes)
    end_time = end_datetime.time()
    
    # Check availability
    is_available, reason = await ConsultationRepo.check_availability(
        session=db,
        consultation_date=request.consultation_date,
        start_time=request.start_time,
        end_time=end_time,
        timezone_str=request.timezone,
    )
    
    if not is_available:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Time slot not available: {reason}"
        )
    
    # Create consultation
    consultation = await ConsultationRepo.create_consultation(
        session=db,
        phone_number=request.phone_number,
        topic=request.topic,
        consultation_date=request.consultation_date,
        start_time=request.start_time,
        end_time=end_time,
        duration_minutes=request.duration_minutes,
        timezone_str=request.timezone,
        notes=request.notes,
    )
    
    return consultation


@router.get("/{consultation_id}", response_model=ConsultationResponse)
async def get_consultation(
    consultation_id: str,
    db: AsyncSession = Depends(get_async_db_session),
):
    """Get a consultation by ID."""
    consultation = await ConsultationRepo.get_consultation_by_id(db, consultation_id)
    if not consultation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Consultation not found"
        )
    return consultation


@router.get("/phone/{phone_number}", response_model=List[ConsultationResponse])
async def get_consultations_by_phone(
    phone_number: str,
    status_filter: Optional[ConsultationStatus] = None,
    from_date: Optional[str] = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    Get consultations for a phone number.
    
    Optionally filter by status and date.
    """
    from datetime import date
    from_date_parsed = None
    if from_date:
        from_date_parsed = date.fromisoformat(from_date)
    
    consultations = await ConsultationRepo.get_consultations_by_phone(
        session=db,
        phone_number=phone_number,
        status=status_filter,
        from_date=from_date_parsed,
        limit=limit,
    )
    
    return consultations


@router.get("/upcoming/all", response_model=List[ConsultationResponse])
async def get_upcoming_consultations(
    phone_number: Optional[str] = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_async_db_session),
):
    """Get all upcoming consultations, optionally filtered by phone number."""
    consultations = await ConsultationRepo.get_upcoming_consultations(
        session=db,
        phone_number=phone_number,
        limit=limit,
    )
    return consultations


@router.put("/{consultation_id}/time", response_model=ConsultationResponse)
async def update_consultation_time(
    consultation_id: str,
    request: UpdateConsultationTimeRequest,
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    Specifically update the consultation's scheduled date and time.
    
    Performs full slot availability checking before saving.
    """
    # Get existing consultation
    existing = await ConsultationRepo.get_consultation_by_id(db, consultation_id)
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Consultation not found"
        )
    
    # Calculate end time
    from datetime import datetime, timedelta
    end_datetime = datetime.combine(
        datetime.min, request.start_time
    ) + timedelta(minutes=request.duration_minutes)
    end_time = end_datetime.time()
    
    # Check availability (excluding current consultation)
    is_available, reason = await ConsultationRepo.check_availability(
        session=db,
        consultation_date=request.consultation_date,
        start_time=request.start_time,
        end_time=end_time,
        timezone_str=request.timezone or "UTC",
        exclude_consultation_id=consultation_id,
    )
    
    if not is_available:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Time slot not available: {reason}"
        )
    
    # Update date/time fields
    updated = await ConsultationRepo.update_consultation(
        session=db,
        consultation_id=consultation_id,
        consultation_date=request.consultation_date,
        start_time=request.start_time,
        end_time=end_time,
        duration_minutes=request.duration_minutes,
        timezone_str=request.timezone or "UTC",
    )
    
    await db.commit()
    logger.info(f"Updated schedule for consultation {consultation_id}")
    return updated


@router.put("/{consultation_id}/data", response_model=ConsultationResponse)
async def update_consultation_data(
    consultation_id: str,
    request: UpdateConsultationDataRequest,
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    Update non-temporal consultation details (topic, notes, status, phone number).
    
    No slot availability checking is required.
    """
    # Get existing consultation
    existing = await ConsultationRepo.get_consultation_by_id(db, consultation_id)
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Consultation not found"
        )
    
    # Manually update phone number on model if provided
    if request.phone_number is not None:
        from voice_agent.phone_utils import format_phone_number
        try:
            existing.phone_number = format_phone_number(request.phone_number)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid phone number format: {str(e)}"
            )
            
    # Update other metadata fields
    updated = await ConsultationRepo.update_consultation(
        session=db,
        consultation_id=consultation_id,
        topic=request.topic,
        notes=request.notes,
        status=request.status,
    )
    
    await db.commit()
    logger.info(f"Updated metadata details for consultation {consultation_id}")
    return updated


@router.delete("/{consultation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_consultation(
    consultation_id: str,
    hard_delete: bool = Query(False, description="Hard delete from database instead of soft cancellation"),
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    Cancel or delete a consultation.
    
    If hard_delete is True, the record is permanently removed from the database.
    Otherwise, the consultation is marked as CANCELLED.
    """
    if hard_delete:
        consultation = await ConsultationRepo.get_consultation_by_id(db, consultation_id)
        if not consultation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Consultation not found"
            )
        await db.delete(consultation)
        await db.commit()
    else:
        consultation = await ConsultationRepo.cancel_consultation(db, consultation_id)
        if not consultation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Consultation not found"
            )
        await db.commit()


# ==================== Availability Checking ====================

@router.post("/check-availability", response_model=AvailabilityCheckResponse)
async def check_availability(
    request: AvailabilityCheckRequest,
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    Check if a time slot is available for booking.
    """
    from datetime import datetime, timedelta
    end_time = (datetime.combine(datetime.min, request.start_time) + 
                timedelta(minutes=request.duration_minutes)).time()
    
    is_available, reason = await ConsultationRepo.check_availability(
        session=db,
        consultation_date=request.consultation_date,
        start_time=request.start_time,
        end_time=end_time,
        timezone_str=request.timezone,
        exclude_consultation_id=request.exclude_consultation_id,
    )
    
    return AvailabilityCheckResponse(is_available=is_available, reason=reason)


@router.post("/find-slots", response_model=FindAvailableSlotsResponse)
async def find_available_slots(
    request: FindAvailableSlotsRequest,
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    Find the nearest available time slots around the requested time.
    """
    slots = await ConsultationRepo.find_nearest_available_slots(
        session=db,
        requested_date=request.requested_date,
        requested_time=request.requested_time,
        duration_minutes=request.duration_minutes,
        timezone_str=request.timezone,
        num_slots=request.num_slots,
        search_days=request.search_days,
    )
    
    return FindAvailableSlotsResponse(slots=slots)


# ==================== Business Hours Management ====================

@router.post("/business-hours", response_model=BusinessHoursResponse, status_code=status.HTTP_201_CREATED)
async def set_business_hours(
    request: BusinessHoursRequest,
    db: AsyncSession = Depends(get_async_db_session),
):
    """Set or update business hours for a specific day."""
    business_hours = await BusinessHoursRepo.set_business_hours(
        session=db,
        day_of_week=request.day_of_week,
        start_time=request.start_time,
        end_time=request.end_time,
        timezone_str=request.timezone,
        is_available=request.is_available,
    )
    return business_hours


@router.get("/business-hours", response_model=List[BusinessHoursResponse])
async def get_business_hours(
    timezone: str = "UTC",
    db: AsyncSession = Depends(get_async_db_session),
):
    """Get all business hours for a timezone."""
    business_hours = await BusinessHoursRepo.get_business_hours(db, timezone)
    return business_hours


# ==================== Holiday Management ====================

@router.post("/holidays", response_model=HolidayResponse, status_code=status.HTTP_201_CREATED)
async def create_holiday(
    request: HolidayRequest,
    db: AsyncSession = Depends(get_async_db_session),
):
    """Create a holiday."""
    holiday = await HolidayRepo.create_holiday(
        session=db,
        name=request.name,
        holiday_date=request.holiday_date,
        is_recurring=request.is_recurring,
        start_time=request.start_time,
        end_time=request.end_time,
        notes=request.notes,
    )
    return holiday


@router.get("/holidays", response_model=List[HolidayResponse])
async def get_holidays(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: AsyncSession = Depends(get_async_db_session),
):
    """Get holidays within a date range."""
    from datetime import date
    from_date_parsed = None
    to_date_parsed = None
    
    if from_date:
        from_date_parsed = date.fromisoformat(from_date)
    if to_date:
        to_date_parsed = date.fromisoformat(to_date)
    
    holidays = await HolidayRepo.get_holidays(
        session=db,
        from_date=from_date_parsed,
        to_date=to_date_parsed,
    )
    return holidays


@router.delete("/holidays/{holiday_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_holiday(
    holiday_id: UUID,
    db: AsyncSession = Depends(get_async_db_session),
):
    """Delete a holiday."""
    deleted = await HolidayRepo.delete_holiday(db, holiday_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Holiday not found"
        )
