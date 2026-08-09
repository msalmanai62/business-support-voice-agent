"""
Database operations for consultation scheduling and management.
"""

import uuid
from datetime import datetime, timezone, time, date, timedelta
from typing import Optional, List, Dict, Any
from sqlalchemy import select, and_, or_, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
import pytz

from voice_agent.models import (
    Consultation, BusinessHours, Holiday,
    ConsultationStatus, ConsultationDuration
)


class ConsultationRepo:
    """Repository for consultation CRUD operations and availability checking."""
    
    @staticmethod
    def _generate_consultation_id() -> str:
        """Generate a unique consultation ID."""
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        return f"CONS-{timestamp}-{uuid.uuid4().hex[:8].upper()}"
    
    @staticmethod
    async def create_consultation(
        session: AsyncSession,
        phone_number: str,
        topic: str,
        consultation_date: date,
        start_time: time,
        end_time: time,
        duration_minutes: int,
        timezone_str: str = "UTC",
        notes: Optional[str] = None,
        call_session_id: Optional[uuid.UUID] = None,
    ) -> Consultation:
        """Create a new consultation."""
        consultation = Consultation(
            consultation_id=ConsultationRepo._generate_consultation_id(),
            phone_number=phone_number,
            topic=topic,
            consultation_date=consultation_date,
            start_time=start_time,
            end_time=end_time,
            duration_minutes=duration_minutes,
            timezone=timezone_str,
            notes=notes,
            status=ConsultationStatus.SCHEDULED,
            call_session_id=call_session_id,
        )
        session.add(consultation)
        await session.flush()
        await session.refresh(consultation)
        return consultation
    
    @staticmethod
    async def get_consultation_by_id(
        session: AsyncSession,
        consultation_id: str,
    ) -> Optional[Consultation]:
        """Get a consultation by its ID."""
        result = await session.execute(
            select(Consultation).where(Consultation.consultation_id == consultation_id)
        )
        return result.scalar_one_or_none()
    
    @staticmethod
    async def get_consultations_by_phone(
        session: AsyncSession,
        phone_number: str,
        status: Optional[ConsultationStatus] = None,
        from_date: Optional[date] = None,
        limit: int = 50,
    ) -> List[Consultation]:
        """Get consultations for a phone number, optionally filtered by status and date."""
        query = select(Consultation).where(Consultation.phone_number == phone_number)
        
        if status:
            query = query.where(Consultation.status == status)
        
        if from_date:
            query = query.where(Consultation.consultation_date >= from_date)
        
        query = query.order_by(Consultation.consultation_date, Consultation.start_time).limit(limit)
        
        result = await session.execute(query)
        return list(result.scalars().all())
    
    @staticmethod
    async def get_upcoming_consultations(
        session: AsyncSession,
        phone_number: Optional[str] = None,
        limit: int = 50,
    ) -> List[Consultation]:
        """Get upcoming consultations (scheduled status, date >= today)."""
        today = date.today()
        query = select(Consultation).where(
            and_(
                Consultation.status == ConsultationStatus.SCHEDULED,
                Consultation.consultation_date >= today
            )
        )
        
        if phone_number:
            query = query.where(Consultation.phone_number == phone_number)
        
        query = query.order_by(Consultation.consultation_date, Consultation.start_time).limit(limit)
        
        result = await session.execute(query)
        return list(result.scalars().all())
    
    @staticmethod
    async def update_consultation(
        session: AsyncSession,
        consultation_id: str,
        topic: Optional[str] = None,
        consultation_date: Optional[date] = None,
        start_time: Optional[time] = None,
        end_time: Optional[time] = None,
        duration_minutes: Optional[int] = None,
        timezone_str: Optional[str] = None,
        notes: Optional[str] = None,
        status: Optional[ConsultationStatus] = None,
    ) -> Optional[Consultation]:
        """Update a consultation."""
        consultation = await ConsultationRepo.get_consultation_by_id(session, consultation_id)
        if not consultation:
            return None
        
        if topic is not None:
            consultation.topic = topic
        if consultation_date is not None:
            consultation.consultation_date = consultation_date
        if start_time is not None:
            consultation.start_time = start_time
        if end_time is not None:
            consultation.end_time = end_time
        if duration_minutes is not None:
            consultation.duration_minutes = duration_minutes
        if timezone_str is not None:
            consultation.timezone = timezone_str
        if notes is not None:
            consultation.notes = notes
        if status is not None:
            consultation.status = status
        
        await session.flush()
        await session.refresh(consultation)
        return consultation
    
    @staticmethod
    async def cancel_consultation(
        session: AsyncSession,
        consultation_id: str,
    ) -> Optional[Consultation]:
        """Cancel a consultation."""
        return await ConsultationRepo.update_consultation(
            session, consultation_id, status=ConsultationStatus.CANCELLED
        )
    
    @staticmethod
    async def check_availability(
        session: AsyncSession,
        consultation_date: date,
        start_time: time,
        end_time: time,
        timezone_str: str = "UTC",
        exclude_consultation_id: Optional[str] = None,
    ) -> tuple[bool, str]:
        """
        Check if a time slot is available for booking.
        Returns (is_available, reason).
        """
        # Check business hours
        is_available, reason = await ConsultationRepo._check_business_hours(
            session, consultation_date, start_time, end_time, timezone_str
        )
        if not is_available:
            return False, reason
        
        # Check holidays
        is_available, reason = await ConsultationRepo._check_holidays(
            session, consultation_date, start_time, end_time, timezone_str
        )
        if not is_available:
            return False, reason
        
        # Check for overlapping consultations
        is_available, reason = await ConsultationRepo._check_overlapping_consultations(
            session, consultation_date, start_time, end_time, exclude_consultation_id
        )
        if not is_available:
            return False, reason
        
        return True, "Available"
    
    @staticmethod
    async def _check_business_hours(
        session: AsyncSession,
        consultation_date: date,
        start_time: time,
        end_time: time,
        timezone_str: str,
    ) -> tuple[bool, str]:
        """Check if the requested time falls within business hours."""
        # Get day of week (0=Monday, 6=Sunday)
        day_of_week = consultation_date.weekday()
        
        # Get business hours for this day
        result = await session.execute(
            select(BusinessHours).where(
                and_(
                    BusinessHours.day_of_week == day_of_week,
                    BusinessHours.timezone == timezone_str,
                    BusinessHours.is_available == True
                )
            )
        )
        business_hours = result.scalar_one_or_none()
        
        if not business_hours:
            return False, f"Business is closed on this day (day {day_of_week})"
        
        # Check if requested time is within business hours
        if start_time < business_hours.start_time:
            return False, f"Requested time {start_time} is before business hours (opens at {business_hours.start_time})"
        
        if end_time > business_hours.end_time:
            return False, f"Requested end time {end_time} is after business hours (closes at {business_hours.end_time})"
        
        return True, "Within business hours"
    
    @staticmethod
    async def _check_holidays(
        session: AsyncSession,
        consultation_date: date,
        start_time: time,
        end_time: time,
        timezone_str: str,
    ) -> tuple[bool, str]:
        """Check if the requested date/time falls on a holiday."""
        # Check exact date match
        result = await session.execute(
            select(Holiday).where(Holiday.holiday_date == consultation_date)
        )
        holiday = result.scalar_one_or_none()
        
        if holiday:
            # If holiday has specific time blocks, check if requested time overlaps
            if holiday.start_time and holiday.end_time:
                if start_time < holiday.end_time and end_time > holiday.start_time:
                    return False, f"Time overlaps with holiday: {holiday.name}"
            else:
                # Full day holiday
                return False, f"Date is a holiday: {holiday.name}"
        
        # Check recurring holidays (same month and day)
        result = await session.execute(
            select(Holiday).where(
                and_(
                    Holiday.is_recurring == True,
                    func.extract('month', Holiday.holiday_date) == consultation_date.month,
                    func.extract('day', Holiday.holiday_date) == consultation_date.day
                )
            )
        )
        recurring_holiday = result.scalar_one_or_none()
        
        if recurring_holiday:
            return False, f"Date is a recurring holiday: {recurring_holiday.name}"
        
        return True, "Not a holiday"
    
    @staticmethod
    async def _check_overlapping_consultations(
        session: AsyncSession,
        consultation_date: date,
        start_time: time,
        end_time: time,
        exclude_consultation_id: Optional[str],
    ) -> tuple[bool, str]:
        """Check for overlapping scheduled consultations."""
        # Find consultations that overlap with the requested time
        # Overlap condition: (start1 < end2) and (end1 > start2)
        query = select(Consultation).where(
            and_(
                Consultation.consultation_date == consultation_date,
                Consultation.status == ConsultationStatus.SCHEDULED,
                Consultation.start_time < end_time,
                Consultation.end_time > start_time
            )
        )
        
        if exclude_consultation_id:
            query = query.where(Consultation.consultation_id != exclude_consultation_id)
        
        result = await session.execute(query)
        overlapping = result.scalars().all()
        
        if overlapping:
            return False, f"Time slot conflicts with {len(overlapping)} existing consultation(s)"
        
        return True, "No overlapping consultations"
    
    @staticmethod
    async def find_nearest_available_slots(
        session: AsyncSession,
        requested_date: date,
        requested_time: time,
        duration_minutes: int,
        timezone_str: str = "UTC",
        num_slots: int = 3,
        search_days: int = 7,
    ) -> List[Dict[str, Any]]:
        """
        Find the nearest available time slots around the requested time.
        Returns a list of available slots with date, time, and reason.
        """
        available_slots = []
        current_date = requested_date
        
        # Get business hours for the timezone
        business_hours_map = await ConsultationRepo._get_business_hours_map(session, timezone_str)
        
        for day_offset in range(search_days):
            check_date = requested_date + timedelta(days=day_offset)
            day_of_week = check_date.weekday()
            
            # Skip if no business hours for this day
            if day_of_week not in business_hours_map:
                continue
            
            business_hours = business_hours_map[day_of_week]
            
            # Check if this is a holiday
            is_holiday, holiday_name = await ConsultationRepo._is_date_holiday(session, check_date)
            if is_holiday:
                continue
            
            # Generate potential slots throughout the business day
            slots = await ConsultationRepo._generate_slots_for_day(
                session,
                check_date,
                business_hours.start_time,
                business_hours.end_time,
                duration_minutes,
                timezone_str,
                requested_time if day_offset == 0 else None
            )
            
            available_slots.extend(slots)
            
            if len(available_slots) >= num_slots:
                break
        
        return available_slots[:num_slots]
    
    @staticmethod
    async def _get_business_hours_map(
        session: AsyncSession,
        timezone_str: str,
    ) -> Dict[int, BusinessHours]:
        """Get business hours as a map of day_of_week -> BusinessHours."""
        result = await session.execute(
            select(BusinessHours).where(
                and_(
                    BusinessHours.timezone == timezone_str,
                    BusinessHours.is_available == True
                )
            )
        )
        return {bh.day_of_week: bh for bh in result.scalars().all()}
    
    @staticmethod
    async def _is_date_holiday(
        session: AsyncSession,
        check_date: date,
    ) -> tuple[bool, Optional[str]]:
        """Check if a date is a holiday."""
        # Exact match
        result = await session.execute(
            select(Holiday).where(Holiday.holiday_date == check_date)
        )
        holiday = result.scalar_one_or_none()
        if holiday:
            return True, holiday.name
        
        # Recurring
        result = await session.execute(
            select(Holiday).where(
                and_(
                    Holiday.is_recurring == True,
                    func.extract('month', Holiday.holiday_date) == check_date.month,
                    func.extract('day', Holiday.holiday_date) == check_date.day
                )
            )
        )
        recurring = result.scalar_one_or_none()
        if recurring:
            return True, recurring.name
        
        return False, None
    
    @staticmethod
    async def _generate_slots_for_day(
        session: AsyncSession,
        check_date: date,
        business_start: time,
        business_end: time,
        duration_minutes: int,
        timezone_str: str,
        preferred_time: Optional[time] = None,
        slot_interval: int = 30,  # Check every 30 minutes
    ) -> List[Dict[str, Any]]:
        """Generate available slots for a specific day."""
        slots = []
        current_time = business_start
        
        while True:
            end_time = (datetime.combine(date.min, current_time) + timedelta(minutes=duration_minutes)).time()
            
            if end_time > business_end:
                break
            
            # Check availability for this slot
            is_available, reason = await ConsultationRepo.check_availability(
                session, check_date, current_time, end_time, timezone_str
            )
            
            if is_available:
                slot_info = {
                    "date": check_date.isoformat(),
                    "start_time": current_time.isoformat(),
                    "end_time": end_time.isoformat(),
                    "duration_minutes": duration_minutes,
                    "timezone": timezone_str,
                }
                slots.append(slot_info)
            
            current_time = (datetime.combine(date.min, current_time) + timedelta(minutes=slot_interval)).time()
        
        # If preferred time is specified, sort slots by proximity to it
        if preferred_time and slots:
            slots.sort(key=lambda s: abs(
                (datetime.combine(date.min, time.fromisoformat(s["start_time"])) - 
                 datetime.combine(date.min, preferred_time)).total_seconds()
            ))
        
        return slots


class BusinessHoursRepo:
    """Repository for business hours management."""
    
    @staticmethod
    async def set_business_hours(
        session: AsyncSession,
        day_of_week: int,
        start_time: time,
        end_time: time,
        timezone_str: str = "UTC",
        is_available: bool = True,
    ) -> BusinessHours:
        """Set or update business hours for a specific day."""
        result = await session.execute(
            select(BusinessHours).where(
                and_(
                    BusinessHours.day_of_week == day_of_week,
                    BusinessHours.timezone == timezone_str
                )
            )
        )
        business_hours = result.scalar_one_or_none()
        
        if business_hours:
            business_hours.start_time = start_time
            business_hours.end_time = end_time
            business_hours.is_available = is_available
        else:
            business_hours = BusinessHours(
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                timezone=timezone_str,
                is_available=is_available
            )
            session.add(business_hours)
        
        await session.flush()
        await session.refresh(business_hours)
        return business_hours
    
    @staticmethod
    async def get_business_hours(
        session: AsyncSession,
        timezone_str: str = "UTC",
    ) -> List[BusinessHours]:
        """Get all business hours for a timezone."""
        result = await session.execute(
            select(BusinessHours).where(BusinessHours.timezone == timezone_str)
        )
        return list(result.scalars().all())
    
    @staticmethod
    async def get_all_business_hours(session: AsyncSession) -> List[BusinessHours]:
        """Get all business hours."""
        result = await session.execute(select(BusinessHours))
        return list(result.scalars().all())
    
    @staticmethod
    async def delete_all_business_hours(session: AsyncSession) -> int:
        """Delete all business hours."""
        result = await session.execute(delete(BusinessHours))
        count = result.rowcount
        await session.flush()
        return count


class HolidayRepo:
    """Repository for holiday management."""
    
    @staticmethod
    async def create_holiday(
        session: AsyncSession,
        name: str,
        holiday_date: date,
        is_recurring: bool = False,
        start_time: Optional[time] = None,
        end_time: Optional[time] = None,
        notes: Optional[str] = None,
    ) -> Holiday:
        """Create a holiday."""
        holiday = Holiday(
            name=name,
            holiday_date=holiday_date,
            is_recurring=is_recurring,
            start_time=start_time,
            end_time=end_time,
            notes=notes
        )
        session.add(holiday)
        await session.flush()
        await session.refresh(holiday)
        return holiday
    
    @staticmethod
    async def get_holidays(
        session: AsyncSession,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
    ) -> List[Holiday]:
        """Get holidays within a date range."""
        query = select(Holiday)
        
        if from_date:
            query = query.where(Holiday.holiday_date >= from_date)
        if to_date:
            query = query.where(Holiday.holiday_date <= to_date)
        
        query = query.order_by(Holiday.holiday_date)
        
        result = await session.execute(query)
        return list(result.scalars().all())
    
    @staticmethod
    async def delete_holiday(
        session: AsyncSession,
        holiday_id: uuid.UUID,
    ) -> bool:
        """Delete a holiday."""
        result = await session.execute(
            select(Holiday).where(Holiday.id == holiday_id)
        )
        holiday = result.scalar_one_or_none()
        if holiday:
            await session.delete(holiday)
            await session.flush()
            return True
        return False
    
    @staticmethod
    async def delete_all_holidays(session: AsyncSession) -> int:
        """Delete all holidays."""
        result = await session.execute(delete(Holiday))
        count = result.rowcount
        await session.flush()
        return count
    
    @staticmethod
    async def add_holiday(
        session: AsyncSession,
        holiday_date: date,
        name: str,
        is_recurring: bool = False,
        start_time: Optional[time] = None,
        end_time: Optional[time] = None,
        notes: Optional[str] = None,
    ) -> Holiday:
        """Add a holiday (alias for create_holiday)."""
        return await HolidayRepo.create_holiday(
            session=session,
            name=name,
            holiday_date=holiday_date,
            is_recurring=is_recurring,
            start_time=start_time,
            end_time=end_time,
            notes=notes,
        )
    
    @staticmethod
    async def get_all_holidays(session: AsyncSession) -> List[Holiday]:
        """Get all holidays."""
        result = await session.execute(select(Holiday).order_by(Holiday.holiday_date))
        return list(result.scalars().all())
