# MedMatch Voice Agent Framework

A complete AI voice agent system for handling outbound medical calls using LiveKit Agents, designed for healthcare referral management with strict PHI compliance.

## Architecture

The system follows the architecture specified in the MedMatch Voice Agent - Architecture & Engineering Plan:

- **AWS Lambda**: Consumes SQS messages, validates triggers, dispatches agent jobs
- **LiveKit Agents**: Handles live voice conversations using Deepgram STT → OpenAI GPT-4o-mini → Cartesia TTS
- **SIP/Telephony**: LiveKit Phone Numbers or Twilio SIP trunk integration
- **PHI Safety**: Built-in safeguards and compliance measures

## Key Components

### 1. Core Agent Framework (`medmatch_voice_agent/agent.py`)
- **MedMatchAgent**: Main agent class handling voice conversations
- **Function Tools**: `end_call()`, `escalate()`, `resend_link()`, `detected_voicemail()`
- **Script Execution**: Follows approved medical scripts exactly
- **PHI Protection**: Never shares or requests patient information

### 2. Script Registry (`medmatch_voice_agent/script_registry.py`)
Complete library of approved scripts including:
- **Provider Scripts**:
  - `PROVIDER_RECEIPT_CONFIRMATION_V1`: Confirm referral receipt
  - `PROVIDER_PORTAL_INVITE_REMINDER_V1`: Portal activation reminders
  - `PROVIDER_FAX_REQUEST_FOLLOWUP_V1`: Fax delivery confirmation
  - `PROVIDER_ENTITLEMENT_ACTIVATION_V1`: Account activation support
  - `PROVIDER_WORKBOARD_OUTREACH_NONPHI_V1`: Non-PHI referral outreach

- **Patient Scripts**:
  - `PATIENT_CONSENT_REMINDER_V1`: Consent completion reminders
  - `PATIENT_DOCUMENT_UPLOAD_REMINDER_V1`: Document upload prompts
  - `PATIENT_TASK_ACKNOWLEDGEMENT_V1`: Task acknowledgement
  - `PATIENT_SCHEDULING_NUDGE_V1`: Scheduling completion nudges

### 3. Data Models (`medmatch_voice_agent/models.py`)
- **VoiceTrigger**: Input event structure from Mladen's system
- **VoiceOutcome**: Output event structure with disposition codes
- **ScriptDefinition**: Template-based script configuration
- **Disposition**: Comprehensive disposition code enumeration

### 4. Lambda Handler (`medmatch_voice_agent/lambda_handler.py`)
- **SQS Processing**: Consumes voice trigger events
- **Kill Switch**: SSM Parameter Store integration (`/medmatch/voice-agent/enabled`)
- **Validation**: Call window, policy, DNC list checks
- **Agent Dispatch**: Creates LiveKit rooms and dispatches agents

### 5. Deployment Tools (`medmatch_voice_agent/deploy.py`)
- **Dispatch Rules**: Automated inbound call routing
- **Outbound Calls**: Agent job dispatch utilities
- **Testing**: Sample voice trigger creation

## Technology Stack

| Component | Technology |
|-----------|------------|
| Voice AI Framework | LiveKit Agents (Python) |
| Speech-to-Text | Deepgram Nova-2 |
| LLM | OpenAI GPT-4o-mini |
| Text-to-Speech | Cartesia Sonic |
| Telephony | LiveKit Phone Numbers |
| Agent Hosting | LiveKit Cloud |
| Orchestration | AWS Lambda |
| Queue | AWS SQS |
| Database | AWS DynamoDB |
| Secrets | AWS Secrets Manager |
| Configuration | AWS SSM Parameter Store |

## PHI Safety & Compliance

### Global Safety Rules
- **Never** state patient name, DOB, diagnosis, or treatment details
- **Never** ask for PHI or identifiers  
- Always redirect PHI requests to secure links
- Immediate escalation for clinical discussions
- Automatic call termination after disposition

### Security Features
- SHA-256 transcript hashing (no raw transcripts stored)
- Recording disabled by default
- Secrets management via AWS Secrets Manager
- Audit trail for all interactions
- Fail-closed script registry

## Installation

> **Note**: This project now uses [uv](https://docs.astral.sh/uv/) for fast, reliable Python package management with Python 3.11.

### Prerequisites

1. **Install uv** (if not already installed):
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   source ~/.local/bin/env  # Add uv to PATH
   ```

### Setup

1. **Install Dependencies**:
   ```bash
   # uv automatically creates a virtual environment and installs all dependencies
   uv sync
   ```
   This will:
   - Create a `.venv` virtual environment with Python 3.11
   - Install all dependencies from `pyproject.toml`
   - Generate/update `uv.lock` for reproducible builds

2. **Activate Virtual Environment** (if needed):
   ```bash
   source .venv/bin/activate
   # Or use: uv run <command> to run commands in the environment
   ```

3. **Set Environment Variables**:
   ```bash
   export LIVEKIT_URL="wss://your-livekit-cloud.livekit.cloud"
   export LIVEKIT_API_KEY="your-api-key"
   export LIVEKIT_API_SECRET="your-api-secret"
   export OPENAI_API_KEY="your-openai-key"
   export DEEPGRAM_API_KEY="your-deepgram-key"
   export CARTESIA_API_KEY="your-cartesia-key"
   ```

4. **Deploy Agent**:
   ```bash
   # Deploy to LiveKit Cloud
   uv run lk agent deploy medmatch_voice_agent/agent.py
   ```

5. **Configure SIP Trunk**:
   ```bash
   # Create outbound trunk (example with LiveKit Phone Numbers)
   uv run lk sip outbound create --name "MedMatch-Outbound" --number "+18005550000"
   
   # Create dispatch rule
   uv run python medmatch_voice_agent/deploy.py
   ```

### Development Commands

```bash
# Add a new dependency
uv add package-name

# Run commands in the virtual environment
uv run python script.py
uv run pytest

# Update all dependencies
uv sync --upgrade
```

## Usage

### Outbound Calls via Lambda

Deploy the Lambda handler and trigger with SQS messages:

```json
{
  "event_type": "VOICE_TRIGGER",
  "correlation_id": "uuid-123",
  "referral_id": "ref-456",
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
  "attempt_number": 1,
  "sip_trunk_id": "ST_your_trunk_id_here"
}
```

### Direct Agent Testing

```python
from medmatch_voice_agent.deploy import dispatch_outbound_call
import json

# Create trigger
trigger = { ... }  # Voice trigger JSON

# Dispatch call
job_id = dispatch_outbound_call(
    lk_api, 
    json.dumps(trigger), 
    "ST_your_trunk_id"
)
```

## Call Flow

1. **Trigger**: Mladen's system publishes `VOICE_TRIGGER` to SQS
2. **Lambda**: Validates trigger, checks policies, dispatches agent
3. **Agent**: Joins LiveKit room, places SIP call
4. **Conversation**: Follows script, uses function tools for actions
5. **Disposition**: Determines outcome, ends call
6. **Outcome**: Sends `VOICE_OUTCOME` to Mladen's webhook

## Disposition Codes

The system supports 30+ disposition codes including:
- `CONFIRM_RECEIPT_READY_TODAY`: Provider confirms they'll review today
- `RESEND_EMAIL`: Provider wants link resent via email  
- `PATIENT_CONSENT_WILL_COMPLETE_TODAY`: Patient will complete consent
- `ESCALATION_REQUIRED`: Human review needed
- `VOICEMAIL_LEFT`: Message left on voicemail
- `CALL_FAILED`: Technical failure

## Scaling

- **50-100 calls/day**: Runs on single LiveKit Cloud deployment
- **Higher volumes**: Auto-scales agents, add phone numbers as needed
- **Phone numbers**: Each handles 1 concurrent call
- **Rule of thumb**: Peak concurrent calls = number of phone numbers needed

## Development

### Adding New Scripts

1. Define script in `script_registry.py`:
   ```python
   "NEW_SCRIPT_V1": ScriptDefinition(
       script_id="NEW_SCRIPT_V1",
       name="New Script",
       purpose="Script purpose",
       # ... configuration
   )
   ```

2. Add disposition codes to `models.py`
3. Test with deployment tools

### Testing

```bash
# Test script registry
uv run python -c "from medmatch_voice_agent.script_registry import get_all_script_ids; print(get_all_script_ids())"

# Test Lambda handler locally  
uv run python medmatch_voice_agent/lambda_handler.py

# Test deployment tools
uv run python medmatch_voice_agent/deploy.py
```

## Compliance Notes

- **HIPAA**: All components support BAA agreements
- **Recording**: Disabled by default, requires legal approval
- **Audit**: Full event logging with correlation IDs
- **PHI**: Never transmitted or stored in system
- **Escalation**: Automatic human handoff for edge cases

## Support

For deployment and configuration support, refer to:
- [LiveKit Agents Documentation](https://docs.livekit.io/agents)
- [LiveKit Telephony Guide](https://docs.livekit.io/telephony)
- Architecture documents in `docs/` directory
