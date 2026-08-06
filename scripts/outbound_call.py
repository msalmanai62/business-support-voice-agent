#!/usr/bin/env python3
"""
Outbound Call Script
Initiates outbound calls directly without SQS/Lambda
"""


import asyncio
import json, random, string
import logging
import os
import sys
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any

import pytz
from dotenv import load_dotenv

from voice_agent.models import (
    VoiceTrigger, ContactInfo,
    CallDirection, CallStatus
)
from voice_agent.db_operations import CallSessionRepo, DNCRepo, AuditLogRepo
from voice_agent.database import get_async_db_session
from voice_agent.redis_client import check_kill_switch

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

load_dotenv(override=True)

# LiveKit configuration
LIVEKIT_URL = os.environ.get("LIVEKIT_URL", "")
LIVEKIT_API_KEY = os.environ.get("LIVEKIT_API_KEY", "")
LIVEKIT_API_SECRET = os.environ.get("LIVEKIT_API_SECRET", "")
SIP_TRUNK_ID = os.environ.get("OUTBOUND_TRUNK_ID", "")


def generate_room_name() -> str:
    """Generate unique room name for the call"""
    random_suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=10))
    return f"voice-call-{random_suffix}"


def create_voice_trigger(
    phone_number: str,
    contact_name: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
    call_window_start: Optional[str] = None,
    call_window_end: Optional[str] = None,
    timezone: str = "America/New_York",
    sip_trunk_id: Optional[str] = None
) -> VoiceTrigger:
    """Create a voice trigger for outbound call"""

    trigger = VoiceTrigger(
        contact=ContactInfo(
            phone_e164=phone_number,
            name=contact_name,
            call_window_start=call_window_start,
            call_window_end=call_window_end,
            timezone=timezone
        ),
        sip_trunk_id=sip_trunk_id or SIP_TRUNK_ID,
        context=context or {
            "org_name": os.environ.get("ORG_NAME", "Business Support"),
            "callback_number": os.environ.get("CALLBACK_NUMBER", ""),
            "triggered_by": "manual_script"
        }
    )

    return trigger


async def dispatch_agent_job(trigger: VoiceTrigger, room_name: str) -> Optional[str]:
    """
    Dispatch agent job to LiveKit
    Returns job ID if successful
    """
    from livekit import api
    
    try:
        lk_api = api.LiveKitAPI(
            url=LIVEKIT_URL,
            api_key=LIVEKIT_API_KEY,
            api_secret=LIVEKIT_API_SECRET
        )
        
        dispatch_request = api.CreateAgentDispatchRequest(
            agent_name="business-support-agent",
            room=room_name,
            metadata=trigger.model_dump_json()
        )
        
        response = await lk_api.agent_dispatch.create_dispatch(dispatch_request)
        
        logger.info(f"Agent dispatched successfully, job_id: {response.id}")
        
        await lk_api.aclose()
        return response.id
        
    except Exception as e:
        logger.error(f"Failed to dispatch agent: {e}")
        return None


async def initiate_outbound_call_async(
    phone_number: str,
    contact_name: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
    call_window_start: Optional[str] = None,
    call_window_end: Optional[str] = None,
    timezone: str = "America/New_York",
    skip_validation: bool = False
) -> Dict[str, Any]:
    """
    Initiate an outbound call
    
    Args:
        phone_number: Phone number in E.164 format (e.g., +15551234567)
        contact_name: Optional contact name
        context: Optional context dict with org_name, callback_number, etc.
        call_window_start: Start of call window (HH:MM)
        call_window_end: End of call window (HH:MM)
        timezone: Timezone for call window
        skip_validation: Skip policy validation (use with caution)
        
    Returns:
        Dict with call initiation result
    """
    
    # Check kill switch
    if check_kill_switch():
        logger.warning("Kill switch is ON - call blocked")
        return {
            "success": False,
            "error": "Agent is disabled via kill switch",
            "voice_trigger_id": None
        }
    
    # Check DNC list
    async with get_async_db_session() as db:
        is_on_dnc = await DNCRepo.is_phone_on_dnc_list(db, phone_number)
        if is_on_dnc:
            logger.warning(f"Phone {phone_number} is on DNC list - call blocked")
            return {
                "success": False,
                "error": "Phone number is on Do Not Call list",
                "voice_trigger_id": None
            }
    
    # Create voice trigger
    trigger = create_voice_trigger(
        phone_number=phone_number,
        contact_name=contact_name,
        context=context,
        call_window_start=call_window_start,
        call_window_end=call_window_end,
        timezone=timezone
    )
    
    # Validate call window (unless skipped)
    if not skip_validation and (call_window_start and call_window_end):
        window_validation = validate_call_window(
            call_window_start, call_window_end, timezone
        )
        if not window_validation['allowed']:
            logger.info(f"Outside call window: {window_validation['reason']}")
            
            # Create postponed session
            async with get_async_db_session() as db:
                session = await CallSessionRepo.create_call_session(
                    session=db,
                    voice_trigger_id=trigger.voice_trigger_id,
                    direction=CallDirection.OUTBOUND,
                    phone_e164=phone_number,
                    contact_name=contact_name,
                    sip_trunk_id=trigger.sip_trunk_id,
                    call_window_start=call_window_start,
                    call_window_end=call_window_end,
                    timezone_str=timezone,
                    context=context
                )
                await CallSessionRepo.update_call_status(
                    session=db,
                    voice_trigger_id=trigger.voice_trigger_id,
                    status=CallStatus.POSTPONED,
                    notes=f"Outside call window: {window_validation['reason']}"
                )
            
            return {
                "success": False,
                "error": f"Outside call window: {window_validation['reason']}",
                "voice_trigger_id": trigger.voice_trigger_id,
                "status": "postponed"
            }
    
    # Create call session
    room_name = generate_room_name()
    try:
        async with get_async_db_session() as db:
            session = await CallSessionRepo.create_call_session(
                session=db,
                voice_trigger_id=trigger.voice_trigger_id,
                direction=CallDirection.OUTBOUND,
                phone_e164=phone_number,
                contact_name=contact_name,
                sip_trunk_id=trigger.sip_trunk_id,
                call_window_start=call_window_start,
                call_window_end=call_window_end,
                timezone_str=timezone,
                context=context,
                room_name=room_name
            )

            await AuditLogRepo.log_audit_event(
                session=db,
                event_type="CALL_INITIATED",
                voice_trigger_id=trigger.voice_trigger_id,
                details={
                    "phone_e164": phone_number,
                    "sip_trunk_id": trigger.sip_trunk_id,
                    "triggered_by": "outbound_script"
                }
            )
    except Exception as e:
        logger.error(f"Failed to create call session: {e}")
        return {
            "success": False,
            "error": f"Database error: {str(e)}",
            "voice_trigger_id": trigger.voice_trigger_id
        }

    # Dispatch agent job
    try:
        job_id = await dispatch_agent_job(trigger, room_name)
        
        if job_id:
            logger.info(f"Call initiated successfully: {trigger.voice_trigger_id}")
            
            async with get_async_db_session() as db:
                await CallSessionRepo.update_call_status(
                    session=db,
                    voice_trigger_id=trigger.voice_trigger_id,
                    status=CallStatus.INITIATED,
                    notes=f"Job ID: {job_id}, Room: {room_name}"
                )
            
            return {
                "success": True,
                "voice_trigger_id": trigger.voice_trigger_id,
                "job_id": job_id,
                "room_name": room_name,
                "status": "initiated"
            }
        else:
            logger.error("Failed to dispatch agent job")
            
            async with get_async_db_session() as db:
                await CallSessionRepo.update_call_status(
                    session=db,
                    voice_trigger_id=trigger.voice_trigger_id,
                    status=CallStatus.FAILED,
                    notes="Failed to dispatch agent job"
                )
            
            return {
                "success": False,
                "status": "failed",
                "error": "Failed to dispatch agent job",
                "voice_trigger_id": trigger.voice_trigger_id
            }
            
    except Exception as e:
        logger.error(f"Error dispatching call: {e}")
        
        async with get_async_db_session() as db:
            await CallSessionRepo.update_call_status(
                session=db,
                voice_trigger_id=trigger.voice_trigger_id,
                status=CallStatus.FAILED,
                notes=f"Dispatch error: {str(e)}"
            )
        
        return {
            "success": False,
            "status": "error",
            "error": str(e),
            "voice_trigger_id": trigger.voice_trigger_id
        }


def initiate_outbound_call(*args, **kwargs):
    """Synchronous wrapper for CLI and non-async contexts"""
    try:
        # Try to get running loop - if we're in async context, this will fail
        loop = asyncio.get_running_loop()
        # We're in async context but called synchronously - raise error
        raise RuntimeError("Use initiate_outbound_call_async() in async contexts")
    except RuntimeError:
        # No running loop - safe to use asyncio.run()
        return asyncio.run(initiate_outbound_call_async(*args, **kwargs))


def main():
    """CLI entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Initiate outbound voice call")
    parser.add_argument("phone", help="Phone number in E.164 format (e.g., +15551234567)")
    parser.add_argument("--name", help="Contact name")
    parser.add_argument("--org", help="Organization name")
    parser.add_argument("--callback", help="Callback number")
    parser.add_argument("--window-start", help="Call window start (HH:MM)")
    parser.add_argument("--window-end", help="Call window end (HH:MM)")
    parser.add_argument("--timezone", default="America/New_York", help="Timezone (default: America/New_York)")
    parser.add_argument("--skip-validation", action="store_true", help="Skip policy validation")
    
    args = parser.parse_args()
    
    # Build context
    context = {}
    if args.org:
        context["org_name"] = args.org
    if args.callback:
        context["callback_number"] = args.callback
    
    # Make call
    result = initiate_outbound_call(
        phone_number=args.phone,
        contact_name=args.name,
        context=context if context else None,
        call_window_start=args.window_start,
        call_window_end=args.window_end,
        timezone=args.timezone,
        skip_validation=args.skip_validation
    )
    
    # Print result
    print(json.dumps(result, indent=2, default=str))
    
    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
