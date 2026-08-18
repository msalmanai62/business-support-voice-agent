"""
Database Operations for Voice Agent
Stateless repository pattern with async operations
"""
from dotenv import load_dotenv
load_dotenv()

import hashlib
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, List
from uuid import UUID

from sqlalchemy import desc, or_, select, func, case
from sqlalchemy.ext.asyncio import AsyncSession

from models import (
    CallSession, AuditLog, DNCList, KnowledgeDocument,
    KnowledgeChunk, RAGQuery, SystemConfig,
    CallStatus, CallDirection, CallChannel
)

logger = logging.getLogger(__name__)

# Statuses that represent a specific, already-determined terminal outcome.
# complete_call() will not blindly overwrite these with a generic COMPLETED/
# FAILED status computed at the very end of the call -- e.g. a call correctly
# marked NO_ANSWER after a ring timeout should stay NO_ANSWER, not COMPLETED.
_SPECIFIC_TERMINAL_STATUSES = {
    CallStatus.NO_ANSWER,
    CallStatus.DNC_BLOCKED,
    CallStatus.POLICY_BLOCKED,
}


# ============== Call Session Repository ==============
class CallSessionRepo:
    """Stateless CRUD helpers for Call Sessions (commit handled externally)."""

    @staticmethod
    async def create_call_session(
        session: AsyncSession,
        voice_trigger_id: str,
        direction: CallDirection,
        channel: CallChannel,
        phone_e164: Optional[str] = None,
        contact_name: Optional[str] = None,
        sip_trunk_id: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
        room_name: Optional[str] = None
    ) -> CallSession:
        """Create a new call session."""
        session_obj = CallSession(
            voice_trigger_id=voice_trigger_id,
            direction=direction,
            channel=channel,
            phone_e164=phone_e164,
            contact_name=contact_name,
            sip_trunk_id=sip_trunk_id,
            context=context or {},
            room_name=room_name,
            status=CallStatus.INITIATED
        )
        session.add(session_obj)
        await session.flush()
        logger.info(f"Created call session: {voice_trigger_id} (channel={channel})")
        return session_obj

    @staticmethod
    async def get_call_session(
        session: AsyncSession,
        voice_trigger_id: str
    ) -> Optional[CallSession]:
        """Get call session by correlation ID."""
        stmt = select(CallSession).where(
            CallSession.voice_trigger_id == voice_trigger_id
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_call_by_voice_trigger_id(
        session: AsyncSession,
        voice_trigger_id: str
    ) -> Optional[CallSession]:
        """Alias for get_call_session - used by API and agent."""
        return await CallSessionRepo.get_call_session(session, voice_trigger_id)

    @staticmethod
    async def get_call_session_by_id(
        session: AsyncSession,
        session_id: UUID
    ) -> Optional[CallSession]:
        """Get call session by ID."""
        stmt = select(CallSession).where(CallSession.id == session_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def update_call_status(
        session: AsyncSession,
        voice_trigger_id: str,
        status: CallStatus,
        notes: Optional[str] = None
    ) -> bool:
        """Update call status."""
        session_obj = await CallSessionRepo.get_call_session(session, voice_trigger_id)
        if not session_obj:
            logger.warning(f"Call session not found: {voice_trigger_id}")
            return False

        session_obj.status = status
        session_obj.last_attempt_at = datetime.now(timezone.utc)

        if notes:
            session_obj.notes = notes if not session_obj.notes else f"{session_obj.notes}\n{notes}"

        if status == CallStatus.CONNECTED:
            session_obj.was_connected = True
            session_obj.connected_at = datetime.now(timezone.utc)

        await session.flush()
        logger.info(f"Updated call {voice_trigger_id} status to {status.value}")
        return True

    @staticmethod
    async def update_call_channel(
        session: AsyncSession,
        voice_trigger_id: str,
        channel: CallChannel
    ) -> bool:
        """
        Persist the runtime-detected call channel (phone vs. web). Used when
        the channel could only be determined after connecting to the room
        (inbound calls / web sessions), so it's set separately from creation.
        """
        session_obj = await CallSessionRepo.get_call_session(session, voice_trigger_id)
        if not session_obj:
            logger.warning(f"Call session not found: {voice_trigger_id}")
            return False

        if session_obj.channel != channel:
            logger.info(
                f"Call {voice_trigger_id} channel resolved to {channel.value} "
                f"(was {session_obj.channel.value})"
            )
            session_obj.channel = channel
            await session.flush()

        return True

    @staticmethod
    async def complete_call(
        session: AsyncSession,
        voice_trigger_id: str,
        transcript: Optional[str] = None,
        recording_url: Optional[str] = None,
        duration_seconds: Optional[int] = None,
        was_transferred: bool = False,
        escalation_required: bool = False,
        notes: Optional[str] = None,
        final_status: Optional[CallStatus] = None,
    ) -> bool:
        """
        Complete a call with final details.

        `final_status` lets the caller state the outcome explicitly
        (COMPLETED / FAILED). If the session already carries a more specific
        terminal status (e.g. NO_ANSWER from a ring timeout, DNC_BLOCKED),
        that status is preserved instead of being overwritten with a generic
        FAILED -- but an explicit COMPLETED always wins, since it means the
        call did go through.
        """
        session_obj = await CallSessionRepo.get_call_session(session, voice_trigger_id)
        if not session_obj:
            logger.warning(f"Call session not found: {voice_trigger_id}")
            return False

        resolved_status = final_status if final_status is not None else CallStatus.COMPLETED
        if (
            resolved_status == CallStatus.FAILED
            and session_obj.status in _SPECIFIC_TERMINAL_STATUSES
        ):
            logger.info(
                f"Preserving specific terminal status {session_obj.status.value} "
                f"for call {voice_trigger_id} instead of generic FAILED"
            )
        else:
            session_obj.status = resolved_status

        session_obj.ended_at = datetime.now(timezone.utc)

        if transcript:
            session_obj.transcript = transcript
            session_obj.transcript_hash = hashlib.sha256(transcript.encode()).hexdigest()

        if recording_url:
            session_obj.recording_url = recording_url

        if duration_seconds is not None:
            session_obj.duration_seconds = duration_seconds

        session_obj.was_transferred = was_transferred
        session_obj.escalation_required = escalation_required

        if notes:
            session_obj.notes = notes if not session_obj.notes else f"{session_obj.notes}\n{notes}"

        await session.flush()
        logger.info(f"Completed call {voice_trigger_id} with status {session_obj.status.value}")
        return True

    @staticmethod
    async def get_recent_calls(
        session: AsyncSession,
        limit: int = 10,
        offset: int = 0,
        phone_filter: Optional[str] = None,
        status_filter: Optional[CallStatus] = None,
        channel_filter: Optional[CallChannel] = None,
        direction_filter: Optional[CallDirection] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
    ) -> List[CallSession]:
        """Get recent calls with optional filters."""
        stmt = select(CallSession)

        if phone_filter:
            stmt = stmt.where(CallSession.phone_e164.contains(phone_filter))

        if status_filter:
            stmt = stmt.where(CallSession.status == status_filter)

        if channel_filter:
            stmt = stmt.where(CallSession.channel == channel_filter)

        if direction_filter:
            stmt = stmt.where(CallSession.direction == direction_filter)

        if date_from:
            stmt = stmt.where(CallSession.created_at >= date_from)

        if date_to:
            stmt = stmt.where(CallSession.created_at <= date_to)

        stmt = stmt.order_by(desc(CallSession.created_at)).offset(offset).limit(limit)
        result = await session.execute(stmt)
        return result.scalars().all()

    @staticmethod
    async def get_call_stats(
        session: AsyncSession,
        hours: int = 24
    ) -> Dict[str, Any]:
        """Get call statistics for the last N hours using a single aggregate query."""
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)

        stmt = select(
            func.count(CallSession.id).label('total'),
            func.sum(case((CallSession.was_connected == True, 1), else_=0)).label('connected'),
            func.sum(case((CallSession.status == CallStatus.COMPLETED, 1), else_=0)).label('completed'),
            func.sum(case(
                (or_(CallSession.status == CallStatus.FAILED, CallSession.status == CallStatus.NO_ANSWER), 1),
                else_=0
            )).label('failed'),
            func.sum(case((CallSession.status == CallStatus.DNC_BLOCKED, 1), else_=0)).label('dnc_blocked'),
            func.sum(case((CallSession.escalation_required == True, 1), else_=0)).label('escalated'),
            func.sum(case((CallSession.was_transferred == True, 1), else_=0)).label('transferred'),
            func.sum(case((CallSession.channel == CallChannel.PHONE, 1), else_=0)).label('phone_calls'),
            func.sum(case((CallSession.channel == CallChannel.WEB, 1), else_=0)).label('web_calls'),
        ).where(CallSession.created_at >= cutoff)

        result = await session.execute(stmt)
        stats = result.one()

        return {
            "total_calls": stats.total or 0,
            "connected_calls": stats.connected or 0,
            "completed_calls": stats.completed or 0,
            "failed_calls": stats.failed or 0,
            "dnc_blocked_calls": stats.dnc_blocked or 0,
            "escalated_calls": stats.escalated or 0,
            "transferred_calls": stats.transferred or 0,
            "phone_calls": stats.phone_calls or 0,
            "web_calls": stats.web_calls or 0,
            "period_hours": hours
        }


# ============== DNC List Repository ==============
class DNCRepo:
    """Stateless CRUD helpers for DNC List (commit handled externally)."""

    @staticmethod
    async def is_phone_on_dnc_list(
        session: AsyncSession,
        phone_e164: str
    ) -> bool:
        """Check if phone number is on Do Not Call list."""
        entry = await DNCRepo.check_dnc_list(session, phone_e164)
        return entry is not None

    @staticmethod
    async def check_dnc_list(
        session: AsyncSession,
        phone_e164: str
    ) -> Optional[DNCList]:
        """Check DNC list and return the entry if found."""
        stmt = select(DNCList).where(DNCList.phone_e164 == phone_e164)
        result = await session.execute(stmt)
        entry = result.scalar_one_or_none()

        if entry:
            logger.info(f"Phone {phone_e164} is on DNC list")

        return entry

    @staticmethod
    async def add_to_dnc_list(
        session: AsyncSession,
        phone_e164: str,
        reason: str = "User request",
        source: str = "user_request"
    ) -> DNCList:
        """Add phone number to Do Not Call list and return the entry."""
        entry = DNCList(
            phone_e164=phone_e164,
            reason=reason,
            source=source
        )
        session.add(entry)
        await session.flush()

        logger.info(f"Added {phone_e164} to DNC list: {reason}")
        return entry

    @staticmethod
    async def remove_from_dnc_list(
        session: AsyncSession,
        phone_e164: str
    ) -> bool:
        """Remove phone number from DNC list."""
        stmt = select(DNCList).where(DNCList.phone_e164 == phone_e164)
        result = await session.execute(stmt)
        entry = result.scalar_one_or_none()

        if entry:
            await session.delete(entry)
            await session.flush()
            logger.info(f"Removed {phone_e164} from DNC list")
            return True

        return False


# ============== Audit Log Repository ==============
class AuditLogRepo:
    """
    Stateless CRUD helpers for Audit Logs (commit handled externally).

    This is the primary event-logging mechanism for the voice agent: every
    meaningful call-lifecycle transition (DNC checks, channel detection,
    transfer attempts/outcomes, escalation flags, ring timeouts, completion)
    should be written here so the full history of a call can be reconstructed
    from the database alone.
    """

    @staticmethod
    async def log_audit_event(
        session: AsyncSession,
        event_type: str,
        voice_trigger_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        call_session_id: Optional[UUID] = None
    ) -> AuditLog:
        """Log an audit event and return the audit log entry."""
        log = AuditLog(
            event_type=event_type,
            voice_trigger_id=voice_trigger_id,
            details=details or {},
            call_session_id=call_session_id
        )
        session.add(log)
        await session.flush()

        logger.info(f"Audit event: {event_type} for {voice_trigger_id}")
        return log

    @staticmethod
    async def get_audit_logs(
        session: AsyncSession,
        voice_trigger_id: Optional[str] = None,
        event_type: Optional[str] = None,
        limit: int = 100
    ) -> List[AuditLog]:
        """Get audit logs with optional filters."""
        stmt = select(AuditLog)

        if voice_trigger_id:
            stmt = stmt.where(AuditLog.voice_trigger_id == voice_trigger_id)

        if event_type:
            stmt = stmt.where(AuditLog.event_type == event_type)

        stmt = stmt.order_by(desc(AuditLog.created_at)).limit(limit)
        result = await session.execute(stmt)
        return result.scalars().all()

    @staticmethod
    async def get_audit_logs_by_correlation(
        session: AsyncSession,
        voice_trigger_id: str
    ) -> List[AuditLog]:
        """Get audit logs by correlation ID (convenience method)."""
        return await AuditLogRepo.get_audit_logs(session, voice_trigger_id=voice_trigger_id)


# ============== RAG Query Repository ==============
class RAGQueryRepo:
    """Stateless CRUD helpers for RAG Queries (commit handled externally)."""

    @staticmethod
    async def log_rag_query(
        session: AsyncSession,
        query: str,
        results: List[Dict[str, Any]],
        source_tag: Optional[str] = None,
        call_session_id: Optional[UUID] = None
    ) -> RAGQuery:
        """Log a RAG query and its results."""
        top_score = results[0].get('score') if results else None

        rag_query = RAGQuery(
            call_session_id=call_session_id,
            query=query,
            source_tag=source_tag,
            results_count=len(results),
            top_score=top_score,
            results=results
        )

        session.add(rag_query)
        await session.flush()

        return rag_query

    @staticmethod
    async def get_rag_queries_by_session(
        session: AsyncSession,
        call_session_id: UUID
    ) -> List[RAGQuery]:
        """Get RAG queries for a specific call session."""
        stmt = select(RAGQuery).where(
            RAGQuery.call_session_id == call_session_id
        ).order_by(desc(RAGQuery.created_at))
        result = await session.execute(stmt)
        return result.scalars().all()


# ============== Knowledge Document Repository ==============
class KnowledgeDocumentRepo:
    """Stateless CRUD helpers for Knowledge Documents (commit handled externally)."""

    @staticmethod
    async def add_knowledge_document(
        session: AsyncSession,
        source: str,
        source_tag: str,
        document_type: Any,
        content_hash: str,
        title: Optional[str] = None,
        metadata: Optional[Dict] = None
    ) -> KnowledgeDocument:
        """Add a knowledge document record."""
        doc = KnowledgeDocument(
            source=source,
            source_tag=source_tag,
            document_type=document_type,
            content_hash=content_hash,
            title=title,
            document_metadata=metadata or {}
        )

        session.add(doc)
        await session.flush()

        return doc

    @staticmethod
    async def get_knowledge_document_by_hash(
        session: AsyncSession,
        content_hash: str
    ) -> Optional[KnowledgeDocument]:
        """Get document by content hash (for deduplication)."""
        stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.content_hash == content_hash
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def add_knowledge_chunks(
        session: AsyncSession,
        document_id: UUID,
        chunks: List[Dict[str, Any]]
    ) -> List[KnowledgeChunk]:
        """Add chunks for a knowledge document using bulk operation."""
        db_chunks = [
            KnowledgeChunk(
                document_id=document_id,
                content=chunk['content'],
                chunk_index=i,
                vector_id=chunk.get('vector_id'),
                start_index=chunk.get('start_index'),
                end_index=chunk.get('end_index')
            )
            for i, chunk in enumerate(chunks)
        ]

        session.add_all(db_chunks)
        await session.flush()
        return db_chunks

    @staticmethod
    async def get_knowledge_document_with_chunks(
        session: AsyncSession,
        document_id: UUID
    ) -> Optional[KnowledgeDocument]:
        """Get knowledge document with all chunks loaded."""
        from sqlalchemy.orm import selectinload
        stmt = select(KnowledgeDocument).options(
            selectinload(KnowledgeDocument.chunks)
        ).where(KnowledgeDocument.id == document_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def list_knowledge_documents(
        session: AsyncSession,
        source_tag: Optional[str] = None,
        limit: int = 100
    ) -> List[KnowledgeDocument]:
        """List knowledge documents with optional filter."""
        stmt = select(KnowledgeDocument)

        if source_tag:
            stmt = stmt.where(KnowledgeDocument.source_tag == source_tag)

        stmt = stmt.order_by(desc(KnowledgeDocument.created_at)).limit(limit)
        result = await session.execute(stmt)
        return result.scalars().all()

    @staticmethod
    async def delete_knowledge_document(
        session: AsyncSession,
        document_id: UUID
    ) -> bool:
        """Delete a knowledge document and its chunks."""
        stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id
        )
        result = await session.execute(stmt)
        doc = result.scalar_one_or_none()

        if doc:
            await session.delete(doc)
            await session.flush()
            logger.info(f"Deleted knowledge document: {document_id}")
            return True

        return False


# ============== System Config Repository ==============
class SystemConfigRepo:
    """Stateless CRUD helpers for System Config (commit handled externally)."""

    @staticmethod
    async def get_config(
        session: AsyncSession,
        key: str,
        default: Any = None
    ) -> Optional[SystemConfig]:
        """Get system configuration record."""
        stmt = select(SystemConfig).where(SystemConfig.key == key)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_config_value(
        session: AsyncSession,
        key: str,
        default: Any = None
    ) -> Any:
        """Get system configuration value."""
        config = await SystemConfigRepo.get_config(session, key)

        if not config:
            return default

        return config.value_json if config.value_json else config.value

    @staticmethod
    async def set_config(
        session: AsyncSession,
        key: str,
        value: Any = None,
        value_json: Any = None,
        description: Optional[str] = None
    ) -> SystemConfig:
        """Set system configuration and return the config record."""
        stmt = select(SystemConfig).where(SystemConfig.key == key)
        result = await session.execute(stmt)
        config = result.scalar_one_or_none()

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
            session.add(config)

        await session.flush()
        return config