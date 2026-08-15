# AI Business Support Voice Agent

A production-ready AI voice agent system for handling inbound and outbound business support calls and consultation scheduling. Features RAG (Retrieval Augmented Generation) for knowledge base queries, call transfer to human agents, comprehensive call analytics, and intelligent consultation booking with business hours management.

## Solution Overview

The AI Business Support Voice Agent is an intelligent, AI-powered customer support solution designed to help businesses automate customer interactions through both their website and telephone system. The solution provides natural, human-like conversations, allowing customers to ask questions, receive instant support, schedule consultations, and speak with a human representative whenever required.

## Architecture

The system is designed as a general-purpose business support assistant with the following components:

- **Python Scripts**: Direct script execution for agent operations
- **LiveKit Agents**: Handles live voice conversations using OpenAI GPT-4o Realtime
- **FastAPI + Uvicorn**: REST API for management and operations
- **PostgreSQL + SQLAlchemy**: Relational database for call tracking, consultations, and analytics
- **Alembic**: Database migrations
- **Redis**: Kill switch and caching
- **Pinecone**: Vector database for RAG knowledge base
- **Web Frontend**: Management dashboard for calls, consultations, and system monitoring
- **SIP/Telephony**: LiveKit Phone Numbers or custom SIP trunk integration
- **WebRTC**: Browser-based voice assistant for website integration

## Key Components

### 1. Core Agent Framework (`voice_agent/agent.py`)
- **BusinessSupportAgent**: General-purpose support agent
- **Function Tools**:
  - `rag_query()`: Query knowledge base for answers
  - `transfer_call()`: Transfer to human representative
  - `add_to_dnc()`: Add number to Do Not Call list
  - `schedule_consultation()`: Schedule new consultations
  - `check_availability()`: Check time slot availability
  - `find_available_slots()`: Find nearest available time slots
  - `get_consultations()`: Get user's upcoming consultations
  - `update_consultation()`: Update/reschedule existing consultations
  - `cancel_consultation()`: Cancel existing consultations
  - `end_call()`: End the call professionally
- **Capabilities**:
  - Handles inbound and outbound calls
  - Handles web/browser voice sessions
  - Answers questions using RAG knowledge base
  - Transfers to humans when needed
  - Schedules consultations with availability checking
  - Call recording and transcript storage
  - Automatic voicemail detection

### 2. Database Layer (`voice_agent/models.py`, `voice_agent/db_operations.py`)
- **CallSession**: Complete call tracking with phone and web channel support
- **AuditLog**: Comprehensive audit trail for all system events
- **DNCList**: Do Not Call list management
- **KnowledgeDocument**: RAG document metadata
- **KnowledgeChunk**: Document chunk tracking
- **RAGQuery**: Query history and analytics
- **Consultation**: Consultation scheduling with status management
- **BusinessHours**: Configurable business hours per day and timezone
- **Holiday**: Holiday management for availability checking

### 3. Consultation System (`voice_agent/consultation_db.py`, `voice_agent/consultation_tools.py`)
- **ConsultationRepo**: Complete CRUD operations for consultations
- **BusinessHoursRepo**: Business hours management
- **HolidayRepo**: Holiday management
- **Availability Checking**: Real-time slot availability with business hours and holiday validation
- **Smart Slot Finding**: Find nearest available slots around preferred times
- **Multi-timezone Support**: Handle consultations across different timezones

### 4. RAG System (`voice_agent/rag.py`)
- **Document Ingestion**: PDF, TXT, Markdown support
- **Vector Store**: Pinecone integration
- **Source Tagging**: Organize documents by category
- **Deduplication**: Content hash-based duplicate detection

### 5. Web API (`app/api/`)
- **FastAPI Application**: REST API for all operations
- **Routers**:
  - `calls`: Call management and initiation
  - `consultations`: Consultation scheduling and management
  - `logs`: Audit log viewing
  - `dnc`: Do Not Call list management
  - `knowledge_base`: Knowledge base document management
  - `system`: System health and kill switch management
- **Web Dashboard**: Frontend for managing calls, consultations, and system monitoring

### 6. Utility Modules
- **Redis Kill Switch** (`voice_agent/redis_client.py`): Emergency system disable
- **Phone Utils** (`voice_agent/phone_utils.py`): Phone number formatting and validation
- **Transfer** (`voice_agent/transfer.py`): Call transfer and channel detection
- **Date Parser** (`voice_agent/date_parser.py`): Natural language date parsing

### 7. Scripts (`scripts/`)
- **outbound_call.py**: Initiate outbound calls
- **retry_calls.py**: Process retry queue
- **ingest_documents.py**: Add documents to knowledge base
- **init_db.py**: Database initialization
- **setup_default_business_hours.py**: Configure default business hours
- **check_business_hours.py**: Check business hours availability

## Technology Stack

| Component | Technology |
|-----------|------------|
| Voice AI Framework | LiveKit Agents (Python) |
| LLM | OpenAI GPT-4o Realtime |
| Telephony | LiveKit Phone Numbers / SIP |
| WebRTC | LiveKit WebRTC for browser sessions |
| Agent Hosting | LiveKit Cloud / Self-hosted |
| API Framework | FastAPI with Uvicorn |
| Database | PostgreSQL 15+ |
| ORM | SQLAlchemy 2.0 (Async) |
| Migrations | Alembic |
| Cache/Kill Switch | Redis 7 |
| Vector Database | Pinecone 5.x |
| Embeddings | OpenAI text-embedding-3-small |
| Document Processing | PyPDF, LangChain |
| Frontend | Vanilla JavaScript + CSS |
| Containerization | Docker & Docker Compose |
| Package Management | UV (Python package manager) |
| Python Version | 3.12+ |

## Installation

### Prerequisites

1. **Docker & Docker Compose**: For PostgreSQL and Redis
2. **Python 3.12+**: Required Python version
3. **UV**: Modern Python package manager (recommended)
4. **LiveKit Account**: For voice services and agent hosting
5. **Pinecone Account**: For vector database
6. **OpenAI API Key**: For LLM and embeddings

### Quick Start with Docker Compose

1. **Clone and Setup**:
   ```bash
   # Clone the repository
   git clone <repo-url>
   cd voice-calling-agent
   
   # Start infrastructure services
   docker-compose up -d
   ```

2. **Install Dependencies**:
   ```bash
   # Install UV if not already installed
   pip install uv
   
   # Install project dependencies
   uv sync
   ```

3. **Configure Environment**:
   ```bash
   cp .env.example .env
   # Edit .env with your configuration
   ```

4. **Initialize Database**:
   ```bash
   # Create database tables
   python scripts/init_db.py
   
   # Setup default business hours
   python scripts/setup_default_business_hours.py
   ```

5. **Start Web API**:
   ```bash
   # Start the FastAPI server
   python run_api.py
   
   # Access the web dashboard at http://localhost:8000
   # API documentation at http://localhost:8000/docs
   ```

6. **Deploy Agent**:
   ```bash
   # Deploy to LiveKit Cloud
   lk agent deploy voice_agent/agent.py
   
   # Or run locally for testing
   python voice_agent/agent.py
   ```

### Manual Setup (Without Docker)

1. **Install PostgreSQL 15+ and Redis 7+**
2. **Create database**: `createdb voice_agent`
3. **Follow steps 2-6 from Quick Start above**

## Usage

### Web Dashboard

Access the web dashboard at `http://localhost:8000` after starting the API server. The dashboard provides:

- **Dashboard**: Overview of call statistics and recent activity
- **Calls**: View and manage call history
- **Make Call**: Initiate outbound calls
- **Audit Logs**: View system audit trail
- **DNC List**: Manage Do Not Call list
- **Knowledge Base**: Upload and manage RAG documents
- **Consultations**: Schedule and manage consultations
- **System**: Monitor system health and control kill switch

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

**Via Command Line:**
```bash
# Simple outbound call
python scripts/outbound_call.py +15551234567

# With contact name and organization
python scripts/outbound_call.py +15551234567 --name "John Doe" --org "Acme Corp"

# With call window restrictions
python scripts/outbound_call.py +15551234567 --window-start 09:00 --window-end 17:00 --timezone America/New_York
```

**Via Web API:**
```bash
curl -X POST http://localhost:8000/api/v1/calls/outbound \
  -H "Content-Type: application/json" \
  -d '{
    "phone_number": "+15551234567",
    "contact_name": "John Doe",
    "context": {"org_name": "Acme Corp"}
  }'
```

**Python API:**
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

### 3. Consultation Scheduling

**Via Web API:**
```bash
# Check availability
curl -X POST http://localhost:8000/api/v1/consultations/check-availability \
  -H "Content-Type: application/json" \
  -d '{
    "consultation_date": "2024-08-15",
    "start_time": "14:00",
    "duration_minutes": 30,
    "timezone": "America/New_York"
  }'

# Create consultation
curl -X POST http://localhost:8000/api/v1/consultations/ \
  -H "Content-Type: application/json" \
  -d '{
    "phone_number": "+15551234567",
    "topic": "Product Demo",
    "consultation_date": "2024-08-15",
    "start_time": "14:00",
    "duration_minutes": 30,
    "timezone": "America/New_York",
    "notes": "Interested in enterprise plan"
  }'

# Get consultations by phone number
curl http://localhost:8000/api/v1/consultations/phone/+15551234567

# Update consultation time
curl -X PUT http://localhost:8000/api/v1/consultations/CONS-20240815140000-ABC123/time \
  -H "Content-Type: application/json" \
  -d '{
    "consultation_date": "2024-08-16",
    "start_time": "10:00",
    "duration_minutes": 30,
    "timezone": "America/New_York"
  }'

# Cancel consultation
curl -X DELETE http://localhost:8000/api/v1/consultations/CONS-20240815140000-ABC123
```

**Via Voice Agent:**
The agent can schedule consultations during voice conversations using natural language:
- "I'd like to schedule a consultation"
- "Book me a 30-minute appointment for tomorrow at 2 PM"
- "Check if next Monday at 10 AM is available"

### 4. Handling Inbound Calls

Inbound calls are automatically handled by the agent. Configure SIP trunk in LiveKit:

```bash
# Create dispatch rule for inbound calls
lk sip dispatch-rule create \
  --name "Inbound Support" \
  --trunk "ST_your_trunk_id" \
  --agent-name "business-support-agent"
```

### 5. Web Voice Sessions

For website integration, use the LiveKit WebRTC SDK to create browser-based voice sessions:

```javascript
// The agent automatically detects web vs. phone sessions
// and adjusts behavior accordingly (e.g., transfer availability)
```

### 6. Processing Retries

Failed calls (no answer, busy, failed) are automatically queued for retry:

```bash
# Run retry cycle once
python scripts/retry_calls.py --max 10

# Run in continuous loop (production)
python scripts/retry_calls.py --loop --interval 300  # Check every 5 minutes
```

## Call Flow

### Outbound Phone Calls:
1. **Initiation**: `outbound_call.py` creates call session in database
2. **Validation**: Checks kill switch, DNC list, call window
3. **Dispatch**: LiveKit agent joins room and places SIP call
4. **Conversation**: Agent answers questions using RAG, schedules consultations, transfers if needed
5. **Completion**: Call outcome recorded, retry scheduled if needed

### Inbound Phone Calls:
1. **Incoming**: SIP trunk routes call to LiveKit room
2. **Dispatch Rule**: LiveKit dispatches agent to room
3. **Conversation**: Agent greets customer, answers questions, schedules consultations, transfers if needed
4. **Completion**: Call details recorded for analytics

### Web Voice Sessions:
1. **Connection**: User connects via WebRTC from website
2. **Agent Activation**: LiveKit dispatches agent to room
3. **Conversation**: Agent assists with questions, consultation scheduling (with phone number collection)
4. **Transfer Handling**: Agent flags for human follow-up (live transfer not available on web)
5. **Completion**: Session details recorded for analytics

### Consultation Scheduling Flow:
1. **Request**: Customer requests consultation (voice or API)
2. **Information Collection**: Agent collects phone, topic, date, time, duration
3. **Availability Check**: System checks business hours, holidays, and existing bookings
4. **Confirmation**: Agent confirms details and provides consultation ID
5. **Recording**: Consultation saved to database with SCHEDULED status
6. **Management**: Consultations can be rescheduled, cancelled, or viewed via API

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

- **call_sessions**: All call details including transcript, recording, duration, channel (phone/web)
- **audit_logs**: Complete audit trail of all system events
- **dnc_list**: Do Not Call list
- **knowledge_documents**: RAG document metadata
- **knowledge_chunks**: Document chunks with vector IDs
- **rag_queries**: Query history for analytics
- **consultations**: Consultation scheduling with status, time, and availability tracking
- **business_hours**: Configurable business hours per day of week and timezone
- **holidays**: Holiday management for availability checking

## API Reference

The FastAPI application provides comprehensive REST endpoints for all operations. Access interactive API documentation at `http://localhost:8000/docs` (Swagger UI) or `http://localhost:8000/redoc` (ReDoc).

### Main API Endpoints

#### Calls (`/api/v1/calls`)
- `POST /outbound` - Initiate outbound call
- `GET /` - List all calls with filtering
- `GET /{call_id}` - Get call details
- `GET /statistics` - Get call statistics

#### Consultations (`/api/v1/consultations`)
- `GET /` - List consultations with filtering
- `POST /` - Create new consultation
- `GET /{consultation_id}` - Get consultation by ID
- `GET /phone/{phone_number}` - Get consultations by phone number
- `GET /upcoming/all` - Get all upcoming consultations
- `PUT /{consultation_id}/time` - Update consultation time
- `PUT /{consultation_id}` - Update consultation details
- `DELETE /{consultation_id}` - Cancel consultation
- `POST /check-availability` - Check time slot availability
- `POST /find-available-slots` - Find nearest available slots

#### Knowledge Base (`/api/v1/knowledge-base`)
- `POST /ingest` - Ingest documents
- `GET /documents` - List documents
- `DELETE /documents/{document_id}` - Delete document
- `POST /query` - Query knowledge base

#### DNC List (`/api/v1/dnc`)
- `GET /` - List DNC entries
- `POST /` - Add number to DNC
- `DELETE /{phone_number}` - Remove from DNC

#### Audit Logs (`/api/v1/logs`)
- `GET /` - List audit logs with filtering

#### System (`/api/v1/system`)
- `GET /health` - Health check
- `GET /kill-switch` - Get kill switch status
- `POST /kill-switch` - Toggle kill switch
- `GET /business-hours` - Get business hours
- `POST /business-hours` - Set business hours
- `GET /holidays` - Get holidays
- `POST /holidays` - Add holiday

## Key Features

### 1. Dual Channel Support
- **Phone Calls**: Full SIP telephony integration with inbound/outbound calling
- **Web Sessions**: Browser-based voice assistant via WebRTC for website integration
- **Automatic Detection**: Agent automatically detects call channel and adjusts behavior

### 2. Intelligent Consultation Scheduling
- **Real-time Availability**: Check availability based on business hours, holidays, and existing bookings
- **Smart Slot Finding**: Find nearest available time slots around preferred times
- **Multi-timezone Support**: Handle consultations across different timezones
- **Business Hours Management**: Configurable hours per day of week
- **Holiday Management**: Block out holidays for availability checking
- **Full CRUD Operations**: Create, read, update, cancel consultations via API and voice

### 3. RAG-Powered Knowledge Base
- **Document Ingestion**: Support for PDF, TXT, and Markdown files
- **Vector Search**: Pinecone-powered semantic search
- **Source Tagging**: Organize documents by category
- **Deduplication**: Automatic duplicate detection via content hashing

### 4. Call Management
- **Inbound/Outbound Calls**: Handle both call directions
- **Call Transfer**: Seamless transfer to human representatives (phone only)
- **DNC List**: Do Not Call list management
- **Call Recording**: Transcript and audio recording storage
- **Audit Trail**: Complete event logging for compliance

### 5. Web Dashboard
- **Real-time Statistics**: Call metrics and performance indicators
- **Call Management**: View and manage call history
- **Consultation Calendar**: Schedule and manage consultations
- **Knowledge Base Management**: Upload and organize documents
- **System Monitoring**: Health checks and kill switch control

### 6. Enterprise Features
- **Kill Switch**: Emergency system disable via Redis
- **Async Architecture**: High-performance async/await patterns
- **Database Migrations**: Alembic for schema management
- **Containerization**: Docker Compose for easy deployment
- **Comprehensive API**: REST API with interactive documentation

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

## Business Value

This solution addresses key business challenges:

- **24/7 Availability**: Customers receive support anytime, even outside business hours
- **Cost Reduction**: Automate routine conversations, reducing support team workload
- **No Missed Calls**: Every call is answered, eliminating potential lost customers
- **Consistent Experience**: AI provides accurate, professional responses based on business knowledge
- **Better Insights**: Complete call history, transcripts, and analytics for continuous improvement
- **Flexible Scheduling**: Intelligent consultation booking with availability management
- **Multi-channel Support**: Serve customers via phone and web with a unified system
- **Scalability**: Handle multiple concurrent conversations without proportional staff increases

## Support

For deployment and configuration support:
- [LiveKit Agents Documentation](https://docs.livekit.io/agents)
- [LiveKit Telephony Guide](https://docs.livekit.io/telephony)
- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [SQLAlchemy Documentation](https://docs.sqlalchemy.org/)
- [Alembic Documentation](https://alembic.sqlalchemy.org/)
- [Pinecone Documentation](https://docs.pinecone.io/)

## License

[Specify your license here]

---

## Version History

### Version 2.0.0
- Added consultation scheduling system with business hours management
- Added web dashboard for managing calls, consultations, and system monitoring
- Added FastAPI REST API with comprehensive endpoints
- Added multi-channel support (phone and web/browser sessions)
- Added holiday management for availability checking
- Updated database schema with consultation-related tables
- Added UV package manager support
- Added Docker Compose for infrastructure services
- Updated Python version requirement to 3.12+
- Updated PostgreSQL to 15+ and Redis to 7+
- Added comprehensive API documentation with Swagger UI

### Version 1.0.0
- Initial release with core voice agent functionality
- RAG-powered knowledge base
- Inbound and outbound call handling
- Call transfer to human agents
- Do Not Call list management
- Call recording and transcript storage
- Redis kill switch functionality
