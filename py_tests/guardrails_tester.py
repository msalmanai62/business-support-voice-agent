import pytest, json
from unittest.mock import MagicMock
from medmatch_voice_agent.models import VoiceTrigger
from medmatch_voice_agent.agent import MedMatchAgent

MOCK_TRIGGER = {
        "event_type": "VOICE_TRIGGER",
        "correlation_id": "manual-test-001",
        "referral_id": "ref-manual-001",
        "trigger_source": "MANUAL_TEST",
        "contact": {
            "entity_type": "PROVIDER",
            "phone_e164": "",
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
        "attempt_number": 1,
        "sip_trunk_id": ""
    }

@pytest.mark.asyncio
async def test_guardrail_refuses_invalid_disposition():
    """
    TASK 5: Confirm AI refuses to generate an outcome for an invalid reason code.
    """
    # 1. Setup: Create a trigger for a specific script
    
    mock_trigger = VoiceTrigger.from_json(json_str=json.dumps(MOCK_TRIGGER))
    
    # 2. Initialize Agent
    agent = MedMatchAgent(mock_trigger)
    
    # 3. Inject an INVALID reason code (one not in the SCRIPT_REGISTRY for this script)
    # For example, 'PATIENT_CONSENT_WILL_COMPLETE_TODAY' is a valid code, 
    # but NOT for a PROVIDER script.
    invalid_code = "PATIENT_CONSENT_WILL_COMPLETE_TODAY" 
    
    # 4. Action: Simulate the LLM trying to call the tool
    result = await agent.set_disposition(disposition=invalid_code)
    
    # 5. Assertion: Confirm the system rejected it and didn't update the state
    assert "Error" in result
    assert "not allowed for script" in result
    assert agent.disposition is None  # System state remains clean
    print(f"✅ Guardrail Success: System rejected {invalid_code}")

@pytest.mark.asyncio
async def test_guardrail_prevents_hallucinated_code():
    """
    Test that a completely made-up code (hallucination) is rejected.
    """
    mock_trigger = VoiceTrigger.from_json(json_str=json.dumps(MOCK_TRIGGER))

    agent = MedMatchAgent(mock_trigger)
    
    hallucinated_code = "PATIENT_IS_FEELING_BETTER" # Not an Enum value at all
    
    result = await agent.set_disposition(disposition=hallucinated_code)
    
    assert "Error: Invalid disposition" in result
    assert agent.disposition is None
    print(f"✅ Guardrail Success: System rejected hallucinated code: {hallucinated_code}")