"""
Test availability for August 10, 2026 at 10 AM.
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from voice_agent.database import get_async_db_session
from voice_agent.consultation_db import ConsultationRepo
from datetime import date, time


async def main():
    """Test availability for August 10, 2026 at 10 AM."""
    print("=" * 80)
    print("Testing Availability for August 10, 2026 at 10 AM")
    print("=" * 80)
    
    async with get_async_db_session() as db:
        aug_10 = date(2026, 8, 10)
        start_time = time(10, 0)
        end_time = time(10, 30)
        timezone = "UTC"
        
        print(f"\nDate: {aug_10} (Monday)")
        print(f"Time: {start_time} - {end_time}")
        print(f"Timezone: {timezone}")
        print(f"Duration: 30 minutes")
        
        is_available, reason = await ConsultationRepo.check_availability(
            session=db,
            consultation_date=aug_10,
            start_time=start_time,
            end_time=end_time,
            timezone_str=timezone,
        )
        
        print(f"\nAvailability: {is_available}")
        if is_available:
            print("✓ Slot is available!")
        else:
            print(f"✗ Slot is not available")
            print(f"Reason: {reason}")
        
        # Also test finding available slots
        print("\n" + "=" * 80)
        print("Finding Available Slots Around August 10, 2026 at 10 AM")
        print("=" * 80)
        
        slots = await ConsultationRepo.find_nearest_available_slots(
            session=db,
            requested_date=aug_10,
            requested_time=start_time,
            duration_minutes=30,
            timezone_str=timezone,
            num_slots=5,
            search_days=7,
        )
        
        print(f"\nFound {len(slots)} available slots:")
        for i, slot in enumerate(slots, 1):
            print(f"  {i}. {slot['date']} at {slot['start_time']} - {slot['end_time']} ({slot['timezone']})")
    
    print("\n" + "=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
