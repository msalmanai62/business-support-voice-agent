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


