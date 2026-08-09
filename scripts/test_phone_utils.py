"""
Test phone number formatting utilities.
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from voice_agent.phone_utils import format_phone_number, validate_phone_number, is_web_call


def test_format_phone_number():
    """Test phone number formatting."""
    print("=" * 80)
    print("Testing Phone Number Formatting")
    print("=" * 80)
    
    test_cases = [
        ("+15551234567", "+15551234567"),  # Already E.164
        ("15551234567", "+15551234567"),  # 11 digits with country code
        ("5551234567", "+15551234567"),  # 10 digits (US)
        ("(555) 123-4567", "+15551234567"),  # US format with formatting
        ("555-123-4567", "+15551234567"),  # US format with dashes
        ("+44 20 1234 5678", "+442012345678"),  # UK format
        ("442012345678", "+442012345678"),  # UK without +
    ]
    
    for input_phone, expected in test_cases:
        try:
            result = format_phone_number(input_phone)
            status = "✓" if result == expected else "✗"
            print(f"{status} {input_phone} -> {result} (expected: {expected})")
        except Exception as e:
            print(f"✗ {input_phone} -> ERROR: {e}")


def test_validate_phone_number():
    """Test phone number validation."""
    print("\n" + "=" * 80)
    print("Testing Phone Number Validation")
    print("=" * 80)
    
    test_cases = [
        ("+15551234567", True),
        ("+442012345678", True),
        ("15551234567", False),  # Missing +
        ("5551234567", False),  # Missing country code
        ("", False),  # Empty
        ("+123", False),  # Too short
    ]
    
    for phone, expected in test_cases:
        result = validate_phone_number(phone)
        status = "✓" if result == expected else "✗"
        print(f"{status} {phone} -> {result} (expected: {expected})")


def test_is_web_call():
    """Test web call detection."""
    print("\n" + "=" * 80)
    print("Testing Web Call Detection")
    print("=" * 80)
    
    test_cases = [
        (None, True),
        ("", True),
        ("+1234567890", True),  # Placeholder
        ("+0000000000", True),  # Placeholder
        ("+1111111111", True),  # Placeholder
        ("+15551234567", False),  # Real number
        ("+442012345678", False),  # Real number
    ]
    
    for phone, expected in test_cases:
        result = is_web_call(phone)
        status = "✓" if result == expected else "✗"
        print(f"{status} {phone} -> {result} (expected: {expected})")


if __name__ == "__main__":
    test_format_phone_number()
    test_validate_phone_number()
    test_is_web_call()
    print("\n" + "=" * 80)
    print("All tests completed!")
    print("=" * 80)
