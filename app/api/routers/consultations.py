"""
API endpoints for consultation scheduling and management.
"""

import logging
from datetime import time
from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_async_db_session
from app.api.schemas import (
    CreateConsultationRequest,
    UpdateConsultationRequest,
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


@router.put("/{consultation_id}", response_model=ConsultationResponse)
async def update_consultation(
    consultation_id: str,
    request: UpdateConsultationRequest,
    db: AsyncSession = Depends(get_async_db_session),
):
    """
    Update a consultation.
    
    If date/time is changed, availability is checked before updating.
    """
    # Get existing consultation
    existing = await ConsultationRepo.get_consultation_by_id(db, consultation_id)
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Consultation not found"
        )
    
    # Calculate new end time if time is being changed
    end_time = None
    if request.start_time is not None and request.duration_minutes is not None:
        from datetime import datetime, timedelta
        end_datetime = datetime.combine(
            datetime.min, request.start_time
        ) + timedelta(minutes=request.duration_minutes)
        end_time = end_datetime.time()
    elif request.start_time is not None:
        end_time = existing.end_time
    elif request.duration_minutes is not None:
        from datetime import datetime, timedelta
        end_datetime = datetime.combine(
            datetime.min, existing.start_time
        ) + timedelta(minutes=request.duration_minutes)
        end_time = end_datetime.time()
    
    # Check availability if date/time is changing
    if request.consultation_date or request.start_time or request.duration_minutes:
        check_date = request.consultation_date or existing.consultation_date
        check_start = request.start_time or existing.start_time
        check_end = end_time or existing.end_time
        check_tz = request.timezone or existing.timezone
        
        is_available, reason = await ConsultationRepo.check_availability(
            session=db,
            consultation_date=check_date,
            start_time=check_start,
            end_time=check_end,
            timezone_str=check_tz,
            exclude_consultation_id=consultation_id,
        )
        
        if not is_available:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Time slot not available: {reason}"
            )
    
    # Update consultation
    updated = await ConsultationRepo.update_consultation(
        session=db,
        consultation_id=consultation_id,
        topic=request.topic,
        consultation_date=request.consultation_date,
        start_time=request.start_time,
        end_time=end_time,
        duration_minutes=request.duration_minutes,
        timezone_str=request.timezone,
        notes=request.notes,
        status=request.status,
    )
    
    return updated


@router.delete("/{consultation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_consultation(
    consultation_id: str,
    db: AsyncSession = Depends(get_async_db_session),
):
    """Cancel a consultation."""
    consultation = await ConsultationRepo.cancel_consultation(db, consultation_id)
    if not consultation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Consultation not found"
        )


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
