"""
Consultation scheduling tools for the voice agent.
These are standalone functions that can be registered as agent tools.
"""

import logging
from datetime import datetime, time, date, timedelta
from typing import Optional, List, Dict, Any

from voice_agent.database import get_async_db_session
from voice_agent.consultation_db import ConsultationRepo
from voice_agent.models import ConsultationStatus
from voice_agent.phone_utils import format_phone_number

logger = logging.getLogger(__name__)


async def schedule_consultation(
    phone_number: str,
    topic: str,
    consultation_date: str,
    start_time: str,
    duration_minutes: int,
    timezone: str = "UTC",
    notes: str = "",
) -> str:
    """
    Schedule a consultation after checking availability.
    
    Args:
        phone_number: User's phone number in E.164 format (e.g., +15551234567)
        topic: Topic or reason for the consultation
        consultation_date: Date of consultation in ISO format (YYYY-MM-DD)
        start_time: Start time in HH:MM format (24-hour)
        duration_minutes: Duration in minutes (15, 30, or 60)
        timezone: Timezone (e.g., America/New_York)
        notes: Optional notes for the consultation
    """
    try:
        # Format phone number to E.164
        formatted_phone = format_phone_number(phone_number)
        
        # Parse date and time
        consultation_date_parsed = date.fromisoformat(consultation_date)
        start_time_parsed = time.fromisoformat(start_time)
        
        # Calculate end time
        end_datetime = datetime.combine(
            datetime.min, start_time_parsed
        ) + timedelta(minutes=duration_minutes)
        end_time = end_datetime.time()
        
        # Check availability
        async with get_async_db_session() as db:
            is_available, reason = await ConsultationRepo.check_availability(
                session=db,
                consultation_date=consultation_date_parsed,
                start_time=start_time_parsed,
                end_time=end_time,
                timezone_str=timezone,
            )
            
            if not is_available:
                return f"I'm sorry, that time slot is not available: {reason}. Would you like me to find an alternative time?"
            
            # Create consultation
            consultation = await ConsultationRepo.create_consultation(
                session=db,
                phone_number=formatted_phone,
                topic=topic,
                consultation_date=consultation_date_parsed,
                start_time=start_time_parsed,
                end_time=end_time,
                duration_minutes=duration_minutes,
                timezone_str=timezone,
                notes=notes,
            )
            
            return f"Great! I've scheduled your consultation. Your consultation ID is {consultation.consultation_id}. You have a {duration_minutes}-minute consultation about {topic} on {consultation_date} at {start_time} ({timezone})."
    
    except ValueError as e:
        logger.error(f"Error parsing date/time: {e}")
        return f"I had trouble understanding the date or time format. Could you please provide the date as YYYY-MM-DD and time as HH:MM?"
    except Exception as e:
        logger.error(f"Error scheduling consultation: {e}", exc_info=True)
        return "I'm sorry, I encountered an error while scheduling your consultation. Please try again."


async def check_availability(
    consultation_date: str,
    start_time: str,
    duration_minutes: int,
    timezone: str = "UTC",
) -> str:
    """
    Check availability for a specific time slot.
    
    Args:
        consultation_date: Date to check in ISO format (YYYY-MM-DD)
        start_time: Start time in HH:MM format (24-hour)
        duration_minutes: Duration in minutes (15, 30, or 60)
        timezone: Timezone (e.g., America/New_York)
    """
    try:
        consultation_date_parsed = date.fromisoformat(consultation_date)
        start_time_parsed = time.fromisoformat(start_time)
        end_time = (datetime.combine(datetime.min, start_time_parsed) + 
                    timedelta(minutes=duration_minutes)).time()
        
        async with get_async_db_session() as db:
            is_available, reason = await ConsultationRepo.check_availability(
                session=db,
                consultation_date=consultation_date_parsed,
                start_time=start_time_parsed,
                end_time=end_time,
                timezone_str=timezone,
            )
            
            if is_available:
                return f"Yes, {consultation_date} at {start_time} for {duration_minutes} minutes is available."
            else:
                return f"No, that time is not available: {reason}. Would you like me to suggest some alternative times?"
    
    except ValueError as e:
        logger.error(f"Error parsing date/time: {e}")
        return "I had trouble understanding the date or time format. Please use YYYY-MM-DD for date and HH:MM for time."
    except Exception as e:
        logger.error(f"Error checking availability: {e}", exc_info=True)
        return "I'm sorry, I encountered an error while checking availability. Please try again."


async def find_available_slots(
    requested_date: str,
    requested_time: str,
    duration_minutes: int,
    timezone: str = "UTC",
    num_slots: int = 3,
) -> str:
    """
    Find available time slots near the requested time.
    
    Args:
        requested_date: Preferred date in ISO format (YYYY-MM-DD)
        requested_time: Preferred time in HH:MM format (24-hour)
        duration_minutes: Duration in minutes (15, 30, or 60)
        timezone: Timezone (e.g., America/New_York)
        num_slots: Number of slots to return (1-10)
    """
    try:
        requested_date_parsed = date.fromisoformat(requested_date)
        requested_time_parsed = time.fromisoformat(requested_time)
        
        async with get_async_db_session() as db:
            slots = await ConsultationRepo.find_nearest_available_slots(
                session=db,
                requested_date=requested_date_parsed,
                requested_time=requested_time_parsed,
                duration_minutes=duration_minutes,
                timezone_str=timezone,
                num_slots=num_slots,
                search_days=7,
            )
            
            if not slots:
                return f"I couldn't find any available slots in the next 7 days for {duration_minutes}-minute consultations. Would you like to try a different date or duration?"
            
            slot_descriptions = []
            for i, slot in enumerate(slots, 1):
                slot_descriptions.append(
                    f"{i}. {slot['date']} at {slot['start_time']} ({slot['timezone']})"
                )
            
            return f"I found these available slots:\n" + "\n".join(slot_descriptions) + "\nWhich one would you prefer?"
    
    except ValueError as e:
        logger.error(f"Error parsing date/time: {e}")
        return "I had trouble understanding the date or time format. Please use YYYY-MM-DD for date and HH:MM for time."
    except Exception as e:
        logger.error(f"Error finding slots: {e}", exc_info=True)
        return "I'm sorry, I encountered an error while finding available slots. Please try again."


async def get_consultations(
    phone_number: str,
) -> str:
    """
    Get consultations for a phone number.
    
    Args:
        phone_number: User's phone number in E.164 format
    """
    try:
        # Format phone number to E.164
        formatted_phone = format_phone_number(phone_number)
        
        async with get_async_db_session() as db:
            consultations = await ConsultationRepo.get_consultations_by_phone(
                session=db,
                phone_number=formatted_phone,
                status=ConsultationStatus.SCHEDULED,
                from_date=date.today(),
            )
            
            if not consultations:
                return f"You don't have any upcoming consultations scheduled for phone number {phone_number}."
            
            consultation_list = []
            for consultation in consultations:
                consultation_list.append(
                    f"- {consultation.consultation_date} at {consultation.start_time} ({consultation.duration_minutes} min) - {consultation.topic} (ID: {consultation.consultation_id})"
                )
            
            return f"You have {len(consultations)} upcoming consultation(s):\n" + "\n".join(consultation_list)
    
    except Exception as e:
        logger.error(f"Error getting consultations: {e}", exc_info=True)
        return "I'm sorry, I encountered an error while retrieving your consultations. Please try again."


async def update_consultation(
    consultation_id: str,
    new_date: str = "",
    new_time: str = "",
    new_duration: int = 0,
    new_topic: str = "",
    new_notes: str = "",
    timezone: str = "UTC",
) -> str:
    """
    Update an existing consultation.
    
    Args:
        consultation_id: The consultation ID to update
        new_date: New date in ISO format (YYYY-MM-DD)
        new_time: New start time in HH:MM format
        new_duration: New duration in minutes (15, 30, or 60)
        new_topic: New topic for the consultation
        new_notes: New notes for the consultation
        timezone: Timezone
    """
    try:
        # Parse date/time if provided
        consultation_date_parsed = None
        start_time_parsed = None
        end_time = None
        
        if new_date:
            consultation_date_parsed = date.fromisoformat(new_date)
        if new_time:
            start_time_parsed = time.fromisoformat(new_time)
        if new_time and new_duration:
            end_datetime = datetime.combine(
                datetime.min, start_time_parsed
            ) + timedelta(minutes=new_duration)
            end_time = end_datetime.time()
        
        async with get_async_db_session() as db:
            # Get existing consultation
            existing = await ConsultationRepo.get_consultation_by_id(db, consultation_id)
            if not existing:
                return f"I couldn't find a consultation with ID {consultation_id}. Please check the ID and try again."
            
            # Check availability if date/time is changing
            if consultation_date_parsed or start_time_parsed or new_duration:
                check_date = consultation_date_parsed or existing.consultation_date
                check_start = start_time_parsed or existing.start_time
                check_end = end_time or existing.end_time
                check_tz = timezone
                
                is_available, reason = await ConsultationRepo.check_availability(
                    session=db,
                    consultation_date=check_date,
                    start_time=check_start,
                    end_time=check_end,
                    timezone_str=check_tz,
                    exclude_consultation_id=consultation_id,
                )
                
                if not is_available:
                    return f"The new time slot is not available: {reason}. Would you like me to suggest some alternatives?"
            
            # Update consultation
            updated = await ConsultationRepo.update_consultation(
                session=db,
                consultation_id=consultation_id,
                topic=new_topic,
                consultation_date=consultation_date_parsed,
                start_time=start_time_parsed,
                end_time=end_time,
                duration_minutes=new_duration,
                timezone_str=timezone if timezone != "UTC" else None,
                notes=new_notes,
            )
            
            return f"I've updated your consultation {consultation_id}. Your consultation is now scheduled for {updated.consultation_date} at {updated.start_time} ({updated.timezone})."
    
    except ValueError as e:
        logger.error(f"Error parsing date/time: {e}")
        return "I had trouble understanding the date or time format. Please use YYYY-MM-DD for date and HH:MM for time."
    except Exception as e:
        logger.error(f"Error updating consultation: {e}", exc_info=True)
        return "I'm sorry, I encountered an error while updating your consultation. Please try again."


async def cancel_consultation(
    consultation_id: str,
) -> str:
    """
    Cancel a consultation.
    
    Args:
        consultation_id: The consultation ID to cancel
    """
    try:
        async with get_async_db_session() as db:
            consultation = await ConsultationRepo.cancel_consultation(db, consultation_id)
            
            if not consultation:
                return f"I couldn't find a consultation with ID {consultation_id}. Please check the ID and try again."
            
            return f"I've cancelled your consultation {consultation_id}. The consultation about '{consultation.topic}' on {consultation.consultation_date} at {consultation.start_time} has been cancelled."
    
    except Exception as e:
        logger.error(f"Error cancelling consultation: {e}", exc_info=True)
        return "I'm sorry, I encountered an error while cancelling your consultation. Please try again."
