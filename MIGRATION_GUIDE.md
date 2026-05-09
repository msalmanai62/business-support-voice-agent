# Migration Guide: MedMatch to Business Support Voice Agent

## Overview

The system has been completely transformed from a deterministic medical script-following agent to a general-purpose business support assistant with RAG capabilities.

## Key Changes

### 1. Architecture Changes

| Before | After |
|--------|-------|
| AWS Lambda + SQS | Python scripts (no queue) |
| DynamoDB | PostgreSQL + SQLAlchemy |
| SSM Parameter Kill Switch | Redis Kill Switch |
| Deterministic Scripts | General AI with RAG |
| Outbound Only | Inbound + Outbound |
| Medical Referral Focus | General Business Support |

### 2. Database Migration

**Old (DynamoDB):**
- Call attempts table
- Audit log table  
- DNC list table

**New (PostgreSQL):**
- `call_sessions` - Full call tracking
- `audit_logs` - Comprehensive audit trail
- `dnc_list` - Do Not Call list
- `knowledge_documents` - RAG metadata
- `knowledge_chunks` - Document chunks
- `rag_queries` - Query analytics
- `system_config` - Configuration storage

### 3. New Files Created

```
voice_agent/
├── __init__.py
├── agent.py                    # Main Business Support Agent
├── models.py                   # SQLAlchemy models
├── database.py                 # DB connection/config
├── db_operations.py            # DB operations
├── rag.py                      # RAG functionality
├── migrations/
│   ├── env.py                  # Alembic environment
│   ├── alembic.ini             # Alembic config
│   └── versions/
│       └── 001_initial_schema.py  # Initial migration
├── tools/
│   ├── transfer.py             # Call transfer tool
│   └── rag_query.py            # RAG query tool
└── utils/
    ├── redis_client.py         # Redis/kill switch
    └── call_policy.py          # Policy validation

scripts/
├── init_db.py                  # Database initialization
├── outbound_call.py            # Outbound call script
├── retry_calls.py              # Retry mechanism
└── ingest_documents.py         # Document ingestion

config/
└── settings.py                 # Application settings
```

### 4. Modified Files

- `requirements.txt` - Updated dependencies
- `pyproject.toml` - Updated project metadata
- `.env.example` - New configuration variables
- `README.md` - Complete rewrite

### 5. Removed (No Longer Needed)

- `medmatch_voice_agent/lambda_handler.py` - Lambda handler removed
- `medmatch_voice_agent/outcome_processor.py` - SQS processing removed
- `medmatch_voice_agent/script_registry.py` - Scripts replaced with RAG
- `medmatch_voice_agent/response_templates.py` - Templates replaced
- AWS-specific dependencies

## Migration Steps

### 1. Database Setup

```bash
# Install PostgreSQL (14+)
# Create database
createdb voice_agent

# Run migrations
python scripts/init_db.py
# OR
alembic upgrade head
```

### 2. Environment Configuration

```bash
# Copy and update environment
cp .env.example .env
# Edit .env with your settings

# Required new variables:
# - DATABASE_URL or DB_HOST, DB_PORT, etc.
# - REDIS_URL or REDIS_HOST
# - PINECONE_API_KEY
# - TRANSFER_PHONE_NUMBER
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Redis Setup

```bash
# Install and start Redis
redis-server

# Test connection
python -c "from voice_agent.utils.redis_client import check_kill_switch; print('Kill switch:', check_kill_switch())"
```

### 5. Pinecone Setup

```bash
# Set PINECONE_API_KEY in .env
# Ingest initial documents
python scripts/ingest_documents.py file docs/faq.pdf --tag faq
```

### 6. Deploy Agent

```bash
# Deploy to LiveKit Cloud
lk agent deploy voice_agent/agent.py
```

### 7. Test

```bash
# Make a test outbound call
python scripts/outbound_call.py +15551234567 --name "Test User"
```

## Data Migration (If Needed)

To migrate data from old DynamoDB to new PostgreSQL:

```python
# Example migration script
from medmatch_voice_agent.db_operations import VoiceAgentDB as OldDB
from voice_agent.db_operations import VoiceAgentDB as NewDB

old_db = OldDB()
new_db = NewDB()

# Migrate DNC list
old_dnc = old_db.dnc_list_table.scan()
for item in old_dnc['Items']:
    new_db.add_to_dnc_list(
        phone_e164=item['phone_e164'],
        reason=item.get('reason', ''),
        source=item.get('source', 'migration')
    )
```

## Usage Differences

### Before (Lambda + SQS)
```python
# Publish to SQS
sqs.send_message(
    QueueUrl=queue_url,
    MessageBody=json.dumps(voice_trigger)
)
```

### After (Direct Script)
```python
from scripts.outbound_call import initiate_outbound_call

result = initiate_outbound_call(
    phone_number="+15551234567",
    contact_name="John Doe",
    context={"org_name": "Acme"}
)
```

## Rollback Plan

If you need to rollback:

1. Keep old `medmatch_voice_agent/` directory
2. Point production to old Lambda handlers
3. Restore old environment variables
4. Database can coexist (different tables)

## Support

For migration support:
- Review `README.md` for new usage patterns
- Check `config/settings.py` for all configuration options
- Use `scripts/init_db.py` to verify database setup

## Summary

The new system provides:
- **Flexibility**: General AI instead of rigid scripts
- **Knowledge Base**: RAG for answering customer questions
- **Transfer Capability**: Seamless handoff to humans
- **Better Analytics**: Full relational database
- **Simpler Architecture**: No AWS dependencies
- **Inbound Support**: Handle both directions
- **Production Ready**: Kill switch, retry logic, comprehensive logging
