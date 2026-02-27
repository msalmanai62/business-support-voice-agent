"""
Deployment script for MedMatch Voice Agent
Handles agent dispatch and SIP trunk configuration
"""

import json
import os
from typing import Optional
from livekit import api

def create_dispatch_rule(
    lk_api: api.LiveKitAPI, 
    agent_name: str = "medmatch-voice-agent",
    sip_trunk_id: Optional[str] = None
) -> str:
    """
    Create dispatch rule for inbound calls to route to MedMatch agent
    """
    dispatch_rule = {
        "dispatch_rule": {
            "rule": {
                "dispatchRuleIndividual": {
                    "roomPrefix": "medmatch-call-"
                }
            },
            "roomConfig": {
                "agents": [{
                    "agentName": agent_name
                }]
            }
        }
    }
    
    if sip_trunk_id:
        dispatch_rule["dispatch_rule"]["roomConfig"]["metadata"] = {
            "sip_trunk_id": sip_trunk_id
        }
    
    print(f"Dispatch rule created for agent: {agent_name}")
    print(json.dumps(dispatch_rule, indent=2))
    return json.dumps(dispatch_rule)


def dispatch_outbound_call(
    lk_api: api.LiveKitAPI,
    voice_trigger_json: str,
    sip_trunk_id: str,
    agent_name: str = "medmatch-voice-agent"
) -> str:
    """
    Dispatch an outbound call job
    """
    import random
    import string
    
    # Generate unique room name
    room_suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=10))
    room_name = f"medmatch-call-{room_suffix}"
    
    # Create the dispatch request
    dispatch_request = api.CreateAgentDispatchRequest(
        agent_name=agent_name,
        room=room_name,
        metadata=voice_trigger_json
    )
    
    # Add SIP trunk to room metadata
    room_metadata = {"sip_trunk_id": sip_trunk_id}
    
    try:
        # Dispatch the agent
        response = lk_api.agent_dispatch.create_dispatch(dispatch_request)
        print(f"Agent dispatched successfully:")
        print(f"  Job ID: {response.job.id}")
        print(f"  Room: {room_name}")
        return response.job.id
    except Exception as e:
        print(f"Failed to dispatch agent: {e}")
        raise


if __name__ == "__main__":
    # Example usage
    LIVEKIT_URL = os.environ.get('LIVEKIT_URL', '')
    LIVEKIT_API_KEY = os.environ.get('LIVEKIT_API_KEY', '')
    LIVEKIT_API_SECRET = os.environ.get('LIVEKIT_API_SECRET', '')
    
    if not all([LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET]):
        print("Please set LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET environment variables")
        exit(1)
    
    lk_api = api.LiveKitAPI(
        url=LIVEKIT_URL,
        api_key=LIVEKIT_API_KEY,
        api_secret=LIVEKIT_API_SECRET
    )
    
    # Example: Create dispatch rule
    dispatch_rule_json = create_dispatch_rule(lk_api)
    print("\nSave this dispatch rule to a file and use with:")
    print("lk sip dispatch create dispatch-rule.json")
    
    # Example voice trigger for testing
    test_trigger = {
        "event_type": "VOICE_TRIGGER",
        "correlation_id": "test-001",
        "referral_id": "ref-001", 
        "trigger_source": "SLA_AT_RISK",
        "contact": {
            "entity_type": "PROVIDER",
            "phone_e164": "+15551234567",
            "call_window": "09:00-17:00",
            "timezone": "America/New_York"
        },
        "script_id": "PROVIDER_RECEIPT_CONFIRMATION_V1",
        "context": {
            "org_name": "MedMatch",
            "callback_number": "+18005550000",
            "secure_link_sent_channel": "fax",
            "office_role": "referral coordinator"
        },
        "policy": {
            "max_attempts": 3,
            "retry_interval_minutes": 60,
            "timebox_hours": 48
        },
        "attempt_number": 1
    }
    
    print("\nExample test dispatch (update SIP_TRUNK_ID):")
    print("SIP_TRUNK_ID = 'ST_your_trunk_id_here'")
    # print(dispatch_outbound_call(lk_api, json.dumps(test_trigger), SIP_TRUNK_ID))
