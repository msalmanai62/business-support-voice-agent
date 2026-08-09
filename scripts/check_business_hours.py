"""
Check current business hours and holidays in the database.
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from voice_agent.database import get_async_db_session
from voice_agent.consultation_db import BusinessHoursRepo, HolidayRepo
from datetime import date


async def main():
    """Check current business hours and holidays."""
    print("=" * 80)
    print("Current Business Hours and Holidays")
    print("=" * 80)
    
    async with get_async_db_session() as db:
        # Check business hours
        print("\n=== Business Hours ===")
        business_hours = await BusinessHoursRepo.get_all_business_hours(db)
        
        if not business_hours:
            print("✗ No business hours configured!")
        else:
            print(f"Found {len(business_hours)} business hours entries:")
            for bh in business_hours:
                day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
                print(f"  - {day_names[bh.day_of_week]}: {bh.start_time} - {bh.end_time} ({bh.timezone})")
                print(f"    Available: {bh.is_available}")
        
        # Check holidays
        print("\n=== Holidays ===")
        holidays = await HolidayRepo.get_all_holidays(db)
        
        if not holidays:
            print("✗ No holidays configured!")
        else:
            print(f"Found {len(holidays)} holidays:")
            for holiday in holidays:
                print(f"  - {holiday.holiday_date}: {holiday.name}")
                print(f"    Recurring: {holiday.is_recurring}")
                if holiday.start_time and holiday.end_time:
                    print(f"    Time: {holiday.start_time} - {holiday.end_time}")
        
        # Check specific date (August 10, 2026)
        print("\n=== August 10, 2026 (Monday) ===")
        aug_10 = date(2026, 8, 10)
        day_of_week = aug_10.weekday()
        day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        print(f"Day of week: {day_names[day_of_week]}")
        
        # Check if business hours exist for this day
        from sqlalchemy import select, and_
        from voice_agent.models import BusinessHours
        result = await db.execute(
            select(BusinessHours).where(
                and_(
                    BusinessHours.day_of_week == day_of_week,
                    BusinessHours.timezone == "UTC",
                    BusinessHours.is_available == True
                )
            )
        )
        bh_for_day = result.scalar_one_or_none()
        
        if bh_for_day:
            print(f"Business hours: {bh_for_day.start_time} - {bh_for_day.end_time}")
        else:
            print("✗ No business hours configured for Monday in UTC timezone")
        
        # Check if it's a holiday
        from voice_agent.models import Holiday
        from sqlalchemy import func
        result = await db.execute(
            select(Holiday).where(Holiday.holiday_date == aug_10)
        )
        holiday = result.scalar_one_or_none()
        
        if holiday:
            print(f"✗ Holiday: {holiday.name}")
        else:
            # Check recurring
            result = await db.execute(
                select(Holiday).where(
                    and_(
                        Holiday.is_recurring == True,
                        func.extract('month', Holiday.holiday_date) == aug_10.month,
                        func.extract('day', Holiday.holiday_date) == aug_10.day
                    )
                )
            )
            recurring = result.scalar_one_or_none()
            if recurring:
                print(f"✗ Recurring holiday: {recurring.name}")
            else:
                print("✓ Not a holiday")
    
    print("\n" + "=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
