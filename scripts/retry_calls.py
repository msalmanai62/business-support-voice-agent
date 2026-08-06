#!/usr/bin/env python3
"""
Call Retry Script
Checks for failed calls that should be retried and initiates them using async repository pattern
"""

import asyncio
import logging
import os
import sys
from datetime import datetime, timezone, timedelta

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from voice_agent.database import get_async_db_session
from voice_agent.db_operations import CallSessionRepo, AuditLogRepo
from voice_agent.models import CallStatus, CallDirection, CallSession
from voice_agent.utils.redis_client import check_kill_switch
from scripts.outbound_call import initiate_outbound_call_async

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


async def find_calls_to_retry(hours_lookback: int = 48) -> list:
    """
    Find calls that should be retried based on their disposition
    
    Args:
        hours_lookback: How many hours back to look for retry-eligible calls
        
    Returns:
        List of call sessions to retry
    """
    async with get_async_db_session() as db:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_lookback)
        
        stmt = select(CallSession).where(
            CallSession.created_at >= cutoff,
            CallSession.direction == CallDirection.OUTBOUND,
            CallSession.status.in_([CallStatus.FAILED, CallStatus.NO_ANSWER])
        )
        result = await db.execute(stmt)
        return result.scalars().all()


def should_retry_session(session) -> tuple:
    """
    Check if a specific session should be retried
    
    Returns:
        (should_retry: bool, reason: str)
    """
    # If attempt attributes do not exist, default them or skip safely
    attempt_number = getattr(session, 'attempt_number', 1)
    max_attempts = getattr(session, 'max_attempts', 3)
    
    if attempt_number >= max_attempts:
        return False, "Max attempts reached"
    
    first_attempt_at = getattr(session, 'first_attempt_at', session.created_at)
    timebox_hours = getattr(session, 'timebox_hours', 24)
    
    timebox_end = first_attempt_at + timedelta(hours=timebox_hours)
    if datetime.now(timezone.utc) > timebox_end:
        return False, "Timebox expired"
    
    last_attempt_at = getattr(session, 'last_attempt_at', session.created_at)
    retry_interval_minutes = getattr(session, 'retry_interval_minutes', 60)
    
    time_since_last = datetime.now(timezone.utc) - last_attempt_at
    retry_interval = timedelta(minutes=retry_interval_minutes)
    
    if time_since_last < retry_interval:
        minutes_remaining = int((retry_interval - time_since_last).total_seconds() / 60)
        return False, f"Retry interval not met ({minutes_remaining} min remaining)"
    
    return True, "Retry eligible"


async def process_retry(session) -> dict:
    """
    Process a single retry
    
    Returns:
        Dict with retry result
    """
    should_retry, reason = should_retry_session(session)
    
    if not should_retry:
        logger.info(f"Skipping retry for {session.voice_trigger_id}: {reason}")
        return {
            "success": False,
            "voice_trigger_id": session.voice_trigger_id,
            "reason": reason
        }
    
    # Build context from existing session
    context = session.context or {}
    attempt_number = getattr(session, 'attempt_number', 1)
    max_attempts = getattr(session, 'max_attempts', 3)
    
    logger.info(f"Retrying call {session.voice_trigger_id} (attempt {attempt_number + 1}/{max_attempts})")
    
    # Initiate new call with incremented attempt number
    result = await initiate_outbound_call_async(
        phone_number=session.phone_e164,
        contact_name=session.contact_name,
        context=context,
        call_window_start=session.call_window_start,
        call_window_end=session.call_window_end,
        timezone=session.timezone,
        skip_validation=False  # Respect call windows
    )
    
    # If successful, update original session
    if result["success"]:
        async with get_async_db_session() as db:
            stmt = select(CallSession).where(CallSession.id == session.id)
            res = await db.execute(stmt)
            db_session = res.scalar_one_or_none()
            
            if db_session:
                if hasattr(db_session, 'attempt_number'):
                    db_session.attempt_number += 1
                db_session.last_attempt_at = datetime.now(timezone.utc)
                db_session.status = CallStatus.INITIATED
                
                # Log retry
                await AuditLogRepo.log_audit_event(
                    session=db,
                    event_type="CALL_RETRY_INITIATED",
                    voice_trigger_id=db_session.voice_trigger_id,
                    details={
                        "new_voice_trigger_id": result["voice_trigger_id"],
                        "attempt_number": getattr(db_session, 'attempt_number', 1),
                        "room_name": result.get("room_name")
                    }
                )
                await db.commit()
    
    return result


async def run_retry_cycle(max_retries: int = 10) -> dict:
    """
    Run a single retry cycle
    
    Args:
        max_retries: Maximum number of retries to process in this cycle
        
    Returns:
        Summary dict
    """
    # Check kill switch
    if check_kill_switch():
        logger.warning("Kill switch is ON - retry cycle aborted")
        return {
            "processed": 0,
            "successful": 0,
            "failed": 0,
            "reason": "kill_switch_enabled"
        }
    
    # Find eligible calls
    eligible_calls = await find_calls_to_retry()
    
    if not eligible_calls:
        logger.info("No calls eligible for retry")
        return {
            "processed": 0,
            "successful": 0,
            "failed": 0,
            "reason": "no_eligible_calls"
        }
    
    logger.info(f"Found {len(eligible_calls)} potentially eligible calls for retry")
    
    processed = 0
    successful = 0
    failed = 0
    
    for session in eligible_calls[:max_retries]:
        result = await process_retry(session)
        processed += 1
        
        if result["success"]:
            successful += 1
        else:
            failed += 1
    
    summary = {
        "processed": processed,
        "successful": successful,
        "failed": failed,
        "reason": "completed"
    }
    
    logger.info(f"Retry cycle complete: {summary}")
    return summary


def main():
    """CLI entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Process call retries")
    parser.add_argument("--max", type=int, default=10, help="Max retries to process (default: 10)")
    parser.add_argument("--loop", action="store_true", help="Run in continuous loop mode")
    parser.add_argument("--interval", type=int, default=300, help="Loop interval in seconds (default: 300)")
    
    args = parser.parse_args()
    
    if args.loop:
        logger.info(f"Starting retry loop (interval: {args.interval}s)")
        while True:
            try:
                asyncio.run(run_retry_cycle(max_retries=args.max))
                logger.info(f"Sleeping for {args.interval}s...")
                import time
                time.sleep(args.interval)
            except KeyboardInterrupt:
                logger.info("Retry loop stopped")
                break
            except Exception as e:
                logger.error(f"Error in retry loop: {e}")
                import time
                time.sleep(60)  # Sleep and retry on error
    else:
        result = asyncio.run(run_retry_cycle(max_retries=args.max))
        print(f"Retry cycle complete: {result}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
