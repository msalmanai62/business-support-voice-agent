# MedMatch Voice Agent - Architecture & Engineering Plan

## 1. What We Are Building

The MedMatch Voice Agent is an outbound AI voice system that calls providers and patients on behalf of MedMatch's referral engine. The agent speaks naturally, understands natural language responses, follows a structured script, determines the correct disposition, and ends the call.

The agent calls someone, asks questions within a script, understands their natural language response ("can you send it by fax instead?", "wrong number", "who is the patient?"), and closes the call with a structured outcome.

## 2. Core Technology Stack

| Layer | Technology |
|-------|------------|
| Voice AI framework | LiveKit Agents (Python SDK) |
| Speech-to-text | Deepgram Nova-3 |
| LLM (understanding + script) | OpenAI GPT-4.1-mini |
| Text-to-speech | Cartesia Sonic-3 |
| Telephony (PSTN) | LiveKit Phone Numbers OR Twilio SIP trunk → LiveKit |
| Agent hosting | LiveKit Cloud (managed, auto-scaled) |
| Call initiation | AWS Lambda (Python) |
| Queue | AWS SQS Standard + Dead Letter Queue |
| Database | AWS DynamoDB |
| Secrets | AWS Secrets Manager |
| Feature flags / kill switch | AWS SSM Parameter Store |

## 3. System Architecture

### 3.1 Full System Diagram

```
[Mladen's System] → [SQS Queue] → [AWS Lambda] → [LiveKit Cloud]
                                       ↓              ↓
                                  [DynamoDB]    [AI Agent Worker]
                                       ↑              ↓
                                  [Webhook] ← [Voice Outcome]
```

### 3.2 Two Separate Processes

| Process | What it does |
|---------|--------------|
| AWS Lambda (short-lived, ~2-3 sec) | Consumes SQS message. Validates trigger. Checks policy (call window, max attempts, DNC list). Creates LiveKit room. Dispatches agent job. Initiates SIP call. Writes to database. Done. |
| LiveKit Agent Worker (persistent, duration of call) | Joins the LiveKit room. Streams audio through Deepgram STT -> GPT-4.1-mini -> Cartesia TTS. Follows script. Understands natural language. Emits outcome when call is complete. |

Lambda is the bridge between Mladen's event system and LiveKit. It handles the short orchestration work. The agent worker handles the live conversation independently.

## 4. How the Conversational Agent Works

Each VOICE_TRIGGER carries a script_id. Lambda constructs a system prompt for that script and dispatches it as part of the agent job. The LLM receives the script as its instructions and conducts the conversation naturally.

### Global Rules (injected into every system prompt)

• Never state patient name, DOB, diagnosis, or treatment details
• Never ask for PHI or identifiers
• If asked "who is the patient?" → redirect to secure link
• If conversation becomes clinical or open-ended → ESCALATION_REQUIRED, end call
• If threats, harassment, or wrong party → end call with appropriate disposition
• Once a disposition is determined → call end_call() and close the call

### LLM Tools

The LLM has a small set of tools it can call during the conversation:

| Tool | Purpose |
|------|---------|
| end_call(disposition, notes) | Terminates the call with a structured disposition code |
| escalate(reason) | Flags for human review, calls end_call(ESCALATION_REQUIRED) |
| resend_link(channel) | Records that caller wants link resent via fax or email |

### Example Exchange

**Agent:** "Hello. This is an automated call from MedMatch. Your office has a referral request to review. Can I speak with your referral coordinator?"

**Caller:** "This is the front desk, what's this about?"

**Agent:** "A referral request is waiting for review via a secure link. Have you received the secure link we sent by fax?"

**Caller:** "We don't have a fax machine anymore, can you send it by email?"

**Agent:** "Of course. I'll make a note to resend the link by email. Is there anything else I can help with?"

**Caller:** "No that's fine"

**Agent:** "Thank you. Have a good day." [calls end_call("RESEND_EMAIL")]

## 5. End-to-End Call Flow

### Flow Diagram

```
VOICE_TRIGGER → Lambda Validation → Call Policy Check → LiveKit Room Creation 
      ↓                ↓                    ↓                     ↓
   SQS Queue → Policy Enforcement → DynamoDB Write → Agent Dispatch
      ↓                ↓                    ↓                     ↓
Dead Letter Queue ← Failed Calls ← Audit Log ← Conversational Agent
                                                        ↓
                                               VOICE_OUTCOME → Webhook
```

### VOICE_TRIGGER Input (from Mladen)

```json
{
  "event_type": "VOICE_TRIGGER",
  "correlation_id": "uuid-v4",
  "referral_id": "uuid-v4",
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
```

### VOICE_OUTCOME Output (to Mladen)

```json
{
  "event_type": "VOICE_OUTCOME",
  "correlation_id": "uuid-v4",
  "referral_id": "uuid-v4",
  "script_id": "PROVIDER_RECEIPT_CONFIRMATION_V1",
  "attempt_number": 1,
  "disposition": "RESEND_EMAIL",
  "connected": true,
  "voicemail_left": false,
  "escalation_required": false,
  "timestamp": "2026-02-20T14:03:22Z",
  "audit": {
    "agent_version": "voice-agent-1.0.0",
    "transcript_hash": "sha256:abc123...",
    "recording_enabled": false
  }
}
```

## 6. Retry Logic

```
VOICE_TRIGGER → Attempt 1 → [Success/Failure]
                    ↓
               [If Failed] → Wait (retry_interval_minutes)
                    ↓
               Attempt 2 → [Success/Failure]
                    ↓
               [If Failed] → Wait (retry_interval_minutes)
                    ↓
               Attempt 3 → [Success/Final Failure]
                    ↓
            [If Still Failed] → Dead Letter Queue
```

## 7. Scaling

At 50–100 calls/day with 3 phone numbers, average concurrency stays at 1–2 simultaneous calls - well within capacity.

If call volume grows:
• LiveKit Cloud auto-scales agent workers automatically - no action needed on the agent side
• Phone numbers are the only bottleneck. Each number handles 1 concurrent call
• Buy additional numbers through the LiveKit dashboard (or Twilio if using SIP trunk)
• Rule of thumb: peak concurrent calls = number of phone numbers needed

Two options for phone numbers:

| Option | Details |
|--------|---------|
| LiveKit Phone Numbers | Buy directly through LiveKit dashboard. Simplest setup. US local and toll-free. Recommended for MVP. |
| Twilio SIP trunk → LiveKit | Connect Twilio as SIP provider into LiveKit. More setup, but access to Twilio's full number inventory including non-US numbers. |

Start with LiveKit Phone Numbers. Switch to Twilio SIP trunk if non-US numbers are needed later.

## 8. PHI Safety & Compliance

| Rule | Implementation |
|------|----------------|
| No PHI spoken in calls | System prompt global rules prohibit patient name, DOB, diagnosis, identifiers. LLM enforced on every call. |
| No PHI in logs | Database stores referral_id, call_id, disposition. Transcript hash only (SHA-256), not raw transcript. |
| Phone numbers | Not persisted by my system. Come in via VOICE_TRIGGER payload at call time only. |
| Recording | Disabled by default (recording_enabled: false). Requires legal sign-off to enable. |
| Secrets | LiveKit, OpenAI, Deepgram, Cartesia keys in AWS Secrets Manager. Rotatable. Never in code. |
| Audit trail | Database with point-in-time recovery. Every event logged with timestamp, correlation_id, agent_version. |
| PHI request handling | If caller asks for patient details → LLM redirects to secure link → ESCALATION_REQUIRED disposition. |

## 9. Integration with Mladen's System

```
[Mladen's System] ──→ [SQS: VOICE_TRIGGER] ──→ [My Voice Agent]
                                                        ↓
[Mladen's Webhook] ←── [HTTP POST: VOICE_OUTCOME] ←────┘
```

**What Mladen's system sends me:**
• VOICE_TRIGGER events published to SQS when SLA risk or delivery is unconfirmed

**What I send Mladen's system:**
• VOICE_OUTCOME events via HTTP POST to his webhook with disposition codes
• Escalation flags so his system can create human tasks
• I never write to his database or modify any referral state

## 10. Sprint 1 Foundation Checklist

| Deliverable | Implementation |
|-------------|----------------|
| Kill switch | SSM Parameter Store: /medmatch/voice-agent/enabled. Lambda reads on every invocation. If false: drop message, log, stop. |
| PHI-safe prompt hygiene | No PHI fields referenced in any script prompt. Automated test: scan prompts for known PHI field names. |
| AI action logging | Database table for audit log. Every event: INITIATED, CONNECTED, DISPOSITION, OUTCOME — with correlation_id, attempt_number, agent_version. |
| Deterministic input contracts | Pydantic models for VOICE_TRIGGER. Malformed messages go to DLQ with error log, never processed. |
| Script registry | Allowlist of approved script_ids. Agent refuses to run any script not in registry. Fail closed. |
| Explanation guardrails | Global rules in every system prompt. Tested with adversarial inputs (ask for patient name, ask clinical question). |

## 11. Assumptions

• LiveKit Cloud is acceptable as a managed vendor (HIPAA BAA available)
• OpenAI, Deepgram, Cartesia are acceptable AI vendors (all have BAAs available)
• AWS is the cloud provider
• English only for MVP
• Recording disabled by default
• 50–100 calls/day initial volume

## 12. One-Line Summary

Mladen's system publishes a VOICE_TRIGGER to SQS → Lambda validates and initiates → LiveKit connects a Python AI agent to the PSTN call → the agent uses Deepgram + GPT-4.1-mini + Cartesia to have a natural scripted conversation → the agent emits a VOICE_OUTCOME → Mladen's system acts on the result.

---

**References:**
- Livekit pricing page: https://livekit.io/pricing
- TwiML: https://www.twilio.com/docs/voice/twiml
