"""
Set up default business hours for the voice agent.
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from voice_agent.database import get_async_db_session
from voice_agent.consultation_db import BusinessHoursRepo
from datetime import time


async def main():
    """Set up default business hours."""
    print("=" * 80)
    print("Setting Up Default Business Hours")
    print("=" * 80)
    
    async with get_async_db_session() as db:
        # Clear existing business hours
        await BusinessHoursRepo.delete_all_business_hours(db)
        print("Cleared existing business hours")
        
        # Set business hours for weekdays (Monday-Friday: 9 AM - 5 PM UTC)
        # Saturday: 9 AM - 1 PM UTC
        # Sunday: Closed
        
        business_hours_data = [
            {"day_of_week": 0, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC", "available": True},  # Monday
            {"day_of_week": 1, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC", "available": True},  # Tuesday
            {"day_of_week": 2, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC", "available": True},  # Wednesday
            {"day_of_week": 3, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC", "available": True},  # Thursday
            {"day_of_week": 4, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC", "available": True},  # Friday
            {"day_of_week": 5, "start_time": time(9, 0), "end_time": time(13, 0), "timezone": "UTC", "available": True},  # Saturday (9 AM - 1 PM)
            {"day_of_week": 6, "start_time": time(9, 0), "end_time": time(17, 0), "timezone": "UTC", "available": False},  # Sunday (closed)
        ]
        
        day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        
        for bh_data in business_hours_data:
            bh = await BusinessHoursRepo.set_business_hours(
                session=db,
                day_of_week=bh_data["day_of_week"],
                start_time=bh_data["start_time"],
                end_time=bh_data["end_time"],
                timezone_str=bh_data["timezone"],
                is_available=bh_data["available"],
            )
            status = "Open" if bh_data["available"] else "Closed"
            print(f"✓ {day_names[bh_data['day_of_week']]}: {bh.start_time} - {bh.end_time} ({status})")
        
        # Verify
        print("\n=== Verification ===")
        all_hours = await BusinessHoursRepo.get_all_business_hours(db)
        print(f"Total business hours configured: {len(all_hours)}")
        
        print("\n" + "=" * 80)
        print("Business hours setup completed!")
        print("=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
