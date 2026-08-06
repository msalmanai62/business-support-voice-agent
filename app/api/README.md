# Voice Agent Management API

FastAPI-based REST API for managing the Business Support Voice Agent.

## Features

- **Outbound Call Management** - Initiate, track, and retry calls
- **Call Analytics** - Statistics, filtering, and detailed views
- **Audit Logging** - Comprehensive logging of all system events
- **DNC List Management** - Do Not Call list administration
- **Knowledge Base** - Document ingestion and semantic search
- **System Health** - Health checks and configuration management

## Quick Start

### Installation

```bash
# Install dependencies
pip install -r requirements.txt

# Or using uv
uv pip install -e .
```

### Running the API

```bash
# Development mode with auto-reload
uvicorn api.main:app --reload --host 0.0.0.0 --port 8000

# Production mode
uvicorn api.main:app --host 0.0.0.0 --port 8000
```

### Environment Variables

Create a `.env` file based on `.env.example`:

```env
# Database
DATABASE_URL=postgresql://voice_agent:voice_agent@localhost:5432/voice_agent

# Redis (optional, for kill switch)
REDIS_URL=redis://localhost:6379/0

# API Configuration
API_KEY=your-secret-api-key  # Optional: enables API key auth

# All other variables from voice agent config
```

## API Endpoints

### Health & System

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | API information |
| GET | `/health` | Basic health check |
| GET | `/api/v1/system/config` | System configuration |
| GET | `/api/v1/system/health/detailed` | Detailed health status |

### Kill Switch

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/system/kill-switch` | Check kill switch status |
| POST | `/api/v1/system/kill-switch/{enable\|disable}` | Control kill switch |

### Calls

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/calls/outbound` | Initiate outbound call |
| GET | `/api/v1/calls` | List calls with filters |
| GET | `/api/v1/calls/stats` | Get call statistics |
| GET | `/api/v1/calls/{call_id}` | Get call details by ID |
| GET | `/api/v1/calls/by-correlation/{voice_trigger_id}` | Get call by correlation ID |
| POST | `/api/v1/calls/{call_id}/retry` | Retry a failed call |

**Query Parameters for List Calls:**
- `phone_filter` - Filter by phone number (partial match)
- `status_filter` - Filter by call status
- `disposition_filter` - Filter by disposition
- `direction_filter` - Filter by direction (inbound/outbound)
- `date_from` / `date_to` - Date range filter
- `limit` / `offset` - Pagination

### Audit Logs

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/logs` | List audit logs |
| GET | `/api/v1/logs/by-correlation/{voice_trigger_id}` | Logs by correlation ID |
| GET | `/api/v1/logs/event-types` | List distinct event types |
| GET | `/api/v1/logs/recent` | Recent logs (last N minutes) |

### DNC (Do Not Call) List

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/dnc` | List DNC entries |
| GET | `/api/v1/dnc/{phone_number}` | Get DNC entry details |
| GET | `/api/v1/dnc/check/{phone_number}` | Quick check if number is blocked |
| POST | `/api/v1/dnc` | Add number to DNC list |
| DELETE | `/api/v1/dnc/{phone_number}` | Remove number from DNC list |
| POST | `/api/v1/dnc/remove` | Remove number (POST alternative) |

### Knowledge Base

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/knowledge-base/documents` | List documents |
| POST | `/api/v1/knowledge-base/documents` | Add document by path |
| POST | `/api/v1/knowledge-base/documents/upload` | Upload document file |
| GET | `/api/v1/knowledge-base/documents/{document_id}` | Get document details |
| DELETE | `/api/v1/knowledge-base/documents/{document_id}` | Delete document |
| POST | `/api/v1/knowledge-base/query` | Query knowledge base |
| GET | `/api/v1/knowledge-base/source-tags` | List source tags |

## API Examples

### Initiate Outbound Call

```bash
curl -X POST http://localhost:8000/api/v1/calls/outbound \
  -H "Content-Type: application/json" \
  -d '{
    "contact": {
      "phone_e164": "+15551234567",
      "name": "John Doe",
      "call_window_start": "09:00",
      "call_window_end": "17:00",
      "timezone": "America/New_York"
    },
    "context": {
      "org_name": "Business Support",
      "callback_number": "+15559876543"
    }
  }'
```

**Response:**
```json
{
  "success": true,
  "voice_trigger_id": "call-15551234567-20240115143025123456",
  "job_id": "AG_abc123",
  "room_name": "voice-call-a1b2c3d4e5",
  "status": "initiated"
}
```

### List Calls

```bash
curl "http://localhost:8000/api/v1/calls?limit=10&status_filter=completed"
```

### Get Call Statistics

```bash
curl "http://localhost:8000/api/v1/calls/stats?hours=24"
```

### Query Knowledge Base

```bash
curl -X POST http://localhost:8000/api/v1/knowledge-base/query \
  -H "Content-Type: application/json" \
  -d '{
    "query": "What are your business hours?",
    "k": 5,
    "source_tag": "support_docs",
    "min_score": 0.7
  }'
```

### Upload Document

```bash
curl -X POST http://localhost:8000/api/v1/knowledge-base/documents/upload \
  -F "file=@/path/to/document.pdf" \
  -F "source_tag=support_docs" \
  -F 'metadata={"category":"faq"}'
```

### Add to DNC List

```bash
curl -X POST http://localhost:8000/api/v1/dnc \
  -H "Content-Type: application/json" \
  -d '{
    "phone_e164": "+15551234567",
    "reason": "Customer request",
    "source": "api_request"
  }'
```

### Remove from DNC List

```bash
curl -X DELETE http://localhost:8000/api/v1/dnc/+15551234567
```

### Enable Kill Switch

```bash
curl -X POST http://localhost:8000/api/v1/system/kill-switch/enable
```

## Interactive Documentation

When the API is running, access interactive documentation at:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc
- **OpenAPI Schema**: http://localhost:8000/openapi.json

## Architecture

```
api/
├── main.py           # FastAPI application entry point
├── dependencies.py   # Database sessions, auth dependencies
├── schemas.py        # Pydantic request/response models
├── routers/
│   ├── calls.py      # Call management endpoints
│   ├── logs.py       # Audit log endpoints
│   ├── dnc.py        # DNC list endpoints
│   ├── knowledge_base.py  # Knowledge base endpoints
│   └── system.py     # System/health endpoints
└── README.md         # This file
```

## Error Handling

The API uses standard HTTP status codes:

- `200` - Success
- `201` - Created
- `202` - Accepted (async operation started)
- `204` - No Content (successful deletion)
- `400` - Bad Request (invalid input)
- `401` - Unauthorized (missing API key)
- `403` - Forbidden (invalid API key)
- `404` - Not Found
- `500` - Internal Server Error

Error responses include a detail message:

```json
{
  "detail": "Phone number is on Do Not Call list"
}
```

## Authentication

Authentication is optional. To enable API key authentication:

1. Set `API_KEY` in your environment or `.env` file
2. Include the key in requests: `X-API-Key: your-secret-key`

Without authentication, all endpoints are publicly accessible.

## Rate Limiting

Rate limiting is not implemented in the base version. Consider adding:

- SlowAPI for rate limiting
- Redis for distributed rate limiting
- Per-endpoint rate limits for expensive operations

## Development

### Running Tests

```bash
pytest tests/api/
```

### Code Style

```bash
# Format with black
black api/

# Lint with ruff
ruff check api/
```

## Production Deployment

### Docker

```dockerfile
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### Environment Variables

Ensure all required environment variables are set:

```bash
# Required
DATABASE_URL=
LIVEKIT_URL=
LIVEKIT_API_KEY=
LIVEKIT_API_SECRET=
PINECONE_API_KEY=
GOOGLE_API_KEY=

# Optional
REDIS_URL=
API_KEY=
TRANSFER_PHONE_NUMBER=
OUTBOUND_TRUNK_ID=
```

## License

Same as the parent project.
