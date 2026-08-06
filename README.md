# Business Support Voice Agent

A production-ready AI voice agent system for handling inbound and outbound business support calls using LiveKit Agents. Features RAG (Retrieval Augmented Generation) for knowledge base queries, call transfer to human agents, and comprehensive call analytics.

## Architecture

The system has been redesigned from the ground up to be a general-purpose business support assistant:

- **Python Scripts**: Direct script execution (no AWS Lambda/SQS)
- **LiveKit Agents**: Handles live voice conversations using OpenAI GPT-4o Realtime
- **PostgreSQL + SQLAlchemy**: Relational database for call tracking and analytics
- **Alembic**: Database migrations
- **Redis**: Kill switch and caching
- **Pinecone**: Vector database for RAG knowledge base
- **SIP/Telephony**: LiveKit Phone Numbers or custom SIP trunk integration

## Key Components

### 1. Core Agent Framework (`voice_agent/agent.py`)
- **BusinessSupportAgent**: General-purpose support agent
- **Function Tools**:
  - `rag_query()`: Query knowledge base for answers
  - `transfer_call()`: Transfer to human representative
  - `set_disposition()`: Record call outcome
  - `detected_voicemail()`: Handle voicemail detection
  - `add_to_dnc()`: Add number to Do Not Call list
- **Capabilities**:
  - Handles inbound and outbound calls
  - Answers questions using RAG knowledge base
  - Transfers to humans when needed
  - Automatic voicemail detection
  - Call recording and transcript storage

### 2. Database Layer (`voice_agent/models.py`, `voice_agent/db_operations.py`)
- **CallSession**: Complete call tracking
- **AuditLog**: Comprehensive audit trail
- **DNCList**: Do Not Call list management
- **KnowledgeDocument**: RAG document metadata
- **KnowledgeChunk**: Document chunk tracking
- **RAGQuery**: Query history and analytics

### 3. RAG System (`voice_agent/rag.py`)
- **Document Ingestion**: PDF, TXT, Markdown support
- **Vector Store**: Pinecone integration
- **Source Tagging**: Organize documents by category
- **Deduplication**: Content hash-based duplicate detection

### 4. Utility Modules
- **Redis Kill Switch** (`voice_agent/utils/redis_client.py`): Emergency system disable
- **Call Policy** (`voice_agent/utils/call_policy.py`): Retry logic and validation

### 5. Scripts (`scripts/`)
- **outbound_call.py**: Initiate outbound calls
- **retry_calls.py**: Process retry queue
- **ingest_documents.py**: Add documents to knowledge base
- **init_db.py**: Database initialization

## Technology Stack

| Component | Technology |
|-----------|------------|
| Voice AI Framework | LiveKit Agents (Python) |
| LLM | OpenAI GPT-4o Realtime |
| Telephony | LiveKit Phone Numbers / SIP |
| Agent Hosting | LiveKit Cloud / Self-hosted |
| Database | PostgreSQL 14+ |
| ORM | SQLAlchemy 2.0 |
| Migrations | Alembic |
| Cache/Kill Switch | Redis |
| Vector Database | Pinecone |
| Embeddings | OpenAI text-embedding-3-small |
| Document Processing | PyPDF, LangChain |

## Installation

### Prerequisites

1. **PostgreSQL 14+**: Install and create a database
2. **Redis**: For kill switch functionality
3. **Python 3.11+**: Required Python version

### Setup

1. **Clone and Install**:
   ```bash
   # Clone the repository
   git clone <repo-url>
   cd voice-calling-agent
   
   # Create virtual environment
   python -m venv .venv
   source .venv/bin/activate
   
   # Install dependencies
   pip install -r requirements.txt
   ```

2. **Configure Environment**:
   ```bash
   cp .env.example .env
   # Edit .env with your configuration
   ```

3. **Initialize Database**:
   ```bash
   # Create database tables
   python scripts/init_db.py
   
   # Or use Alembic for migrations
   alembic upgrade head
   ```

4. **Deploy Agent**:
   ```bash
   # Deploy to LiveKit Cloud
   lk agent deploy voice_agent/agent.py
   
   # Or run locally for testing
   python voice_agent/agent.py
   ```

## Usage

### 1. Adding Documents to Knowledge Base

Before the agent can answer questions, add documents to the RAG knowledge base:

```bash
# Ingest a single file
python scripts/ingest_documents.py file path/to/document.pdf --tag support_docs

# Ingest an entire directory
python scripts/ingest_documents.py directory path/to/docs/ --tag faq --ext .pdf .txt .md

# List ingested documents
python scripts/ingest_documents.py list

# Delete a document
python scripts/ingest_documents.py delete path/to/document.pdf --tag support_docs
```

### 2. Initiating Outbound Calls

```bash
# Simple outbound call
python scripts/outbound_call.py +15551234567

# With contact name and organization
python scripts/outbound_call.py +15551234567 --name "John Doe" --org "Acme Corp"

# With call window restrictions
python scripts/outbound_call.py +15551234567 --window-start 09:00 --window-end 17:00 --timezone America/New_York
```

Python API:
```python
from scripts.outbound_call import initiate_outbound_call

result = initiate_outbound_call(
    phone_number="+15551234567",
    contact_name="John Doe",
    context={
        "org_name": "Acme Corp",
        "callback_number": "+18005551234"
    },
    call_window_start="09:00",
    call_window_end="17:00",
    timezone="America/New_York"
)

print(result)
# {'success': True, 'voice_trigger_id': '...', 'job_id': '...', 'status': 'initiated'}
```

### 3. Handling Inbound Calls

Inbound calls are automatically handled by the agent. Configure SIP trunk in LiveKit:

```bash
# Create dispatch rule for inbound calls
lk sip dispatch-rule create \
  --name "Inbound Support" \
  --trunk "ST_your_trunk_id" \
  --agent-name "business-support-agent"
```

### 4. Processing Retries

Failed calls (no answer, busy, failed) are automatically queued for retry:

```bash
# Run retry cycle once
python scripts/retry_calls.py --max 10

# Run in continuous loop (production)
python scripts/retry_calls.py --loop --interval 300  # Check every 5 minutes
```

## Call Flow

### Outbound Calls:
1. **Initiation**: `outbound_call.py` creates call session in database
2. **Validation**: Checks kill switch, DNC list, call window
3. **Dispatch**: LiveKit agent joins room and places SIP call
4. **Conversation**: Agent answers questions using RAG, transfers if needed
5. **Completion**: Call outcome recorded, retry scheduled if needed

### Inbound Calls:
1. **Incoming**: SIP trunk routes call to LiveKit room
2. **Dispatch Rule**: LiveKit dispatches agent to room
3. **Conversation**: Agent greets customer, answers questions, transfers if needed
4. **Completion**: Call details recorded for analytics

## Kill Switch

Emergency system disable via Redis:

```bash
# Check kill switch status
python -c "from voice_agent.utils.redis_client import get_redis_client; print(get_redis_client().get_kill_switch_info())"

# Enable kill switch (disable all agents)
python -c "from voice_agent.utils.redis_client import get_redis_client; get_redis_client().set_kill_switch(True)"

# Disable kill switch (enable agents)
python -c "from voice_agent.utils.redis_client import get_redis_client; get_redis_client().set_kill_switch(False)"
```

## Disposition Codes

The agent uses these disposition codes:

- `resolved`: Customer issue was resolved
- `transferred_to_human`: Successfully transferred to human agent
- `escalation_required`: Human follow-up needed
- `callback_scheduled`: Callback appointment scheduled
- `information_provided`: Information was delivered
- `voicemail_left`: Message left on voicemail
- `no_answer`: Call not answered
- `call_failed`: Technical failure
- `wrong_number`: Incorrect phone number
- `dnc_requested`: Customer requested Do Not Call

## Database Schema

Key tables:

- **call_sessions**: All call details including transcript, recording, duration
- **audit_logs**: Complete audit trail of all system events
- **dnc_list**: Do Not Call list
- **knowledge_documents**: RAG document metadata
- **knowledge_chunks**: Document chunks with vector IDs
- **rag_queries**: Query history for analytics

## API Reference

### VoiceTrigger Model
```python
{
  "event_type": "VOICE_TRIGGER",
  "voice_trigger_id": "unique-id",
  "direction": "outbound",
  "contact": {
    "phone_e164": "+15551234567",
    "name": "John Doe",
    "call_window_start": "09:00",
    "call_window_end": "17:00",
    "timezone": "America/New_York"
  },
  "policy": {
    "max_attempts": 3,
    "retry_interval_minutes": 60,
    "timebox_hours": 48
  },
  "sip_trunk_id": "ST_xxx",
  "attempt_number": 1,
  "context": {
    "org_name": "Acme Corp",
    "callback_number": "+18005551234"
  }
}
```

### VoiceOutcome Model
```python
{
  "event_type": "VOICE_OUTCOME",
  "voice_trigger_id": "unique-id",
  "disposition": "resolved",
  "connected": true,
  "voicemail_left": false,
  "was_transferred": false,
  "escalation_required": false,
  "duration_seconds": 245,
  "transcript": "full conversation text...",
  "recording_url": "path/to/recording.wav",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

## Development

### Running Tests
```bash
pytest tests/
```

### Database Migrations
```bash
# Create new migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head

# Rollback
alembic downgrade -1
```

### Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `LIVEKIT_URL` | LiveKit Cloud URL | Yes |
| `LIVEKIT_API_KEY` | LiveKit API key | Yes |
| `LIVEKIT_API_SECRET` | LiveKit API secret | Yes |
| `OPENAI_API_KEY` | OpenAI API key | Yes |
| `DATABASE_URL` | PostgreSQL connection string | Yes* |
| `DB_HOST`, `DB_PORT`, etc. | Database components | Yes* |
| `REDIS_URL` or `REDIS_HOST` | Redis connection | Yes |
| `PINECONE_API_KEY` | Pinecone API key | Yes |
| `SIP_TRUNK_ID` | Default SIP trunk | No |
| `TRANSFER_PHONE_NUMBER` | Human transfer number | No |

*Either DATABASE_URL or DB_* components required

## Dashboard Integration (Future)

The database is designed to support a dashboard with:

- Total calls, successful calls, failed calls
- Recent 10 calls list
- Call details: recording, transcript, duration
- Outbound call initiation
- Real-time call monitoring

Query examples:
```python
from voice_agent.db_operations import VoiceAgentDB

db = VoiceAgentDB()

# Get call statistics
stats = db.get_call_stats(hours=24)

# Get recent calls
recent = db.get_recent_calls(limit=10)

# Get call with full details
call = db.get_call_session(voice_trigger_id="xxx")
print(f"Duration: {call.duration_seconds}s")
print(f"Transcript: {call.transcript}")
```

## Support

For deployment and configuration support:
- [LiveKit Agents Documentation](https://docs.livekit.io/agents)
- [LiveKit Telephony Guide](https://docs.livekit.io/telephony)
- [SQLAlchemy Documentation](https://docs.sqlalchemy.org/)
- [Alembic Documentation](https://alembic.sqlalchemy.org/)
