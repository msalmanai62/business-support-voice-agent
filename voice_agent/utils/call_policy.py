"""
Call Policy Validation Utilities
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, Any

import pytz

logger = logging.getLogger(__name__)


def validate_call_window(
    call_window_start: str,
    call_window_end: str,
    timezone_str: str
) -> Dict[str, Any]:
    """
    Validate that current time is within call window
    
    Args:
        call_window_start: Start time in HH:MM format
        call_window_end: End time in HH:MM format
        timezone_str: Timezone string (e.g., America/New_York)
        
    Returns:
        Dict with 'allowed' boolean and 'reason' string
    """
    try:
        # Parse call window times
        start_hour, start_min = map(int, call_window_start.split(':'))
        end_hour, end_min = map(int, call_window_end.split(':'))
        
        # Get current time in specified timezone
        tz = pytz.timezone(timezone_str)
        current_time = datetime.now(tz)
        
        # Create time objects for comparison
        call_start = current_time.replace(
            hour=start_hour, minute=start_min, second=0, microsecond=0
        )
        call_end = current_time.replace(
            hour=end_hour, minute=end_min, second=0, microsecond=0
        )
        
        # Handle overnight windows (e.g., 20:00-08:00)
        if call_end <= call_start:
            call_end += timedelta(days=1)
            
            if current_time.hour >= start_hour:
                in_window = current_time >= call_start
            else:
                in_window = current_time <= call_end
        else:
            in_window = call_start <= current_time <= call_end
        
        if in_window:
            return {'allowed': True, 'reason': ''}
        else:
            return {
                'allowed': False,
                'reason': f"Current time {current_time.strftime('%H:%M')} is outside call window {call_window_start}-{call_window_end}"
            }
            
    except Exception as e:
        logger.error(f"Error validating call window: {e}")
        return {'allowed': False, 'reason': f"Invalid call window format: {e}"}


def should_make_call(
    correlation_id: str,
    attempt_number: int,
    max_attempts: int,
    first_attempt_time: datetime,
    retry_interval_minutes: int,
    timebox_hours: int
) -> Dict[str, Any]:
    """
    Comprehensive call policy validation
    
    Returns:
        Dict with 'allowed' boolean and 'reason' string
    """
    now = datetime.now(timezone.utc)
    
    # Check max attempts
    if attempt_number > max_attempts:
        return {
            'allowed': False,
            'reason': f"Exceeded max attempts ({max_attempts})"
        }
    
    # Check timebox expiration
    timebox_end = first_attempt_time + timedelta(hours=timebox_hours)
    if now > timebox_end:
        return {
            'allowed': False,
            'reason': f"Timebox expired ({timebox_hours} hours from first attempt)"
        }
    
    # Check retry interval
    time_since_first = now - first_attempt_time
    retry_window = timedelta(minutes=retry_interval_minutes)
    
    if time_since_first < retry_window:
        minutes_remaining = int((retry_window - time_since_first).total_seconds() / 60)
        return {
            'allowed': False,
            'reason': f"Retry interval not met. Wait {minutes_remaining} more minutes."
        }
    
    return {'allowed': True, 'reason': ''}


def get_retry_eligible_dispositions() -> list:
    """Get list of dispositions that should trigger a retry"""
    from voice_agent.models import Disposition
    
    return [
        Disposition.NO_ANSWER,
        Disposition.VOICEMAIL_LEFT,
        Disposition.NO_RESPONSE,
        Disposition.CALL_FAILED,
    ]


def should_retry_call(disposition: str) -> bool:
    """Check if a call disposition should trigger a retry"""
    from voice_agent.models import Disposition
    
    retry_dispositions = get_retry_eligible_dispositions()
    
    try:
        disp_enum = Disposition(disposition)
        return disp_enum in retry_dispositions
    except ValueError:
        return False
