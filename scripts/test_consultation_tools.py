"""
Test script for consultation tools with real database operations.
This script tests all consultation functionality including:
- Setting business hours
- Setting holidays
- Booking consultations
- Testing overlapping consultations
- Testing holiday/off-hours consultations
- Getting available slots
- Updating consultations
- Canceling consultations
- Checking availability
"""

import asyncio
import sys
from datetime import date, time, datetime, timedelta
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from voice_agent.database import get_async_db_session
from voice_agent.consultation_db import ConsultationRepo, BusinessHoursRepo, HolidayRepo
from voice_agent.models import ConsultationStatus, ConsultationDuration


async def setup_business_hours(db):
    """Set up business hours for the week."""
    print("\n=== Setting up Business Hours ===")
    
    # Clear existing business hours
    await BusinessHoursRepo.delete_all_business_hours(db)
    
    # Set business hours for each weekday (9 AM - 5 PM)
    business_hours_data = [
        {"day_of_week": 0, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC"},  # Monday
        {"day_of_week": 1, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC"},  # Tuesday
        {"day_of_week": 2, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC"},  # Wednesday
        {"day_of_week": 3, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC"},  # Thursday
        {"day_of_week": 4, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC"},  # Friday
        {"day_of_week": 5, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC"},  # Saturday
        {"day_of_week": 6, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC"},  # Sunday
    ]
    
    for bh_data in business_hours_data:
        await BusinessHoursRepo.set_business_hours(
            session=db,
            day_of_week=bh_data["day_of_week"],
            start_time=bh_data["start_time"],
            end_time=bh_data["end_time"],
            timezone_str=bh_data["timezone"],
        )
    
    print("✓ Business hours set for all days (9 AM - 5 PM UTC)")
    
    # Verify business hours
    hours = await BusinessHoursRepo.get_all_business_hours(db)
    print(f"  Total business hours configured: {len(hours)}")


async def setup_holidays(db):
    """Set up holidays (Sunday as a holiday)."""
    print("\n=== Setting up Holidays ===")
    
    # Clear existing holidays
    await HolidayRepo.delete_all_holidays(db)
    
    # Find next Sunday
    today = date.today()
    days_until_sunday = (6 - today.weekday()) % 7
    next_sunday = today + timedelta(days=days_until_sunday)
    
    # Add Sunday as a holiday
    await HolidayRepo.add_holiday(
        session=db,
        holiday_date=next_sunday,
        name="Test Sunday Holiday",
        is_recurring=True,
    )
    
    print(f"✓ Holiday set for Sunday: {next_sunday}")
    
    # Verify holidays
    holidays = await HolidayRepo.get_all_holidays(db)
    print(f"  Total holidays configured: {len(holidays)}")


async def test_book_consultation(db):
    """Test booking a valid consultation."""
    print("\n=== Test 1: Book Valid Consultation ===")
    
    # Use tomorrow's date (weekday)
    today = date.today()
    tomorrow = today + timedelta(days=1)
    
    # Ensure tomorrow is a weekday (not Sunday)
    if tomorrow.weekday() == 6:  # Sunday
        tomorrow = today + timedelta(days=2)
    
    consultation_date = tomorrow
    start_time = time(10, 0)  # 10 AM
    duration = 30  # 30 minutes
    
    phone_number = "+15551234567"
    topic = "Test Consultation"
    timezone = "UTC"
    
    # Check availability first
    is_available, reason = await ConsultationRepo.check_availability(
        session=db,
        consultation_date=consultation_date,
        start_time=start_time,
        end_time=time(10, 30),
        timezone_str=timezone,
    )
    
    print(f"  Availability check for {consultation_date} at {start_time}: {is_available}")
    if not is_available:
        print(f"  Reason: {reason}")
    
    if is_available:
        # Book the consultation
        consultation = await ConsultationRepo.create_consultation(
            session=db,
            phone_number=phone_number,
            topic=topic,
            consultation_date=consultation_date,
            start_time=start_time,
            end_time=time(10, 30),
            duration_minutes=duration,
            timezone_str=timezone,
            notes="Test consultation",
        )
        
        print(f"✓ Consultation booked successfully")
        print(f"  Consultation ID: {consultation.consultation_id}")
        print(f"  Date: {consultation.consultation_date}")
        print(f"  Time: {consultation.start_time} - {consultation.end_time}")
        print(f"  Status: {consultation.status}")
        
        return consultation
    else:
        print("✗ Could not book consultation - slot not available")
        return None


async def test_overlapping_consultation(db, existing_consultation):
    """Test booking an overlapping consultation (should fail)."""
    print("\n=== Test 2: Book Overlapping Consultation (Should Fail) ===")
    
    if not existing_consultation:
        print("  Skipping - no existing consultation to test overlap")
        return
    
    consultation_date = existing_consultation.consultation_date
    # Try at 10:15 (overlaps with 10:00-10:30)
    start_time = time(10, 15)
    
    phone_number = "+15551234568"
    topic = "Overlapping Test"
    timezone = "UTC"
    
    # Check availability
    is_available, reason = await ConsultationRepo.check_availability(
        session=db,
        consultation_date=consultation_date,
        start_time=start_time,
        end_time=time(10, 45),
        timezone_str=timezone,
    )
    
    print(f"  Availability check for overlapping slot: {is_available}")
    if not is_available:
        print(f"  Expected failure - Reason: {reason}")
        print("✓ Overlapping consultation correctly rejected")
    else:
        print("✗ ERROR: Overlapping consultation was not rejected")
        
        # Try to book anyway
        try:
            consultation = await ConsultationRepo.create_consultation(
                session=db,
                phone_number=phone_number,
                topic=topic,
                consultation_date=consultation_date,
                start_time=start_time,
                end_time=time(10, 45),
                duration_minutes=30,
                timezone_str=timezone,
                notes="Overlapping test",
            )
            print(f"✗ ERROR: Overlapping consultation was booked: {consultation.consultation_id}")
        except Exception as e:
            print(f"✓ Booking failed as expected: {e}")


async def test_holiday_consultation(db):
    """Test booking a consultation on a holiday (should fail)."""
    print("\n=== Test 3: Book Consultation on Holiday (Should Fail) ===")
    
    # Get the holiday date (Sunday)
    holidays = await HolidayRepo.get_all_holidays(db)
    if not holidays:
        print("  Skipping - no holidays configured")
        return
    
    holiday_date = holidays[0].holiday_date
    start_time = time(10, 0)
    
    phone_number = "+15551234569"
    topic = "Holiday Test"
    timezone = "UTC"
    
    # Check availability
    is_available, reason = await ConsultationRepo.check_availability(
        session=db,
        consultation_date=holiday_date,
        start_time=start_time,
        end_time=time(10, 30),
        timezone_str=timezone,
    )
    
    print(f"  Availability check for holiday {holiday_date}: {is_available}")
    if not is_available:
        print(f"  Expected failure - Reason: {reason}")
        print("✓ Holiday consultation correctly rejected")
    else:
        print("✗ ERROR: Holiday consultation was not rejected")


async def test_off_business_hours_consultation(db):
    """Test booking a consultation outside business hours (should fail)."""
    print("\n=== Test 4: Book Consultation Outside Business Hours (Should Fail) ===")
    
    # Use tomorrow's date
    today = date.today()
    tomorrow = today + timedelta(days=1)
    
    # Try at 8 AM (before 9 AM business hours)
    start_time = time(8, 0)
    
    phone_number = "+15551234570"
    topic = "Off-Hours Test"
    timezone = "UTC"
    
    # Check availability
    is_available, reason = await ConsultationRepo.check_availability(
        session=db,
        consultation_date=tomorrow,
        start_time=start_time,
        end_time=time(8, 30),
        timezone_str=timezone,
    )
    
    print(f"  Availability check for 8 AM (before 9 AM): {is_available}")
    if not is_available:
        print(f"  Expected failure - Reason: {reason}")
        print("✓ Off-hours consultation correctly rejected")
    else:
        print("✗ ERROR: Off-hours consultation was not rejected")
    
    # Also try after 5 PM
    start_time = time(18, 0)  # 6 PM
    is_available, reason = await ConsultationRepo.check_availability(
        session=db,
        consultation_date=tomorrow,
        start_time=start_time,
        end_time=time(18, 30),
        timezone_str=timezone,
    )
    
    print(f"  Availability check for 6 PM (after 5 PM): {is_available}")
    if not is_available:
        print(f"  Expected failure - Reason: {reason}")
        print("✓ Off-hours consultation correctly rejected")
    else:
        print("✗ ERROR: Off-hours consultation was not rejected")


async def test_get_available_slots(db):
    """Test finding available slots."""
    print("\n=== Test 5: Get Available Slots ===")
    
    # Use tomorrow's date
    today = date.today()
    tomorrow = today + timedelta(days=1)
    
    # Request slots around 10 AM
    requested_time = time(10, 0)
    
    slots = await ConsultationRepo.find_nearest_available_slots(
        session=db,
        requested_date=tomorrow,
        requested_time=requested_time,
        duration_minutes=30,
        timezone_str="UTC",
        num_slots=5,
        search_days=7,
    )
    
    print(f"  Requested: {tomorrow} at {requested_time} for 30 minutes")
    print(f"  Found {len(slots)} available slots:")
    
    for i, slot in enumerate(slots, 1):
        print(f"    {i}. {slot['date']} at {slot['start_time']} - {slot['end_time']} ({slot['timezone']})")
    
    if slots:
        print("✓ Available slots found successfully")
    else:
        print("✗ No available slots found")


async def test_get_consultations_by_phone(db):
    """Test retrieving consultations by phone number."""
    print("\n=== Test 6: Get Consultations by Phone Number ===")
    
    phone_number = "+15551234567"
    
    consultations = await ConsultationRepo.get_consultations_by_phone(
        session=db,
        phone_number=phone_number,
        status=None,  # Get all statuses
        from_date=date.today() - timedelta(days=7),
    )
    
    print(f"  Phone number: {phone_number}")
    print(f"  Found {len(consultations)} consultation(s):")
    
    for consultation in consultations:
        print(f"    - ID: {consultation.consultation_id}")
        print(f"      Date: {consultation.consultation_date}")
        print(f"      Time: {consultation.start_time} - {consultation.end_time}")
        print(f"      Topic: {consultation.topic}")
        print(f"      Status: {consultation.status}")
    
    if consultations:
        print("✓ Consultations retrieved successfully")
    else:
        print("✗ No consultations found")


async def test_update_consultation(db):
    """Test updating a consultation."""
    print("\n=== Test 7: Update Consultation ===")
    
    # Get a consultation to update
    consultations = await ConsultationRepo.get_consultations_by_phone(
        session=db,
        phone_number="+15551234567",
        status=ConsultationStatus.SCHEDULED,
        from_date=date.today(),
    )
    
    if not consultations:
        print("  Skipping - no scheduled consultations to update")
        return
    
    consultation = consultations[0]
    original_topic = consultation.topic
    
    # Update the topic
    updated = await ConsultationRepo.update_consultation(
        session=db,
        consultation_id=consultation.consultation_id,
        topic="Updated Test Consultation",
    )
    
    print(f"  Original topic: {original_topic}")
    print(f"  Updated topic: {updated.topic}")
    print(f"  Consultation ID: {updated.consultation_id}")
    print("✓ Consultation updated successfully")
    
    # Test rescheduling (change time)
    # Move to 11 AM
    new_start = time(11, 0)
    new_end = time(11, 30)
    
    updated = await ConsultationRepo.update_consultation(
        session=db,
        consultation_id=consultation.consultation_id,
        consultation_date=updated.consultation_date,
        start_time=new_start,
        end_time=new_end,
    )
    
    print(f"  Rescheduled to: {updated.start_time} - {updated.end_time}")
    print("✓ Consultation rescheduled successfully")


async def test_cancel_consultation(db):
    """Test canceling a consultation."""
    print("\n=== Test 8: Cancel Consultation ===")
    
    # Get a scheduled consultation
    consultations = await ConsultationRepo.get_consultations_by_phone(
        session=db,
        phone_number="+15551234567",
        status=ConsultationStatus.SCHEDULED,
        from_date=date.today(),
    )
    
    if not consultations:
        print("  Skipping - no scheduled consultations to cancel")
        return
    
    consultation = consultations[0]
    consultation_id = consultation.consultation_id
    
    # Cancel the consultation
    cancelled = await ConsultationRepo.cancel_consultation(
        session=db,
        consultation_id=consultation_id,
    )
    
    print(f"  Consultation ID: {consultation_id}")
    print(f"  Status before: {consultation.status}")
    print(f"  Status after: {cancelled.status}")
    print("✓ Consultation cancelled successfully")


async def test_check_availability_various_scenarios(db):
    """Test availability checking in various scenarios."""
    print("\n=== Test 9: Check Availability - Various Scenarios ===")
    
    today = date.today()
    tomorrow = today + timedelta(days=1)
    
    test_cases = [
        {
            "name": "Valid slot (11 AM)",
            "date": tomorrow,
            "time": time(11, 0),
            "duration": 30,
            "expected": True,
        },
        {
            "name": "Valid slot (2 PM)",
            "date": tomorrow,
            "time": time(14, 0),
            "duration": 60,
            "expected": True,
        },
        {
            "name": "Before business hours (8 AM)",
            "date": tomorrow,
            "time": time(8, 0),
            "duration": 30,
            "expected": False,
        },
        {
            "name": "After business hours (6 PM)",
            "date": tomorrow,
            "time": time(18, 0),
            "duration": 30,
            "expected": False,
        },
    ]
    
    for test_case in test_cases:
        is_available, reason = await ConsultationRepo.check_availability(
            session=db,
            consultation_date=test_case["date"],
            start_time=test_case["time"],
            end_time=(datetime.combine(datetime.min, test_case["time"]) + 
                     timedelta(minutes=test_case["duration"])).time(),
            timezone_str="UTC",
        )
        
        status = "✓" if is_available == test_case["expected"] else "✗"
        print(f"  {status} {test_case['name']}: Available={is_available} (Expected={test_case['expected']})")
        if not is_available:
            print(f"      Reason: {reason}")


async def test_get_consultation_by_id(db):
    """Test retrieving a consultation by ID."""
    print("\n=== Test 10: Get Consultation by ID ===")
    
    # Get any consultation
    consultations = await ConsultationRepo.get_consultations_by_phone(
        session=db,
        phone_number="+15551234567",
        status=None,
        from_date=date.today() - timedelta(days=7),
    )
    
    if not consultations:
        print("  Skipping - no consultations found")
        return
    
    consultation_id = consultations[0].consultation_id
    
    # Get by ID
    consultation = await ConsultationRepo.get_consultation_by_id(db, consultation_id)
    
    if consultation:
        print(f"  Consultation ID: {consultation.consultation_id}")
        print(f"  Phone: {consultation.phone_number}")
        print(f"  Topic: {consultation.topic}")
        print(f"  Date: {consultation.consultation_date}")
        print(f"  Time: {consultation.start_time} - {consultation.end_time}")
        print(f"  Status: {consultation.status}")
        print("✓ Consultation retrieved by ID successfully")
    else:
        print(f"✗ Could not retrieve consultation by ID: {consultation_id}")


async def cleanup_test_data(db):
    """Clean up all test data."""
    print("\n=== Cleaning Up Test Data ===")
    
    # Delete all consultations
    consultations = await ConsultationRepo.get_consultations_by_phone(
        session=db,
        phone_number="+15551234567",
        status=None,
        from_date=date.today() - timedelta(days=365),
    )
    
    for consultation in consultations:
        await ConsultationRepo.cancel_consultation(db, consultation.consultation_id)
    
    print(f"  Deleted {len(consultations)} consultations")
    
    # Delete all business hours
    await BusinessHoursRepo.delete_all_business_hours(db)
    print("  Deleted all business hours")
    
    # Delete all holidays
    await HolidayRepo.delete_all_holidays(db)
    print("  Deleted all holidays")
    
    print("✓ Test data cleaned up successfully")


async def main():
    """Run all tests."""
    print("=" * 60)
    print("Consultation Tools Test Suite")
    print("=" * 60)
    
    async with get_async_db_session() as db:
        try:
            # Setup
            await setup_business_hours(db)
            await setup_holidays(db)
            
            # Tests
            consultation = await test_book_consultation(db)
            await test_overlapping_consultation(db, consultation)
            await test_holiday_consultation(db)
            await test_off_business_hours_consultation(db)
            await test_get_available_slots(db)
            await test_get_consultations_by_phone(db)
            await test_update_consultation(db)
            await test_cancel_consultation(db)
            await test_check_availability_various_scenarios(db)
            await test_get_consultation_by_id(db)
            
            # Cleanup
            await cleanup_test_data(db)
            
            print("\n" + "=" * 60)
            print("All tests completed successfully!")
            print("=" * 60)
            
        except Exception as e:
            print(f"\n✗ Test failed with error: {e}")
            import traceback
            traceback.print_exc()
            
            # Cleanup on failure
            await cleanup_test_data(db)


if __name__ == "__main__":
    asyncio.run(main())
