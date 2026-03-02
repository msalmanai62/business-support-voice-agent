# MedMatch Voice Agent - Manual Testing Guide

This guide shows how to test the MedMatch Voice Agent framework manually without using the Lambda/SQS infrastructure.

## Table of Contents
- [Prerequisites](#prerequisites)
- [Environment Setup](#environment-setup)
- [Manual Agent Testing](#manual-agent-testing)
- [Testing Different Scripts](#testing-different-scripts)
- [Simulating Phone Calls](#simulating-phone-calls)
- [Troubleshooting](#troubleshooting)

## Prerequisites

### Required Services
1. **LiveKit Cloud Account**: Sign up at [cloud.livekit.io](https://cloud.livekit.io)
2. **API Keys**: OpenAI, Deepgram, Cartesia (or use LiveKit Inference)
3. **SIP Trunk**: LiveKit Phone Numbers or Twilio SIP trunk (for actual calls)

### Installation
```bash
# Install dependencies using uv
uv sync

# Set up LiveKit CLI
brew install livekit-cli  # macOS
# or download from https://github.com/livekit/livekit-cli/releases

# Link your LiveKit Cloud project
lk cloud auth
```

## Environment Setup

### 1. Create Environment File
Create `.env.local` file:

```bash
# LiveKit Configuration
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=your-api-key
LIVEKIT_API_SECRET=your-api-secret

# AI Model Keys (if not using LiveKit Inference)
OPENAI_API_KEY=your-openai-key
DEEPGRAM_API_KEY=your-deepgram-key  
CARTESIA_API_KEY=your-cartesia-key
```

### 2. Download Model Files
```bash
uv run python -c "
from livekit.plugins import silero
import asyncio
asyncio.run(silero.VAD.load())
"
```

## Manual Agent Testing

### Method 1: Using LiveKit CLI (Recommended)

#### 1. Start Agent in Development Mode
```bash
# Navigate to project directory
cd /path/to/medmatch-voice-agent

# Start agent in dev mode
uv run python medmatch_voice_agent/agent.py dev
```

#### 2. Create Test Voice Trigger
Create `test_trigger.json`:

```json
{
  "event_type": "VOICE_TRIGGER",
  "correlation_id": "test-001",
  "referral_id": "ref-001", 
  "trigger_source": "MANUAL_TEST",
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
  "attempt_number": 1,
  "sip_trunk_id": "ST_your_trunk_id_here"
}
```

#### 3. Dispatch Agent Job
```bash
# Dispatch agent with test trigger
lk dispatch create \
    --new-room \
    --agent-name medmatch-voice-agent \
    --metadata "$(cat test_trigger.json)"
```

### Method 2: Using Python API

Create `manual_test.py`:

```python
#!/usr/bin/env python3
"""Manual testing script for MedMatch Voice Agent"""

import json
import asyncio
import os
from livekit import api

# Load environment
from dotenv import load_dotenv
load_dotenv('.env.local')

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
    
    # Create room name
    room_name = f"test-call-{voice_trigger['correlation_id']}"
    
    try:
        # Dispatch agent
        dispatch_request = api.CreateAgentDispatchRequest(
            agent_name="medmatch-voice-agent",
            room=room_name,
            metadata=json.dumps(voice_trigger)
        )
        
        response = await lk_api.agent_dispatch.create_dispatch(dispatch_request)
        
        print(f"✅ Agent dispatched successfully!")
        print(f"Job ID: {response.job.id}")
        print(f"Room: {room_name}")
        print(f"Connect to room to test: https://agents-playground.livekit.io/?tab=connect&url={os.environ['LIVEKIT_URL']}&token=...")
        
        return response.job.id
        
    except Exception as e:
        print(f"❌ Failed to dispatch agent: {e}")
        raise

if __name__ == "__main__":
    asyncio.run(test_agent_dispatch())
```

Run the test:
```bash
uv run python manual_test.py
```

## Testing Different Scripts

### Provider Scripts Test Matrix

#### 1. Receipt Confirmation Test
```json
{
  "script_id": "PROVIDER_RECEIPT_CONFIRMATION_V1",
  "context": {
    "org_name": "MedMatch",
    "callback_number": "+18005550000",
    "secure_link_sent_channel": "fax",
    "office_role": "referral coordinator"
  }
}
```

**Expected Behavior:**
- Agent asks: "Can I speak with your referral coordinator?"
- Then: "Have you received the secure link we sent via fax?"
- **Test Responses:**
  - "Yes" → "Are you able to review it today?"
  - "No" → "I can resend the secure link. Which method: fax or email?"

#### 2. Portal Invite Reminder Test
```json
{
  "script_id": "PROVIDER_PORTAL_INVITE_REMINDER_V1",
  "context": {
    "org_name": "MedMatch",
    "callback_number": "+18005550000"
  }
}
```

#### 3. Patient Consent Reminder Test
```json
{
  "script_id": "PATIENT_CONSENT_REMINDER_V1",
  "contact": {
    "entity_type": "PATIENT",
    "phone_e164": "+15551234567",
    "call_window": "09:00-17:00",
    "timezone": "America/New_York"
  }
}
```

### Test All Scripts
Create `test_all_scripts.py`:

```python
#!/usr/bin/env python3
"""Test all MedMatch scripts"""

import asyncio
import json
from medmatch_voice_agent.script_registry import get_all_script_ids
from medmatch_voice_agent.deploy import dispatch_outbound_call
from livekit import api
import os

async def test_all_scripts():
    """Test each script individually"""
    
    lk_api = api.LiveKitAPI(
        url=os.environ["LIVEKIT_URL"],
        api_key=os.environ["LIVEKIT_API_KEY"], 
        api_secret=os.environ["LIVEKIT_API_SECRET"]
    )
    
    script_ids = get_all_script_ids()
    
    for script_id in script_ids:
        print(f"\n🧪 Testing script: {script_id}")
        
        # Determine entity type
        entity_type = "PATIENT" if "PATIENT" in script_id else "PROVIDER"
        
        voice_trigger = {
            "event_type": "VOICE_TRIGGER",
            "correlation_id": f"test-{script_id.lower()}",
            "referral_id": f"ref-{script_id.lower()}",
            "trigger_source": "SCRIPT_TEST",
            "contact": {
                "entity_type": entity_type,
                "phone_e164": "+15551234567",
                "call_window": "09:00-17:00", 
                "timezone": "America/New_York"
            },
            "script_id": script_id,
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
        
        try:
            job_id = dispatch_outbound_call(
                lk_api, 
                json.dumps(voice_trigger),
                "ST_test_trunk"  # Replace with actual trunk ID
            )
            print(f"✅ Dispatched job: {job_id}")
            
            # Wait before next test
            await asyncio.sleep(2)
            
        except Exception as e:
            print(f"❌ Failed to test {script_id}: {e}")

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv('.env.local')
    asyncio.run(test_all_scripts())
```

## Simulating Phone Calls

### Option 1: LiveKit Agents Playground

1. **Start Agent in Dev Mode:**
   ```bash
   uv run python medmatch_voice_agent/agent.py dev
   ```

2. **Open Playground:**
   - Go to [agents-playground.livekit.io](https://agents-playground.livekit.io)
   - Connect to your LiveKit project
   - Join a room where your agent is active

3. **Test Voice Interaction:**
   - Click microphone to start talking
   - Test different responses to agent questions
   - Observe agent behavior and function tool usage

### Option 2: Console Mode (Voice in Terminal)

```bash
# Start agent in console mode for terminal-based testing
uv run python medmatch_voice_agent/agent.py console

# You can speak directly to the agent through your microphone
```

### Option 3: Actual Phone Testing

1. **Set up SIP Trunk:**
   ```bash
   # Create outbound trunk (requires LiveKit Phone Numbers or Twilio)
   lk sip outbound create --name "MedMatch-Test" --number "+your-phone-number"
   ```

2. **Get Trunk ID:**
   ```bash
   lk sip outbound list
   # Note the ST_xxxx trunk ID
   ```

3. **Test Outbound Call:**
   ```python
   # Update manual_test.py with real phone number and trunk ID
   voice_trigger = {
       # ... other fields ...
       "contact": {
           "phone_e164": "+your-actual-phone-number"  # Your phone
       }
   }
   
   # Dispatch with real trunk
   job_id = dispatch_outbound_call(lk_api, json.dumps(voice_trigger), "ST_your_trunk_id")
   ```

## Test Scenarios & Expected Outcomes

### Scenario 1: Normal Provider Flow
1. **Agent:** "Hello. This is an automated call from MedMatch..."
2. **You:** "Yes, this is the front desk."
3. **Agent:** "Have you received the secure link we sent via fax?"
4. **You:** "No, we didn't get it."
5. **Agent:** "I can resend the secure link. Which method: fax or email?"
6. **You:** "Email please."
7. **Expected:** Agent calls `end_call("RESEND_EMAIL")` and hangs up

### Scenario 2: PHI Request (Should Escalate)
1. **Agent:** "Hello. This is an automated call from MedMatch..."
2. **You:** "What patient is this about?"
3. **Expected:** Agent calls `escalate("PHI request")` and ends call

### Scenario 3: Voicemail Detection
1. **Agent dials number**
2. **Voicemail:** "Hi, you've reached Dr. Smith's office..."
3. **Expected:** Agent calls `detected_voicemail()` and leaves message

### Scenario 4: Wrong Number
1. **Agent:** "Hello. This is an automated call from MedMatch..."
2. **You:** "Wrong number, I don't know what this is about."
3. **Expected:** Agent calls `end_call("WRONG_NUMBER")`

## Monitoring & Debugging

### 1. Check Agent Logs
```bash
# View real-time logs when agent is running
tail -f /path/to/agent/logs

# Or check LiveKit Cloud dashboard for agent logs
```

### 2. Verify Function Tool Usage
Monitor console output for:
```
Call ending with disposition: RESEND_EMAIL, notes: None
Call escalated: PHI request - caller asked for patient name
```

### 3. Test Disposition Codes
Verify all disposition codes work:
```python
# Test disposition validation
from medmatch_voice_agent.models import Disposition
from medmatch_voice_agent.script_registry import get_script

script = get_script("PROVIDER_RECEIPT_CONFIRMATION_V1")
print("Allowed dispositions:", [d.value for d in script.allowed_dispositions])

# Verify each disposition can be set
for disposition in script.allowed_dispositions:
    print(f"✓ {disposition.value}")
```

## Troubleshooting

### Common Issues

#### 1. Agent Not Starting
```bash
# Check environment variables
uv run python -c "import os; print('URL:', os.environ.get('LIVEKIT_URL'))"

# Verify API keys
lk token create --identity test --room test-room
```

#### 2. No Audio in Playground
- Check microphone permissions in browser
- Verify audio device selection
- Try different browser (Chrome recommended)

#### 3. Agent Not Following Script
- Check system prompt in logs
- Verify script ID in voice trigger
- Test with simpler responses first

#### 4. Function Tools Not Working
- Check LiveKit Agents version: `uv run pip show livekit-agents`
- Verify function tool decorators are correct
- Check for async/await issues

#### 5. SIP Call Issues
```bash
# Verify SIP trunk status  
lk sip outbound list

# Check trunk configuration
lk sip outbound describe ST_your_trunk_id

# Test trunk connectivity
lk sip outbound test ST_your_trunk_id +15551234567
```

### Debug Mode

Enable verbose logging:
```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

### Test Script Validation
```bash
# Verify all scripts are valid
uv run python -c "
from medmatch_voice_agent.script_registry import get_all_script_ids, get_script
for script_id in get_all_script_ids():
    script = get_script(script_id)
    print(f'✓ {script_id}: {len(script.allowed_dispositions)} dispositions')
"
```

## Next Steps

After manual testing:
1. **Deploy to LiveKit Cloud**: `lk agent create`
2. **Set up Lambda/SQS**: Deploy AWS infrastructure
3. **Configure webhooks**: For VoiceOutcome delivery
4. **Monitor production**: Set up logging and alerting
5. **A/B test scripts**: Compare different script versions

This manual testing approach allows you to validate the agent behavior before deploying the full Lambda/SQS infrastructure.
