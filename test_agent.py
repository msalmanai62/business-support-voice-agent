#!/usr/bin/env python3
"""Manual testing script for MedMatch Voice Agent"""

import json
import asyncio
import os
import datetime
from livekit import api

# Load environment
from dotenv import load_dotenv
load_dotenv('.env', override=True)

async def test_agent_dispatch():
    """Test agent dispatch with manual trigger"""
    
    # Create LiveKit API client
    lk_api = api.LiveKitAPI(
        url=os.environ["LIVEKIT_URL"],
        api_key=os.environ["LIVEKIT_API_KEY"],
        api_secret=os.environ["LIVEKIT_API_SECRET"]
    )
    
    # Test voice trigger
    voice_trigger = {
        "event_type": "VOICE_TRIGGER",
        "correlation_id": "manual-test-001",
        "referral_id": "ref-manual-001",
        "trigger_source": "MANUAL_TEST",
        "contact": {
            "entity_type": "PROVIDER",
            "phone_e164": "+923440049863",
            "call_window": "09:00-17:00",
            "timezone": "America/New_York"
        },
        "script_id": "PROVIDER_RECEIPT_CONFIRMATION_V1",
        "context": {
            "org_name": "MedMatch",
            "callback_number": "+923207822110",
            "secure_link_sent_channel": "fax",
            "office_role": "referral coordinator"
        },
        "policy": {
            "max_attempts": 3,
            "retry_interval_minutes": 60,
            "timebox_hours": 48
        },
        "attempt_number": 1,
        "sip_trunk_id": os.environ.get("OUTBOUND_TRUNK_ID")
    }
    
    # Create room name
    room_name = f"test-call-{datetime.datetime.now().isoformat()}"
    
    try:
        # Dispatch agent
        dispatch_request = api.CreateAgentDispatchRequest(
            agent_name="medmatch-voice-agent2",
            room=room_name,
            metadata=json.dumps(voice_trigger)
        )
        
        response = await lk_api.agent_dispatch.create_dispatch(dispatch_request)
        
        print(f"✅ Agent dispatched successfully!")
        print(f"Job ID: {response}")
        print(f"Room: {room_name}")
        print(f"Connect to room to test: https://agents-playground.livekit.io/?tab=connect&url={os.environ['LIVEKIT_URL']}&token=...")
        
        return response
        
    except Exception as e:
        print(f"❌ Failed to dispatch agent: {e}")
        raise

if __name__ == "__main__":
    asyncio.run(test_agent_dispatch())