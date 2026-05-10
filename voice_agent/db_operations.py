"""
Database Operations for Voice Agent
Replaces DynamoDB operations with PostgreSQL/SQLAlchemy
"""

import hashlib
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, List
from uuid import UUID

from sqlalchemy import desc, and_, or_
from sqlalchemy.orm import Session

from voice_agent.models import (
    CallSession, AuditLog, DNCList, KnowledgeDocument, 
    KnowledgeChunk, RAGQuery, SystemConfig,
    CallStatus, Disposition, CallDirection
)
from voice_agent.database import get_db_session

logger = logging.getLogger(__name__)


class VoiceAgentDB:
    """Database operations for the Voice Agent"""
    
    def __init__(self, session: Optional[Session] = None):
        self._session = session
        self._owns_session = session is None
    
    @property
    def session(self) -> Session:
        if self._session is None:
            from voice_agent.database import SessionLocal
            self._session = SessionLocal()
        return self._session
    
    def close(self):
        """Close session if we own it"""
        if self._owns_session and self._session:
            self._session.close()
            self._session = None
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            self.session.rollback()
        else:
            self.session.commit()
        self.close()
        return False
    
    # ============== Call Session Operations ==============
    
    def create_call_session(
        self,
        correlation_id: str,
        direction: CallDirection,
        phone_e164: str,
        contact_name: Optional[str] = None,
        sip_trunk_id: Optional[str] = None,
        call_window_start: Optional[str] = None,
        call_window_end: Optional[str] = None,
        timezone: str = "UTC",
        max_attempts: int = 3,
        attempt_number: int = 1,
        retry_interval_minutes: int = 60,
        timebox_hours: int = 48,
        context: Optional[Dict[str, Any]] = None,
        room_name: Optional[str] = None
    ) -> CallSession:
        """Create a new call session"""
        session = CallSession(
            correlation_id=correlation_id,
            direction=direction,
            phone_e164=phone_e164,
            contact_name=contact_name,
            sip_trunk_id=sip_trunk_id,
            call_window_start=call_window_start,
            call_window_end=call_window_end,
            timezone=timezone,
            max_attempts=max_attempts,
            attempt_number=attempt_number,
            retry_interval_minutes=retry_interval_minutes,
            timebox_hours=timebox_hours,
            context=context or {},
            room_name=room_name,
            status=CallStatus.INITIATED
        )
        self.session.add(session)
        self.session.flush()
        logger.info(f"Created call session: {correlation_id}")
        return session
    
    def get_call_session(self, correlation_id: str) -> Optional[CallSession]:
        """Get call session by correlation ID"""
        return self.session.query(CallSession).filter(
            CallSession.correlation_id == correlation_id
        ).first()

    def get_call_by_correlation_id(self, correlation_id: str) -> Optional[CallSession]:
        """Alias for get_call_session - used by API and agent"""
        return self.get_call_session(correlation_id)

    def get_call_session_by_id(self, session_id: UUID) -> Optional[CallSession]:
        """Get call session by ID"""
        return self.session.query(CallSession).filter(
            CallSession.id == session_id
        ).first()
    
    def update_call_status(
        self,
        correlation_id: str,
        status: CallStatus,
        notes: Optional[str] = None
    ) -> bool:
        """Update call status"""
        session = self.get_call_session(correlation_id)
        if not session:
            logger.warning(f"Call session not found: {correlation_id}")
            return False
        
        session.status = status
        session.last_attempt_at = datetime.now(timezone.utc)
        
        if notes:
            session.notes = notes if not session.notes else f"{session.notes}\n{notes}"
        
        if status == CallStatus.CONNECTED:
            session.was_connected = True
            session.connected_at = datetime.now(timezone.utc)
        
        self.session.flush()
        logger.info(f"Updated call {correlation_id} status to {status.value}")
        return True
    
    def increment_attempt(self, correlation_id: str) -> bool:
        """Increment the attempt counter for a call session"""
        session = self.get_call_session(correlation_id)
        if not session:
            logger.warning(f"Call session not found: {correlation_id}")
            return False
        
        session.attempt_number += 1
        session.last_attempt_at = datetime.now(timezone.utc)
        self.session.flush()
        logger.info(f"Incremented attempt for {correlation_id} to {session.attempt_number}")
        return True
    
    def get_calls_for_retry(
        self,
        limit: int = 10,
        dispositions: Optional[List[Disposition]] = None
    ) -> List[CallSession]:
        """Get calls that are eligible for retry"""
        if dispositions is None:
            dispositions = [
                Disposition.NO_ANSWER,
                Disposition.CALL_FAILED,
                Disposition.NO_RESPONSE
            ]
        
        query = self.session.query(CallSession).filter(
            and_(
                CallSession.disposition.in_([d.value for d in dispositions]),
                CallSession.attempt_number < CallSession.max_attempts,
                CallSession.status == CallStatus.COMPLETED
            )
        ).order_by(desc(CallSession.last_attempt_at))
        
        return query.limit(limit).all()
    
    def complete_call(
        self,
        correlation_id: str,
        disposition: Optional[Disposition] = None,
        transcript: Optional[str] = None,
        recording_url: Optional[str] = None,
        duration_seconds: Optional[int] = None,
        voicemail_left: bool = False,
        was_transferred: bool = False,
        escalation_required: bool = False,
        notes: Optional[str] = None
    ) -> bool:
        """Complete a call with final details"""
        session = self.get_call_session(correlation_id)
        if not session:
            logger.warning(f"Call session not found: {correlation_id}")
            return False
        
        session.status = CallStatus.COMPLETED
        session.disposition = disposition
        session.ended_at = datetime.now(timezone.utc)
        
        if transcript:
            session.transcript = transcript
            session.transcript_hash = hashlib.sha256(transcript.encode()).hexdigest()
        
        if recording_url:
            session.recording_url = recording_url
        
        if duration_seconds:
            session.duration_seconds = duration_seconds
        
        session.voicemail_left = voicemail_left
        session.was_transferred = was_transferred
        session.escalation_required = escalation_required
        
        if notes:
            session.notes = notes if not session.notes else f"{session.notes}\n{notes}"
        
        self.session.flush()
        logger.info(f"Completed call {correlation_id} with disposition {disposition}")
        return True
    
    def get_recent_calls(
        self,
        limit: int = 10,
        offset: int = 0,
        phone_filter: Optional[str] = None,
        status_filter: Optional[CallStatus] = None
    ) -> List[CallSession]:
        """Get recent calls with optional filters"""
        query = self.session.query(CallSession)
        
        if phone_filter:
            query = query.filter(CallSession.phone_e164.contains(phone_filter))
        
        if status_filter:
            query = query.filter(CallSession.status == status_filter)
        
        return query.order_by(desc(CallSession.created_at)).offset(offset).limit(limit).all()
    
    def get_call_stats(self, hours: int = 24) -> Dict[str, Any]:
        """Get call statistics for the last N hours"""
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        total = self.session.query(CallSession).filter(
            CallSession.created_at >= cutoff
        ).count()
        
        connected = self.session.query(CallSession).filter(
            and_(CallSession.created_at >= cutoff, CallSession.was_connected == True)
        ).count()
        
        completed = self.session.query(CallSession).filter(
            and_(CallSession.created_at >= cutoff, CallSession.status == CallStatus.COMPLETED)
        ).count()
        
        failed = self.session.query(CallSession).filter(
            and_(
                CallSession.created_at >= cutoff,
                or_(
                    CallSession.status == CallStatus.FAILED,
                    CallSession.status == CallStatus.NO_ANSWER
                )
            )
        ).count()
        
        escalated = self.session.query(CallSession).filter(
            and_(CallSession.created_at >= cutoff, CallSession.escalation_required == True)
        ).count()
        
        return {
            "total_calls": total,
            "connected_calls": connected,
            "completed_calls": completed,
            "failed_calls": failed,
            "escalated_calls": escalated,
            "period_hours": hours
        }
    
    # ============== Policy Validation ==============
    
    def validate_call_policy(self, correlation_id: str) -> Dict[str, Any]:
        """
        Validate if a call should be made based on policy rules
        Returns dict with validation result and reason
        """
        result = {
            'allowed': True,
            'reason': '',
            'retry_after_minutes': None
        }
        
        session = self.get_call_session(correlation_id)
        if not session:
            # No existing session - first attempt
            return result
        
        # Check max attempts
        if session.attempt_number >= session.max_attempts:
            result['allowed'] = False
            result['reason'] = f"Exceeded max attempts ({session.max_attempts})"
            return result
        
        # Check timebox expiration
        timebox_end = session.first_attempt_at + timedelta(hours=session.timebox_hours)
        if datetime.now(timezone.utc) > timebox_end:
            result['allowed'] = False
            result['reason'] = f"Timebox expired ({session.timebox_hours} hours)"
            return result
        
        # Check retry interval
        time_since_first = datetime.now(timezone.utc) - session.first_attempt_at
        retry_window = timedelta(minutes=session.retry_interval_minutes)
        
        if time_since_first > retry_window:
            minutes_elapsed = int(time_since_first.total_seconds() / 60)
            result['allowed'] = False
            result['reason'] = f"Retry window expired ({minutes_elapsed} minutes since first attempt)"
            return result
        
        return result
    
    def should_retry(self, correlation_id: str) -> bool:
        """Check if call should be retried based on policy"""
        validation = self.validate_call_policy(correlation_id)
        return validation['allowed']
    
    def create_retry_session(self, correlation_id: str) -> Optional[CallSession]:
        """Create a retry session from existing call"""
        original = self.get_call_session(correlation_id)
        if not original:
            return None
        
        if not self.should_retry(correlation_id):
            logger.info(f"Retry not allowed for {correlation_id}")
            return None
        
        # Create new correlation ID for retry
        new_correlation_id = f"{original.correlation_id}_retry_{original.attempt_number + 1}"
        
        retry_session = CallSession(
            correlation_id=new_correlation_id,
            direction=original.direction,
            phone_e164=original.phone_e164,
            contact_name=original.contact_name,
            sip_trunk_id=original.sip_trunk_id,
            call_window_start=original.call_window_start,
            call_window_end=original.call_window_end,
            timezone=original.timezone,
            max_attempts=original.max_attempts,
            attempt_number=original.attempt_number + 1,
            retry_interval_minutes=original.retry_interval_minutes,
            timebox_hours=original.timebox_hours,
            context=original.context,
            status=CallStatus.INITIATED
        )
        
        self.session.add(retry_session)
        self.session.flush()
        
        logger.info(f"Created retry session: {new_correlation_id}")
        return retry_session
    
    # ============== DNC List Operations ==============
    
    def is_phone_on_dnc_list(self, phone_e164: str) -> bool:
        """Check if phone number is on Do Not Call list"""
        entry = self.check_dnc_list(phone_e164)
        return entry is not None
    
    def check_dnc_list(self, phone_e164: str) -> Optional[DNCList]:
        """Check DNC list and return the entry if found"""
        entry = self.session.query(DNCList).filter(
            DNCList.phone_e164 == phone_e164
        ).first()
        
        if entry:
            logger.info(f"Phone {phone_e164} is on DNC list")
        
        return entry
    
    def add_to_dnc_list(
        self,
        phone_e164: str,
        reason: str = "User request",
        source: str = "user_request"
    ) -> DNCList:
        """Add phone number to Do Not Call list and return the entry"""
        entry = DNCList(
            phone_e164=phone_e164,
            reason=reason,
            source=source
        )
        self.session.add(entry)
        self.session.flush()
        
        logger.info(f"Added {phone_e164} to DNC list: {reason}")
        return entry
    
    def remove_from_dnc_list(self, phone_e164: str) -> bool:
        """Remove phone number from DNC list"""
        entry = self.session.query(DNCList).filter(
            DNCList.phone_e164 == phone_e164
        ).first()
        
        if entry:
            self.session.delete(entry)
            self.session.flush()
            logger.info(f"Removed {phone_e164} from DNC list")
            return True
        
        return False
    
    # ============== Audit Log Operations ==============
    
    def log_audit_event(
        self,
        event_type: str,
        correlation_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        call_session_id: Optional[UUID] = None
    ) -> AuditLog:
        """Log an audit event and return the audit log entry"""
        log = AuditLog(
            event_type=event_type,
            correlation_id=correlation_id,
            details=details or {},
            call_session_id=call_session_id
        )
        self.session.add(log)
        self.session.flush()
        
        logger.info(f"Audit event: {event_type} for {correlation_id}")
        return log
    
    def get_audit_logs(
        self,
        correlation_id: Optional[str] = None,
        event_type: Optional[str] = None,
        limit: int = 100
    ) -> List[AuditLog]:
        """Get audit logs with optional filters"""
        query = self.session.query(AuditLog)
        
        if correlation_id:
            query = query.filter(AuditLog.correlation_id == correlation_id)
        
        if event_type:
            query = query.filter(AuditLog.event_type == event_type)
        
        return query.order_by(desc(AuditLog.created_at)).limit(limit).all()
    
    def get_audit_logs_by_correlation(self, correlation_id: str) -> List[AuditLog]:
        """Get audit logs by correlation ID (convenience method)"""
        return self.get_audit_logs(correlation_id=correlation_id)
    
    # ============== RAG Operations ==============
    
    def log_rag_query(
        self,
        query: str,
        results: List[Dict[str, Any]],
        source_tag: Optional[str] = None,
        call_session_id: Optional[UUID] = None
    ) -> RAGQuery:
        """Log a RAG query and its results"""
        top_score = results[0].get('score') if results else None
        
        rag_query = RAGQuery(
            call_session_id=call_session_id,
            query=query,
            source_tag=source_tag,
            results_count=len(results),
            top_score=top_score,
            results=results
        )
        
        self.session.add(rag_query)
        self.session.flush()
        
        return rag_query
    
    def get_rag_queries_by_session(
        self,
        call_session_id: UUID
    ) -> List[RAGQuery]:
        """Get RAG queries for a specific call session"""
        return self.session.query(RAGQuery).filter(
            RAGQuery.call_session_id == call_session_id
        ).order_by(desc(RAGQuery.created_at)).all()
    
    def add_knowledge_document(
        self,
        source: str,
        source_tag: str,
        document_type: Any,
        content_hash: str,
        title: Optional[str] = None,
        metadata: Optional[Dict] = None
    ) -> KnowledgeDocument:
        """Add a knowledge document record"""
        doc = KnowledgeDocument(
            source=source,
            source_tag=source_tag,
            document_type=document_type,
            content_hash=content_hash,
            title=title,
            document_metadata=metadata or {}
        )
        
        self.session.add(doc)
        self.session.flush()
        
        return doc
    
    def get_knowledge_document_by_hash(self, content_hash: str) -> Optional[KnowledgeDocument]:
        """Get document by content hash (for deduplication)"""
        return self.session.query(KnowledgeDocument).filter(
            KnowledgeDocument.content_hash == content_hash
        ).first()
    
    def add_knowledge_chunks(
        self,
        document_id: UUID,
        chunks: List[Dict[str, Any]]
    ) -> List[KnowledgeChunk]:
        """Add chunks for a knowledge document"""
        db_chunks = []
        for i, chunk in enumerate(chunks):
            db_chunk = KnowledgeChunk(
                document_id=document_id,
                content=chunk['content'],
                chunk_index=i,
                vector_id=chunk.get('vector_id'),
                start_index=chunk.get('start_index'),
                end_index=chunk.get('end_index')
            )
            self.session.add(db_chunk)
            db_chunks.append(db_chunk)
        
        self.session.flush()
        return db_chunks
    
    def get_knowledge_document_with_chunks(
        self,
        document_id: UUID
    ) -> Optional[KnowledgeDocument]:
        """Get knowledge document with all chunks loaded"""
        from sqlalchemy.orm import joinedload
        return self.session.query(KnowledgeDocument).options(
            joinedload(KnowledgeDocument.chunks)
        ).filter(KnowledgeDocument.id == document_id).first()
    
    def list_knowledge_documents(
        self,
        source_tag: Optional[str] = None,
        limit: int = 100
    ) -> List[KnowledgeDocument]:
        """List knowledge documents with optional filter"""
        query = self.session.query(KnowledgeDocument)
        
        if source_tag:
            query = query.filter(KnowledgeDocument.source_tag == source_tag)
        
        return query.order_by(desc(KnowledgeDocument.created_at)).limit(limit).all()
    
    def delete_knowledge_document(self, document_id: UUID) -> bool:
        """Delete a knowledge document and its chunks"""
        doc = self.session.query(KnowledgeDocument).filter(
            KnowledgeDocument.id == document_id
        ).first()
        
        if doc:
            self.session.delete(doc)
            self.session.flush()
            logger.info(f"Deleted knowledge document: {document_id}")
            return True
        
        return False
    
    # ============== System Config ==============
    
    def get_config(self, key: str, default: Any = None) -> Optional[SystemConfig]:
        """Get system configuration record"""
        return self.session.query(SystemConfig).filter(
            SystemConfig.key == key
        ).first()
    
    def get_config_value(self, key: str, default: Any = None) -> Any:
        """Get system configuration value"""
        config = self.get_config(key)
        
        if not config:
            return default
        
        return config.value_json if config.value_json else config.value
    
    def set_config(
        self,
        key: str,
        value: Any = None,
        value_json: Any = None,
        description: Optional[str] = None
    ) -> SystemConfig:
        """Set system configuration and return the config record"""
        config = self.session.query(SystemConfig).filter(
            SystemConfig.key == key
        ).first()
        
        if config:
            if value is not None:
                config.value = value
            if value_json is not None:
                config.value_json = value_json
            if description:
                config.description = description
        else:
            config = SystemConfig(
                key=key,
                value=value,
                value_json=value_json,
                description=description
            )
            self.session.add(config)
        
        self.session.flush()
        return config


# Convenience function for quick operations
def get_db() -> VoiceAgentDB:
    """Get a database instance"""
    return VoiceAgentDB()
