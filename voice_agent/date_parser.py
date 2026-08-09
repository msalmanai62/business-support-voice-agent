"""
Natural language date and time parsing utilities for consultation scheduling.
Handles expressions like "tomorrow", "next Monday", "around 3 PM", "morning", etc.
"""

import re
from datetime import datetime, date, time, timedelta
from typing import Optional, Tuple
import logging

logger = logging.getLogger(__name__)


class DateParser:
    """Parse natural language date expressions into structured date objects."""
    
    # Common patterns
    TODAY_PATTERNS = [r'\btoday\b', r'\bnow\b']
    TOMORROW_PATTERNS = [r'\btomorrow\b']
    NEXT_DAY_PATTERNS = [r'\bnext\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b']
    THIS_DAY_PATTERNS = [r'\bthis\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b']
    DAY_NAME_PATTERNS = [r'\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b']
    IN_DAYS_PATTERNS = [r'\bin\s+(\d+)\s+days?\b']
    NEXT_WEEK_PATTERNS = [r'\bnext\s+week\b']
    
    DAY_MAP = {
        'monday': 0,
        'tuesday': 1,
        'wednesday': 2,
        'thursday': 3,
        'friday': 4,
        'saturday': 5,
        'sunday': 6,
    }
    
    @staticmethod
    def parse_date(text: str, reference_date: Optional[date] = None) -> Optional[date]:
        """
        Parse a natural language date expression.
        
        Args:
            text: Natural language date expression (e.g., "tomorrow", "next Monday")
            reference_date: Reference date for relative calculations (defaults to today)
        
        Returns:
            Parsed date or None if parsing failed
        """
        if not text:
            return None
        
        text_lower = text.lower().strip()
        ref_date = reference_date or date.today()
        
        # Try today
        for pattern in DateParser.TODAY_PATTERNS:
            if re.search(pattern, text_lower):
                return ref_date
        
        # Try tomorrow
        for pattern in DateParser.TOMORROW_PATTERNS:
            if re.search(pattern, text_lower):
                return ref_date + timedelta(days=1)
        
        # Try "next [day]"
        for pattern in DateParser.NEXT_DAY_PATTERNS:
            match = re.search(pattern, text_lower)
            if match:
                day_name = match.group(1)
                target_day = DateParser.DAY_MAP.get(day_name)
                if target_day is not None:
                    days_ahead = (target_day - ref_date.weekday() + 7) % 7
                    if days_ahead == 0:
                        days_ahead = 7
                    return ref_date + timedelta(days=days_ahead)
        
        # Try "this [day]"
        for pattern in DateParser.THIS_DAY_PATTERNS:
            match = re.search(pattern, text_lower)
            if match:
                day_name = match.group(1)
                target_day = DateParser.DAY_MAP.get(day_name)
                if target_day is not None:
                    days_ahead = (target_day - ref_date.weekday()) % 7
                    if days_ahead == 0:
                        days_ahead = 7
                    return ref_date + timedelta(days=days_ahead)
        
        # Try "in X days"
        for pattern in DateParser.IN_DAYS_PATTERNS:
            match = re.search(pattern, text_lower)
            if match:
                days = int(match.group(1))
                return ref_date + timedelta(days=days)
        
        # Try "next week"
        for pattern in DateParser.NEXT_WEEK_PATTERNS:
            if re.search(pattern, text_lower):
                return ref_date + timedelta(weeks=1)
        
        # Try standalone day name (assumes next occurrence)
        for pattern in DateParser.DAY_NAME_PATTERNS:
            match = re.search(pattern, text_lower)
            if match:
                day_name = match.group(1)
                target_day = DateParser.DAY_MAP.get(day_name)
                if target_day is not None:
                    days_ahead = (target_day - ref_date.weekday()) % 7
                    if days_ahead == 0:
                        days_ahead = 7
                    return ref_date + timedelta(days=days_ahead)
        
        # Try ISO format (YYYY-MM-DD)
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
        
        # Try common date formats
        common_formats = [
            '%Y-%m-%d',
            '%m/%d/%Y',
            '%d/%m/%Y',
            '%B %d, %Y',
            '%b %d, %Y',
        ]
        
        for fmt in common_formats:
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        
        logger.warning(f"Could not parse date: {text}")
        return None
    
    @staticmethod
    def parse_time(text: str, reference_time: Optional[time] = None) -> Optional[time]:
        """
        Parse a natural language time expression.
        
        Args:
            text: Natural language time expression (e.g., "3 PM", "morning", "after lunch")
            reference_time: Reference time for relative calculations (defaults to now)
        
        Returns:
            Parsed time or None if parsing failed
        """
        if not text:
            return None
        
        text_lower = text.lower().strip()
        
        # Try "morning" (default to 9 AM)
        if re.search(r'\bmorning\b', text_lower):
            return time(9, 0)
        
        # Try "afternoon" (default to 2 PM)
        if re.search(r'\bafternoon\b', text_lower):
            return time(14, 0)
        
        # Try "evening" (default to 6 PM)
        if re.search(r'\bevening\b', text_lower):
            return time(18, 0)
        
        # Try "noon" (12 PM)
        if re.search(r'\bnoon\b', text_lower):
            return time(12, 0)
        
        # Try "midnight" (12 AM)
        if re.search(r'\bmidnight\b', text_lower):
            return time(0, 0)
        
        # Try "after lunch" (1 PM)
        if re.search(r'\bafter\s+lunch\b', text_lower):
            return time(13, 0)
        
        # Try "around X" where X is a time
        around_match = re.search(r'\baround\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b', text_lower)
        if around_match:
            hour = int(around_match.group(1))
            minute = int(around_match.group(2)) if around_match.group(2) else 0
            meridiem = around_match.group(3)
            return DateParser._parse_hour_minute(hour, minute, meridiem)
        
        # Try standard time formats
        # HH:MM AM/PM
        time_match = re.search(r'(\d{1,2}):(\d{2})\s*(am|pm)?\b', text_lower)
        if time_match:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2))
            meridiem = time_match.group(3)
            return DateParser._parse_hour_minute(hour, minute, meridiem)
        
        # Try "X AM/PM" without colon
        simple_match = re.search(r'(\d{1,2})\s*(am|pm)\b', text_lower)
        if simple_match:
            hour = int(simple_match.group(1))
            minute = 0
            meridiem = simple_match.group(2)
            return DateParser._parse_hour_minute(hour, minute, meridiem)
        
        logger.warning(f"Could not parse time: {text}")
        return None
    
    @staticmethod
    def _parse_hour_minute(hour: int, minute: int, meridiem: Optional[str]) -> time:
        """Parse hour/minute with optional AM/PM."""
        if meridiem:
            if meridiem.lower() == 'pm' and hour != 12:
                hour += 12
            elif meridiem.lower() == 'am' and hour == 12:
                hour = 0
        return time(hour, minute)
    
    @staticmethod
    def parse_datetime(text: str, reference_date: Optional[date] = None) -> Tuple[Optional[date], Optional[str]]:
        """
        Parse a natural language expression that may contain both date and time.
        
        Args:
            text: Natural language expression (e.g., "tomorrow at 3 PM")
            reference_date: Reference date for relative calculations
        
        Returns:
            Tuple of (parsed_date, time_text) where time_text is the unparsed time portion
        """
        if not text:
            return None, None
        
        text_lower = text.lower()
        
        # Try to extract date and time separately
        date_result = DateParser.parse_date(text, reference_date)
        
        # Extract time portion for separate parsing
        time_text = text
        # Remove common date words to isolate time
        for pattern in DateParser.TODAY_PATTERNS + DateParser.TOMORROW_PATTERNS + DateParser.NEXT_DAY_PATTERNS + DateParser.THIS_DAY_PATTERNS + DateParser.NEXT_WEEK_PATTERNS:
            time_text = re.sub(pattern, '', time_text, flags=re.IGNORECASE)
        
        # Remove day names
        for day in DateHandler.DAY_MAP.keys():
            time_text = re.sub(rf'\b{day}\b', '', time_text, flags=re.IGNORECASE)
        
        # Remove "in X days"
        time_text = re.sub(r'\bin\s+\d+\s+days?\b', '', time_text, flags=re.IGNORECASE)
        
        time_text = time_text.strip()
        
        return date_result, time_text if time_text else None


class TimeParser:
    """Parse natural language time expressions."""
    
    @staticmethod
    def parse_duration(text: str) -> Optional[int]:
        """
        Parse duration from natural language.
        
        Args:
            text: Text like "30 minutes", "1 hour", "2 hours"
        
        Returns:
            Duration in minutes or None
        """
        if not text:
            return None
        
        text_lower = text.lower().strip()
        
        # Try "X minutes"
        minutes_match = re.search(r'(\d+)\s+minutes?', text_lower)
        if minutes_match:
            return int(minutes_match.group(1))
        
        # Try "X hours"
        hours_match = re.search(r'(\d+)\s+hours?', text_lower)
        if hours_match:
            return int(hours_match.group(1)) * 60
        
        # Try "half hour"
        if re.search(r'\bhalf\s+hour\b', text_lower):
            return 30
        
        # Try "quarter hour"
        if re.search(r'\bquarter\s+hour\b', text_lower):
            return 15
        
        # Try just a number (assume minutes)
        number_match = re.search(r'^(\d+)$', text_lower)
        if number_match:
            return int(number_match.group(1))
        
        return None


class ConsultationParser:
    """Parse consultation-related natural language expressions."""
    
    @staticmethod
    def extract_phone_number(text: str) -> Optional[str]:
        """Extract phone number from text."""
        # Try E.164 format
        e164_match = re.search(r'\+?\d{10,15}', text)
        if e164_match:
            return e164_match.group(0)
        
        # Try US format with separators
        us_match = re.search(r'(\d{3})[-.\s]?(\d{3})[-.\s]?(\d{4})', text)
        if us_match:
            return f"+1{us_match.group(1)}{us_match.group(2)}{us_match.group(3)}"
        
        return None
    
    @staticmethod
    def parse_consultation_request(text: str, reference_date: Optional[date] = None) -> dict:
        """
        Parse a complete consultation request from natural language.
        
        Args:
            text: Natural language consultation request
            reference_date: Reference date for relative calculations
        
        Returns:
            Dictionary with parsed fields (phone_number, topic, date, time, duration, notes)
        """
        result = {
            'phone_number': None,
            'topic': None,
            'date': None,
            'time': None,
            'duration': None,
            'notes': None,
        }
        
        text_lower = text.lower()
        
        # Extract phone number
        result['phone_number'] = ConsultationParser.extract_phone_number(text)
        
        # Parse date
        result['date'] = DateParser.parse_date(text, reference_date)
        
        # Parse time
        result['time'] = DateParser.parse_time(text)
        
        # Parse duration
        result['duration'] = TimeParser.parse_duration(text)
        
        # Try to extract topic (anything that's not date/time/phone)
        # This is a simple heuristic - in production, use NLP
        topic_text = text
        if result['phone_number']:
            topic_text = topic_text.replace(result['phone_number'], '')
        # Remove common time/date words
        for word in ['tomorrow', 'today', 'next week', 'morning', 'afternoon', 'evening', 'noon', 'minutes', 'hour', 'hours', 'am', 'pm']:
            topic_text = re.sub(rf'\b{word}\b', '', topic_text, flags=re.IGNORECASE)
        topic_text = topic_text.strip()
        
        if topic_text and len(topic_text) > 3:
            result['topic'] = topic_text
        
        return result
