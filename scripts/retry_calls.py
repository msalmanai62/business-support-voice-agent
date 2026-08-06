#!/usr/bin/env python3
"""
Call Retry Script
Checks for failed calls that should be retried and initiates them
"""

import asyncio
import logging
import os
import sys
from datetime import datetime, timezone, timedelta

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice_agent.db_operations import VoiceAgentDB
from voice_agent.models import CallStatus, Disposition, CallDirection
from voice_agent.utils.call_policy import should_retry_call, should_make_call
from voice_agent.utils.redis_client import check_kill_switch
from scripts.outbound_call import initiate_outbound_call

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def find_calls_to_retry(hours_lookback: int = 48) -> list:
    """
    Find calls that should be retried based on their disposition
    
    Args:
        hours_lookback: How many hours back to look for retry-eligible calls
        
    Returns:
        List of call sessions to retry
    """
    with VoiceAgentDB() as db:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_lookback)
        
        # Query recent calls that might be eligible for retry
        # This is a simplified query - in production, you might want more sophisticated logic
        calls = db.session.query(db.session.query().select_from(db.session.query().column('call_sessions').c).filter(
            db.session.query().column('created_at') >= cutoff,
            db.session.query().column('direction') == CallDirection.OUTBOUND.value,
            db.session.query().column('status').in_([CallStatus.FAILED, CallStatus.NO_ANSWER])
        ).all())
        
        return calls if calls else []


def should_retry_session(session) -> tuple:
    """
    Check if a specific session should be retried
    
    Returns:
        (should_retry: bool, reason: str)
    """
    # Check if already at max attempts
    if session.attempt_number >= session.max_attempts:
        return False, "Max attempts reached"
    
    # Check timebox
    timebox_end = session.first_attempt_at + timedelta(hours=session.timebox_hours)
    if datetime.now(timezone.utc) > timebox_end:
        return False, "Timebox expired"
    
    # Check retry interval
    time_since_last = datetime.now(timezone.utc) - session.last_attempt_at
    retry_interval = timedelta(minutes=session.retry_interval_minutes)
    
    if time_since_last < retry_interval:
        minutes_remaining = int((retry_interval - time_since_last).total_seconds() / 60)
        return False, f"Retry interval not met ({minutes_remaining} min remaining)"
    
    return True, "Retry eligible"


def process_retry(session) -> dict:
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
    
    logger.info(f"Retrying call {session.voice_trigger_id} (attempt {session.attempt_number + 1}/{session.max_attempts})")
    
    # Initiate new call with incremented attempt number
    # Note: This creates a new voice_trigger_id, but references the original
    result = initiate_outbound_call(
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
        with VoiceAgentDB() as db:
            # Update original session
            session.attempt_number += 1
            session.last_attempt_at = datetime.now(timezone.utc)
            session.status = CallStatus.INITIATED
            
            # Log retry
            db.log_audit_event(
                event_type="CALL_RETRY_INITIATED",
                voice_trigger_id=session.voice_trigger_id,
                details={
                    "new_voice_trigger_id": result["voice_trigger_id"],
                    "attempt_number": session.attempt_number,
                    "room_name": result.get("room_name")
                }
            )
            
            db.session.commit()
    
    return result


def run_retry_cycle(max_retries: int = 10) -> dict:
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
    eligible_calls = find_calls_to_retry()
    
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
        result = process_retry(session)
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
                run_retry_cycle(max_retries=args.max)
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
        result = run_retry_cycle(max_retries=args.max)
        print(f"Retry cycle complete: {result}")

    return 0


if __name__ == "__main__":
    sys.exit(main())