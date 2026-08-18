#!/usr/bin/env python3
"""
Database CRUD Test Script (Async Repository Pattern)
Tests all async repository operations to validate models and catch SQL errors.
"""

import sys
pkg = "/home/ubuntu/work/voice-calling-agent/voice_agent"
if pkg not in sys.path:
    sys.path.append(pkg)

from dotenv import load_dotenv
load_dotenv()

import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from dotenv import load_dotenv

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

load_dotenv(override=True)

from voice_agent.models import CallDirection, CallStatus, DocumentType, CallSession, CallChannel
from voice_agent.database import get_async_db_session
from voice_agent.db_operations import (
    CallSessionRepo, DNCRepo, AuditLogRepo, KnowledgeDocumentRepo, SystemConfigRepo
)


async def test_all_repos():
    logger.info("Starting Async Database Repository Integration Tests...")
    
    # 1. Test Call Session Repo
    logger.info("Testing CallSessionRepo...")
    async with get_async_db_session() as db:
        session = await CallSessionRepo.create_call_session(
            session=db,
            voice_trigger_id="test-trigger-001",
            direction=CallDirection.OUTBOUND,
            channel=CallChannel.PHONE,
            phone_e164="+1234567890",
            contact_name="Test User",
            sip_trunk_id="ST_test123",
            room_name="test-room-001"
        )
        assert session.id is not None, "Session ID should be generated"
        assert session.voice_trigger_id == "test-trigger-001"
        
        # Test Get
        fetched = await CallSessionRepo.get_call_session(db, "test-trigger-001")
        assert fetched is not None
        assert fetched.phone_e164 == "+1234567890"
        
        # Test Update Status
        updated = await CallSessionRepo.update_call_status(
            session=db,
            voice_trigger_id="test-trigger-001",
            status=CallStatus.CONNECTED,
            notes="Connected ok"
        )
        assert updated is True
        
        # Test Complete
        completed = await CallSessionRepo.complete_call(
            session=db,
            voice_trigger_id="test-trigger-001",
            transcript="Hello, how can I help you?",
            recording_url="http://example.com/audio.mp3",
            duration_seconds=30
        )
        assert completed is True
        
        # Test Get Stats
        stats = await CallSessionRepo.get_call_stats(db, hours=24)
        assert stats["total_calls"] >= 1
        
        logger.info("CallSessionRepo tests PASSED ✅")

    # 2. Test DNC Repo
    logger.info("Testing DNCRepo...")
    async with get_async_db_session() as db:
        # Check not in DNC
        on_dnc = await DNCRepo.is_phone_on_dnc_list(db, "+9998887777")
        assert on_dnc is False
        
        # Add to DNC
        entry = await DNCRepo.add_to_dnc_list(db, "+9998887777", reason="Request", source="test")
        assert entry.phone_e164 == "+9998887777"
        
        # Check is in DNC
        on_dnc = await DNCRepo.is_phone_on_dnc_list(db, "+9998887777")
        assert on_dnc is True
        
        # Remove
        removed = await DNCRepo.remove_from_dnc_list(db, "+9998887777")
        assert removed is True
        
        logger.info("DNCRepo tests PASSED ✅")

    # 3. Test Audit Log Repo
    logger.info("Testing AuditLogRepo...")
    async with get_async_db_session() as db:
        log = await AuditLogRepo.log_audit_event(
            session=db,
            event_type="TEST_INTEGRATION_EVENT",
            voice_trigger_id="test-trigger-001",
            details={"foo": "bar"}
        )
        assert log.id is not None
        
        logs = await AuditLogRepo.get_audit_logs(db, voice_trigger_id="test-trigger-001")
        assert len(logs) >= 1
        
        logger.info("AuditLogRepo tests PASSED ✅")

    # 4. Test Knowledge Document Repo
    logger.info("Testing KnowledgeDocumentRepo...")
    async with get_async_db_session() as db:
        doc = await KnowledgeDocumentRepo.add_knowledge_document(
            session=db,
            source="test.txt",
            source_tag="test",
            document_type=DocumentType.TXT,
            content_hash="hash123",
            title="Test Doc"
        )
        assert doc.id is not None
        
        # Add Chunks
        chunks = await KnowledgeDocumentRepo.add_knowledge_chunks(
            session=db,
            document_id=doc.id,
            chunks=[{"content": "chunk content info"}]
        )
        assert len(chunks) == 1
        
        # Get with Chunks
        doc_with_chunks = await KnowledgeDocumentRepo.get_knowledge_document_with_chunks(db, doc.id)
        assert len(doc_with_chunks.chunks) == 1
        
        # Delete Doc
        deleted = await KnowledgeDocumentRepo.delete_knowledge_document(db, doc.id)
        assert deleted is True
        
        logger.info("KnowledgeDocumentRepo tests PASSED ✅")

    # 5. Test System Config Repo
    logger.info("Testing SystemConfigRepo...")
    async with get_async_db_session() as db:
        config = await SystemConfigRepo.set_config(
            session=db,
            key="test_setting",
            value="enabled",
            description="Testing"
        )
        assert config.key == "test_setting"
        
        val = await SystemConfigRepo.get_config_value(db, "test_setting")
        assert val == "enabled"
        
        logger.info("SystemConfigRepo tests PASSED ✅")
        
    logger.info("All integration tests completed successfully! 🎉")


if __name__ == "__main__":
    asyncio.run(test_all_repos())
