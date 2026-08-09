"""
Phone number formatting and validation utilities.
Ensures consistent E.164 format across the application.
"""

import re
from typing import Optional


def format_phone_number(phone: str) -> str:
    """
    Format a phone number to E.164 standard format.
    
    E.164 format: +[country_code][number]
    Example: +15551234567
    
    Args:
        phone: Phone number in any format (with or without +, spaces, dashes, parentheses)
    
    Returns:
        Phone number in E.164 format
    
    Raises:
        ValueError: If phone number is invalid or cannot be formatted
    """
    if not phone:
        raise ValueError("Phone number cannot be empty")
    
    # Remove all non-digit characters except +
    cleaned = re.sub(r'[^\d+]', '', phone)
    
    # If starts with +, it's already in international format
    if cleaned.startswith('+'):
        # Remove the + for validation, then add it back
        digits = cleaned[1:]
        if not digits.isdigit() or len(digits) < 10:
            raise ValueError(f"Invalid phone number format: {phone}")
        return f"+{digits}"
    
    # If no +, assume it needs to be formatted
    # Remove any leading 0 if present
    if cleaned.startswith('0'):
        cleaned = cleaned[1:]
    
    # Check if it's a valid number (at least 10 digits)
    if not cleaned.isdigit() or len(cleaned) < 10:
        raise ValueError(f"Invalid phone number format: {phone}")
    
    # If it's 10 digits, assume US/Canada and add +1
    if len(cleaned) == 10:
        return f"+1{cleaned}"
    
    # If it's 11 digits and starts with 1, add +
    if len(cleaned) == 11 and cleaned.startswith('1'):
        return f"+{cleaned}"
    
    # If it's more than 11 digits, assume it already includes country code
    return f"+{cleaned}"


def validate_phone_number(phone: str) -> bool:
    """
    Validate if a phone number is in valid E.164 format.
    
    Args:
        phone: Phone number to validate
    
    Returns:
        True if valid, False otherwise
    """
    if not phone:
        return False
    
    # E.164 format: starts with +, followed by 10-15 digits
    pattern = r'^\+[1-9]\d{6,14}$'
    return bool(re.match(pattern, phone))


def is_web_call(phone: Optional[str]) -> bool:
    """
    Check if this is a web call (no real phone number).
    
    Args:
        phone: Phone number from call metadata
    
    Returns:
        True if web call (no phone or placeholder), False otherwise
    """
    if not phone:
        return True
    
    # Common placeholder numbers for web/dev calls
    placeholders = ['+1234567890', '+0000000000', '+1111111111']
    return phone in placeholders or not validate_phone_number(phone)
