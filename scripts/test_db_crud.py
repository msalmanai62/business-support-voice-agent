#!/usr/bin/env python3
"""
Database CRUD Test Script
Tests all database operations to validate models and catch SQL errors
before running the voice agent.
"""

import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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

# Import all models and DB operations
from voice_agent.models import (
    CallDirection, CallStatus, Disposition, DocumentType
)
from voice_agent.db_operations import VoiceAgentDB


# ==============================================================================
# TEST RESULTS TRACKER
# ==============================================================================

class TestResults:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.errors = []
    
    def add_pass(self, test_name: str):
        self.passed += 1
        logger.info(f"✅ PASS: {test_name}")
    
    def add_fail(self, test_name: str, error: str):
        self.failed += 1
        self.errors.append((test_name, error))
        logger.error(f"❌ FAIL: {test_name} - {error}")
    
    def summary(self):
        total = self.passed + self.failed
        logger.info("\n" + "=" * 60)
        logger.info("TEST SUMMARY")
        logger.info("=" * 60)
        logger.info(f"Total Tests: {total}")
        logger.info(f"Passed: {self.passed}")
        logger.info(f"Failed: {self.failed}")
        
        if self.errors:
            logger.info("\nErrors:")
            for test_name, error in self.errors:
                logger.info(f"  - {test_name}: {error}")
        
        logger.info("=" * 60)
        return self.failed == 0


results = TestResults()


# ==============================================================================
# CALL SESSION TESTS
# ==============================================================================

def test_create_call_session():
    """Test creating a call session with all required fields"""
    try:
        with VoiceAgentDB() as db:
            session = db.create_call_session(
                correlation_id="test-correlation-001",
                direction=CallDirection.OUTBOUND,
                phone_e164="+1234567890",
                contact_name="Test User",
                sip_trunk_id="ST_test123",
                context={"test": True, "org_name": "Test Org"},
                room_name="test-room-001"
            )
            
            assert session.id is not None, "Session ID should be generated"
            assert session.correlation_id == "test-correlation-001"
            assert session.direction == CallDirection.OUTBOUND
            assert session.status == CallStatus.INITIATED
            
            return session.id, session.correlation_id
    except Exception as e:
        raise Exception(f"Failed to create call session: {e}")


def test_get_call_session(correlation_id: str):
    """Test retrieving a call session by correlation_id"""
    try:
        with VoiceAgentDB() as db:
            session = db.get_call_session(correlation_id)
            assert session is not None, f"Session not found: {correlation_id}"
            assert session.correlation_id == correlation_id
            return session
    except Exception as e:
        raise Exception(f"Failed to get call session: {e}")


def test_update_call_status(correlation_id: str):
    """Test updating call status"""
    try:
        with VoiceAgentDB() as db:
            result = db.update_call_status(
                correlation_id=correlation_id,
                status=CallStatus.CONNECTED,
                notes="Test status update"
            )
            assert result is True, "Update should return True"
            
            # Verify update
            session = db.get_call_session(correlation_id)
            assert session.status == CallStatus.CONNECTED
            assert session.notes == "Test status update"
    except Exception as e:
        raise Exception(f"Failed to update call status: {e}")


def test_complete_call(correlation_id: str):
    """Test completing a call with all fields"""
    try:
        with VoiceAgentDB() as db:
            result = db.complete_call(
                correlation_id=correlation_id,
                disposition=Disposition.RESOLVED,
                transcript="Test transcript content",
                recording_url="https://example.com/recording.mp3",
                duration_seconds=120,
                voicemail_left=False,
                was_transferred=False,
                escalation_required=False,
                notes="Test completion"
            )
            assert result is True, "Complete call should return True"
            
            # Verify completion
            session = db.get_call_session(correlation_id)
            assert session.status == CallStatus.COMPLETED
            assert session.disposition == Disposition.RESOLVED
            assert session.transcript == "Test transcript content"
            assert session.transcript_hash is not None, "transcript_hash should be auto-generated"
            assert session.duration_seconds == 120
    except Exception as e:
        raise Exception(f"Failed to complete call: {e}")


def test_get_calls_for_retry():
    """Test getting calls eligible for retry"""
    try:
        with VoiceAgentDB() as db:
            calls = db.get_calls_for_retry(limit=10)
            # Should return a list (may be empty if no eligible calls)
            assert isinstance(calls, list), "Should return a list"
    except Exception as e:
        raise Exception(f"Failed to get calls for retry: {e}")


def test_increment_attempt(correlation_id: str):
    """Test incrementing attempt counter"""
    try:
        with VoiceAgentDB() as db:
            session = db.get_call_session(correlation_id)
            original_attempt = session.attempt_number
            
            result = db.increment_attempt(correlation_id)
            assert result is True, "Increment attempt should return True"
            
            # Verify increment
            session = db.get_call_session(correlation_id)
            assert session.attempt_number == original_attempt + 1
    except Exception as e:
        raise Exception(f"Failed to increment attempt: {e}")


# ==============================================================================
# AUDIT LOG TESTS
# ==============================================================================

def test_log_audit_event():
    """Test creating audit log entry"""
    try:
        with VoiceAgentDB() as db:
            audit = db.log_audit_event(
                event_type="TEST_EVENT",
                correlation_id="test-correlation-001",
                details={"test_key": "test_value", "number": 123}
            )
            assert audit.id is not None, "Audit log ID should be generated"
            assert audit.event_type == "TEST_EVENT"
            assert audit.correlation_id == "test-correlation-001"
            assert audit.details["test_key"] == "test_value"
    except Exception as e:
        raise Exception(f"Failed to log audit event: {e}")


def test_get_audit_logs_by_correlation(correlation_id: str):
    """Test retrieving audit logs by correlation_id"""
    try:
        with VoiceAgentDB() as db:
            logs = db.get_audit_logs_by_correlation(correlation_id)
            assert isinstance(logs, list), "Should return a list"
            # Should have at least the test event we just created
            assert len(logs) > 0, "Should have at least one audit log"
    except Exception as e:
        raise Exception(f"Failed to get audit logs: {e}")


# ==============================================================================
# DNC LIST TESTS
# ==============================================================================

def test_add_to_dnc_list():
    """Test adding phone number to DNC list"""
    try:
        with VoiceAgentDB() as db:
            dnc = db.add_to_dnc_list(
                phone_e164="+9998887777",
                reason="Customer request",
                source="test_script"
            )
            assert dnc.id is not None, "DNC entry ID should be generated"
            assert dnc.phone_e164 == "+9998887777"
            assert dnc.reason == "Customer request"
    except Exception as e:
        raise Exception(f"Failed to add to DNC list: {e}")


def test_check_dnc_list():
    """Test checking if phone is on DNC list"""
    try:
        with VoiceAgentDB() as db:
            # Should find the number we just added
            entry = db.check_dnc_list("+9998887777")
            assert entry is not None, "Should find DNC entry"
            assert entry.phone_e164 == "+9998887777"
            
            # Should not find a number not in DNC
            not_found = db.check_dnc_list("+1112223333")
            assert not_found is None, "Should not find non-existent entry"
    except Exception as e:
        raise Exception(f"Failed to check DNC list: {e}")


# ==============================================================================
# KNOWLEDGE DOCUMENT TESTS
# ==============================================================================

def test_add_knowledge_document():
    """Test adding a knowledge document"""
    try:
        with VoiceAgentDB() as db:
            doc = db.add_knowledge_document(
                source="test_document.txt",
                source_tag="test_docs",
                document_type=DocumentType.TXT,
                content_hash="testhash123456789",
                title="Test Document",
                metadata={"author": "Test", "category": "Testing"}
            )
            assert doc.id is not None, "Document ID should be generated"
            assert doc.source == "test_document.txt"
            assert doc.source_tag == "test_docs"
            assert doc.document_type == DocumentType.TXT
            return doc.id
    except Exception as e:
        raise Exception(f"Failed to add knowledge document: {e}")


def test_get_knowledge_document_by_hash():
    """Test retrieving document by content hash"""
    try:
        with VoiceAgentDB() as db:
            doc = db.get_knowledge_document_by_hash("testhash123456789")
            assert doc is not None, "Should find document by hash"
            assert doc.content_hash == "testhash123456789"
    except Exception as e:
        raise Exception(f"Failed to get document by hash: {e}")


def test_add_knowledge_chunks(document_id: UUID):
    """Test adding chunks to a knowledge document"""
    try:
        with VoiceAgentDB() as db:
            chunks = [
                {
                    'content': 'This is chunk 1 content',
                    'vector_id': 'vec_001',
                    'start_index': 0,
                    'end_index': 100
                },
                {
                    'content': 'This is chunk 2 content',
                    'vector_id': 'vec_002',
                    'start_index': 101,
                    'end_index': 200
                }
            ]
            
            db_chunks = db.add_knowledge_chunks(document_id, chunks)
            assert len(db_chunks) == 2, "Should create 2 chunks"
            assert db_chunks[0].content == "This is chunk 1 content"
            assert db_chunks[1].chunk_index == 1
    except Exception as e:
        raise Exception(f"Failed to add knowledge chunks: {e}")


def test_get_knowledge_document_with_chunks(document_id: UUID):
    """Test retrieving document with chunks"""
    try:
        with VoiceAgentDB() as db:
            doc = db.get_knowledge_document_with_chunks(document_id)
            assert doc is not None, "Should find document"
            assert hasattr(doc, 'chunks'), "Document should have chunks relationship"
            assert len(doc.chunks) == 2, "Should have 2 chunks"
    except Exception as e:
        raise Exception(f"Failed to get document with chunks: {e}")


def test_list_knowledge_documents():
    """Test listing knowledge documents"""
    try:
        with VoiceAgentDB() as db:
            docs = db.list_knowledge_documents(source_tag="test_docs")
            assert isinstance(docs, list), "Should return a list"
            assert len(docs) > 0, "Should have at least our test document"
    except Exception as e:
        raise Exception(f"Failed to list knowledge documents: {e}")


def test_delete_knowledge_document(document_id: UUID):
    """Test deleting a knowledge document"""
    try:
        with VoiceAgentDB() as db:
            result = db.delete_knowledge_document(document_id)
            assert result is True, "Delete should return True"
            
            # Verify deletion
            doc = db.get_knowledge_document_with_chunks(document_id)
            assert doc is None, "Document should be deleted"
    except Exception as e:
        raise Exception(f"Failed to delete knowledge document: {e}")


# ==============================================================================
# RAG QUERY TESTS
# ==============================================================================

def test_log_rag_query():
    """Test logging a RAG query"""
    try:
        with VoiceAgentDB() as db:
            # First create a call session for foreign key
            session = db.create_call_session(
                correlation_id="test-rag-correlation",
                direction=CallDirection.INBOUND,
                phone_e164="+1112223333",
                room_name="test-rag-room"
            )
            
            results = [
                {
                    "content": "Test result 1",
                    "source": "doc1.txt",
                    "score": 0.85,
                    "metadata": {"chunk": 1}
                },
                {
                    "content": "Test result 2",
                    "source": "doc2.txt",
                    "score": 0.75,
                    "metadata": {"chunk": 2}
                }
            ]
            
            rag_query = db.log_rag_query(
                query="What is testing?",
                results=results,
                source_tag="test_docs",
                call_session_id=session.id
            )
            
            assert rag_query.id is not None, "RAG query ID should be generated"
            assert rag_query.query == "What is testing?"
            assert rag_query.results_count == 2
            assert rag_query.top_score == 0.85
    except Exception as e:
        raise Exception(f"Failed to log RAG query: {e}")


def test_get_rag_queries_by_session():
    """Test retrieving RAG queries by call session"""
    try:
        with VoiceAgentDB() as db:
            # Get the session we just created
            session = db.get_call_session("test-rag-correlation")
            queries = db.get_rag_queries_by_session(session.id)
            assert isinstance(queries, list), "Should return a list"
            assert len(queries) > 0, "Should have at least one query"
    except Exception as e:
        raise Exception(f"Failed to get RAG queries by session: {e}")


# ==============================================================================
# SYSTEM CONFIG TESTS
# ==============================================================================

def test_set_config():
    """Test setting system configuration"""
    try:
        with VoiceAgentDB() as db:
            config = db.set_config(
                key="test_config_key",
                value="test_value",
                value_json={"nested": "data", "number": 42},
                description="Test configuration entry"
            )
            assert config.id is not None, "Config ID should be generated"
            assert config.key == "test_config_key"
            assert config.value == "test_value"
    except Exception as e:
        raise Exception(f"Failed to set config: {e}")


def test_get_config():
    """Test retrieving system configuration"""
    try:
        with VoiceAgentDB() as db:
            config = db.get_config("test_config_key")
            assert config is not None, "Should find config"
            assert config.key == "test_config_key"
            
            # Test non-existent key
            not_found = db.get_config("non_existent_key")
            assert not_found is None, "Should not find non-existent key"
    except Exception as e:
        raise Exception(f"Failed to get config: {e}")


def test_get_config_value():
    """Test getting just the config value"""
    try:
        with VoiceAgentDB() as db:
            # Returns value_json when it exists (takes precedence over simple value)
            value = db.get_config_value("test_config_key")
            assert value == {"nested": "data", "number": 42}, f"Should return value_json, got: {value}"
            
            # Test default value for non-existent key
            default = db.get_config_value("non_existent", default="default_val")
            assert default == "default_val", "Should return default value"
    except Exception as e:
        raise Exception(f"Failed to get config value: {e}")


# ==============================================================================
# ENUM VALIDATION TESTS
# ==============================================================================

def test_call_direction_enum():
    """Test CallDirection enum values"""
    try:
        assert CallDirection.INBOUND.value == "inbound"
        assert CallDirection.OUTBOUND.value == "outbound"
        
        # Test that we can use in SQL
        with VoiceAgentDB() as db:
            session = db.create_call_session(
                correlation_id="test-enum-inbound",
                direction=CallDirection.INBOUND,
                phone_e164="+1234567899"
            )
            assert session.direction.value == "inbound"
    except Exception as e:
        raise Exception(f"CallDirection enum test failed: {e}")


def test_call_status_enum():
    """Test CallStatus enum values"""
    try:
        # Test all statuses work
        for status in [CallStatus.INITIATED, CallStatus.CONNECTED, CallStatus.COMPLETED,
                       CallStatus.FAILED, CallStatus.NO_ANSWER]:
            assert isinstance(status.value, str), f"Status {status} should have string value"
    except Exception as e:
        raise Exception(f"CallStatus enum test failed: {e}")


def test_disposition_enum():
    """Test Disposition enum values"""
    try:
        dispositions = [
            Disposition.RESOLVED,
            Disposition.TRANSFERRED_TO_HUMAN,
            Disposition.ESCALATION_REQUIRED,
            Disposition.VOICEMAIL_LEFT,
            Disposition.CALL_FAILED
        ]
        
        for disp in dispositions:
            assert isinstance(disp.value, str), f"Disposition {disp} should have string value"
            
        # Test using in database
        with VoiceAgentDB() as db:
            session = db.create_call_session(
                correlation_id="test-disp-enum",
                direction=CallDirection.INBOUND,
                phone_e164="+9876543210"
            )
            db.complete_call(
                correlation_id="test-disp-enum",
                disposition=Disposition.ESCALATION_REQUIRED
            )
            
            updated = db.get_call_session("test-disp-enum")
            assert updated.disposition == Disposition.ESCALATION_REQUIRED
    except Exception as e:
        raise Exception(f"Disposition enum test failed: {e}")


def test_document_type_enum():
    """Test DocumentType enum values - critical for RAG"""
    try:
        assert DocumentType.PDF.value == "pdf"
        assert DocumentType.TXT.value == "txt"
        assert DocumentType.DOCX.value == "docx"
        assert DocumentType.MARKDOWN.value == "markdown"
        
        # Test in database
        with VoiceAgentDB() as db:
            doc = db.add_knowledge_document(
                source="enum_test.txt",
                source_tag="enum_test",
                document_type=DocumentType.TXT,
                content_hash="enumtest123",
                title="Enum Test"
            )
            assert doc.document_type.value == "txt"
            
            # Cleanup
            db.delete_knowledge_document(doc.id)
    except Exception as e:
        raise Exception(f"DocumentType enum test failed: {e}")


# ==============================================================================
# MAIN TEST RUNNER
# ==============================================================================

def run_all_tests():
    """Run all CRUD tests"""
    logger.info("=" * 60)
    logger.info("STARTING DATABASE CRUD TESTS")
    logger.info("=" * 60)
    
    # Track IDs for cleanup
    test_session_id = None
    test_correlation_id = None
    test_doc_id = None
    
    try:
        # ========== CALL SESSION TESTS ==========
        logger.info("\n--- Call Session Tests ---")
        
        try:
            session_id, correlation_id = test_create_call_session()
            test_session_id = session_id
            test_correlation_id = correlation_id
            results.add_pass("test_create_call_session")
        except Exception as e:
            results.add_fail("test_create_call_session", str(e))
            correlation_id = None
        
        if correlation_id:
            try:
                test_get_call_session(correlation_id)
                results.add_pass("test_get_call_session")
            except Exception as e:
                results.add_fail("test_get_call_session", str(e))
            
            try:
                test_update_call_status(correlation_id)
                results.add_pass("test_update_call_status")
            except Exception as e:
                results.add_fail("test_update_call_status", str(e))
            
            try:
                test_increment_attempt(correlation_id)
                results.add_pass("test_increment_attempt")
            except Exception as e:
                results.add_fail("test_increment_attempt", str(e))
            
            try:
                test_complete_call(correlation_id)
                results.add_pass("test_complete_call")
            except Exception as e:
                results.add_fail("test_complete_call", str(e))
        
        try:
            test_get_calls_for_retry()
            results.add_pass("test_get_calls_for_retry")
        except Exception as e:
            results.add_fail("test_get_calls_for_retry", str(e))
        
        # ========== AUDIT LOG TESTS ==========
        logger.info("\n--- Audit Log Tests ---")
        
        try:
            test_log_audit_event()
            results.add_pass("test_log_audit_event")
        except Exception as e:
            results.add_fail("test_log_audit_event", str(e))
        
        if correlation_id:
            try:
                test_get_audit_logs_by_correlation(correlation_id)
                results.add_pass("test_get_audit_logs_by_correlation")
            except Exception as e:
                results.add_fail("test_get_audit_logs_by_correlation", str(e))
        
        # ========== DNC LIST TESTS ==========
        logger.info("\n--- DNC List Tests ---")
        
        try:
            test_add_to_dnc_list()
            results.add_pass("test_add_to_dnc_list")
        except Exception as e:
            results.add_fail("test_add_to_dnc_list", str(e))
        
        try:
            test_check_dnc_list()
            results.add_pass("test_check_dnc_list")
        except Exception as e:
            results.add_fail("test_check_dnc_list", str(e))
        
        # ========== KNOWLEDGE DOCUMENT TESTS ==========
        logger.info("\n--- Knowledge Document Tests ---")
        
        try:
            doc_id = test_add_knowledge_document()
            test_doc_id = doc_id
            results.add_pass("test_add_knowledge_document")
        except Exception as e:
            results.add_fail("test_add_knowledge_document", str(e))
            doc_id = None
        
        if doc_id:
            try:
                test_get_knowledge_document_by_hash()
                results.add_pass("test_get_knowledge_document_by_hash")
            except Exception as e:
                results.add_fail("test_get_knowledge_document_by_hash", str(e))
            
            try:
                test_add_knowledge_chunks(doc_id)
                results.add_pass("test_add_knowledge_chunks")
            except Exception as e:
                results.add_fail("test_add_knowledge_chunks", str(e))
            
            try:
                test_get_knowledge_document_with_chunks(doc_id)
                results.add_pass("test_get_knowledge_document_with_chunks")
            except Exception as e:
                results.add_fail("test_get_knowledge_document_with_chunks", str(e))
            
            try:
                test_list_knowledge_documents()
                results.add_pass("test_list_knowledge_documents")
            except Exception as e:
                results.add_fail("test_list_knowledge_documents", str(e))
            
            try:
                test_delete_knowledge_document(doc_id)
                results.add_pass("test_delete_knowledge_document")
                test_doc_id = None  # Already deleted
            except Exception as e:
                results.add_fail("test_delete_knowledge_document", str(e))
        
        # ========== RAG QUERY TESTS ==========
        logger.info("\n--- RAG Query Tests ---")
        
        try:
            test_log_rag_query()
            results.add_pass("test_log_rag_query")
        except Exception as e:
            results.add_fail("test_log_rag_query", str(e))
        
        try:
            test_get_rag_queries_by_session()
            results.add_pass("test_get_rag_queries_by_session")
        except Exception as e:
            results.add_fail("test_get_rag_queries_by_session", str(e))
        
        # ========== SYSTEM CONFIG TESTS ==========
        logger.info("\n--- System Config Tests ---")
        
        try:
            test_set_config()
            results.add_pass("test_set_config")
        except Exception as e:
            results.add_fail("test_set_config", str(e))
        
        try:
            test_get_config()
            results.add_pass("test_get_config")
        except Exception as e:
            results.add_fail("test_get_config", str(e))
        
        try:
            test_get_config_value()
            results.add_pass("test_get_config_value")
        except Exception as e:
            results.add_fail("test_get_config_value", str(e))
        
        # ========== ENUM VALIDATION TESTS ==========
        logger.info("\n--- Enum Validation Tests ---")
        
        try:
            test_call_direction_enum()
            results.add_pass("test_call_direction_enum")
        except Exception as e:
            results.add_fail("test_call_direction_enum", str(e))
        
        try:
            test_call_status_enum()
            results.add_pass("test_call_status_enum")
        except Exception as e:
            results.add_fail("test_call_status_enum", str(e))
        
        try:
            test_disposition_enum()
            results.add_pass("test_disposition_enum")
        except Exception as e:
            results.add_fail("test_disposition_enum", str(e))
        
        try:
            test_document_type_enum()
            results.add_pass("test_document_type_enum")
        except Exception as e:
            results.add_fail("test_document_type_enum", str(e))
        
    except Exception as e:
        logger.error(f"Unexpected error during tests: {e}")
    
    finally:
        # Cleanup test data
        logger.info("\n--- Cleaning up test data ---")
        try:
            with VoiceAgentDB() as db:
                # Delete test call sessions
                for corr_id in ["test-correlation-001", "test-disp-enum", "test-enum-inbound", "test-rag-correlation"]:
                    try:
                        session = db.get_call_session(corr_id)
                        if session:
                            db.session.delete(session)
                    except:
                        pass
                
                # Delete test DNC entry
                try:
                    dnc = db.check_dnc_list("+9998887777")
                    if dnc:
                        db.session.delete(dnc)
                except:
                    pass
                
                # Delete test config
                try:
                    config = db.get_config("test_config_key")
                    if config:
                        db.session.delete(config)
                except:
                    pass
                
                db.session.commit()
                logger.info("Cleanup completed")
        except Exception as e:
            logger.warning(f"Cleanup error (non-critical): {e}")
    
    # Print summary
    all_passed = results.summary()
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    exit_code = run_all_tests()
    sys.exit(exit_code)
