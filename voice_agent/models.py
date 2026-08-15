"""
SQLAlchemy Data Models for Business Support Voice Agent
PostgreSQL-backed, async-first.
"""

import uuid
from datetime import datetime, timezone, time, date
from enum import Enum as PyEnum
from typing import Optional, Dict, Any

from sqlalchemy import (
    Column, String, Integer, Boolean, DateTime, Text,
    ForeignKey, JSON, Index, Float, Enum as SQLEnum, UniqueConstraint, Time, Date
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class CallDirection(PyEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class CallChannel(PyEnum):
    """
    Distinguishes *how* the caller reached the agent. This is independent of
    CallDirection: a web session is effectively always "inbound" (the browser
    user initiates it), while telephony calls can be inbound (dialed in) or
    outbound (we dialed out).

    The authoritative value is determined at runtime by inspecting the
    LiveKit room's participant kind (SIP vs. standard) rather than trusted
    blindly from dispatch metadata, since metadata can be missing or wrong.
    See voice_agent.transfer.detect_call_channel.
    """
    PHONE = "phone"   # PSTN/SIP telephony call
    WEB = "web"       # Browser/WebRTC voice widget session


class CallStatus(PyEnum):
    INITIATED = "initiated"
    RINGING = "ringing"
    CONNECTED = "connected"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    NO_ANSWER = "no_answer"
    BUSY = "busy"
    TRANSFERRED = "transferred"
    ESCALATED = "escalated"
    DNC_BLOCKED = "dnc_blocked"
    POLICY_BLOCKED = "policy_blocked"


class DocumentType(PyEnum):
    PDF = "pdf"
    TXT = "txt"
    DOCX = "docx"
    MARKDOWN = "markdown"


class CallSession(Base):
    """Main call session record."""
    __tablename__ = "call_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    voice_trigger_id = Column(String(255), unique=True, nullable=False, index=True)

    # Call metadata
    direction = Column(SQLEnum(CallDirection, values_callable=lambda e: [m.value for m in e]), nullable=True)  # Nullable for web calls
    channel = Column(
        SQLEnum(CallChannel, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=CallChannel.PHONE,
    )
    status = Column(SQLEnum(CallStatus, values_callable=lambda e: [m.value for m in e]), default=CallStatus.INITIATED)

    # Contact information. phone_e164 is nullable because web/browser sessions
    # have no phone number attached.
    phone_e164 = Column(String(50), nullable=True, index=True)
    contact_name = Column(String(255), nullable=True)

    # SIP trunk configuration (telephony only; unused for web sessions)
    sip_trunk_id = Column(String(255), nullable=True)
    room_name = Column(String(255), nullable=True)

    # Timestamps
    first_attempt_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    last_attempt_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    connected_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)

    # Call metrics
    duration_seconds = Column(Integer, nullable=True)
    was_connected = Column(Boolean, default=False)
    was_transferred = Column(Boolean, default=False)
    escalation_required = Column(Boolean, default=False)

    # Content storage
    transcript = Column(Text, nullable=True)
    transcript_hash = Column(String(64), nullable=True)
    recording_url = Column(String(1024), nullable=True)

    # Context and metadata
    context = Column(JSON, default=dict)
    notes = Column(Text, nullable=True)

    # Audit
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    audit_logs = relationship("AuditLog", back_populates="call_session", cascade="all, delete-orphan")
    rag_queries = relationship("RAGQuery", back_populates="call_session")

    __table_args__ = (
        Index('idx_call_sessions_phone_status', 'phone_e164', 'status'),
        Index('idx_call_sessions_created_at', 'created_at'),
        Index('idx_call_sessions_channel', 'channel'),
    )


class AuditLog(Base):
    """Audit log for all system events. This is the single source of truth
    for call-lifecycle events (DNC checks, transfers, escalations, ring
    timeouts, completions, etc.) so behavior can be reconstructed after the
    fact without relying on log files."""
    __tablename__ = "audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_session_id = Column(UUID(as_uuid=True), ForeignKey("call_sessions.id"), nullable=True)

    event_type = Column(String(100), nullable=False, index=True)
    voice_trigger_id = Column(String(255), nullable=True, index=True)

    details = Column(JSON, default=dict)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    call_session = relationship("CallSession", back_populates="audit_logs")

    __table_args__ = (
        Index('idx_audit_logs_event_type_created', 'event_type', 'created_at'),
    )


class DNCList(Base):
    """Do Not Call list."""
    __tablename__ = "dnc_list"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    phone_e164 = Column(String(50), unique=True, nullable=False, index=True)
    reason = Column(String(255), nullable=True)
    source = Column(String(100), nullable=True)  # 'user_request', 'wrong_number', 'system'

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        Index('idx_dnc_phone', 'phone_e164'),
    )


class KnowledgeDocument(Base):
    """Documents stored in the knowledge base."""
    __tablename__ = "knowledge_documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source = Column(String(1024), nullable=False)  # File path or URL
    source_tag = Column(String(255), nullable=False, index=True)  # e.g., 'support_docs', 'faq'
    document_type = Column(SQLEnum(DocumentType, values_callable=lambda e: [m.value for m in e]), nullable=False)

    content_hash = Column(String(64), nullable=True)

    title = Column(String(1024), nullable=True)
    document_metadata = Column(JSON, default=dict)

    vector_namespace = Column(String(255), nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    chunks = relationship("KnowledgeChunk", back_populates="document", cascade="all, delete-orphan")

    __table_args__ = (
        Index('idx_knowledge_source_tag', 'source_tag'),
        Index('idx_knowledge_content_hash', 'content_hash'),
    )


class KnowledgeChunk(Base):
    """Individual chunks of knowledge documents."""
    __tablename__ = "knowledge_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_documents.id"), nullable=False)

    content = Column(Text, nullable=False)
    chunk_index = Column(Integer, nullable=False)

    vector_id = Column(String(255), nullable=True)

    start_index = Column(Integer, nullable=True)
    end_index = Column(Integer, nullable=True)

    document = relationship("KnowledgeDocument", back_populates="chunks")

    __table_args__ = (
        UniqueConstraint('document_id', 'chunk_index', name='uq_document_chunk'),
    )


class RAGQuery(Base):
    """Log of RAG queries made during calls."""
    __tablename__ = "rag_queries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_session_id = Column(UUID(as_uuid=True), ForeignKey("call_sessions.id"), nullable=True)

    query = Column(Text, nullable=False)
    source_tag = Column(String(255), nullable=True)

    results_count = Column(Integer, default=0)
    top_score = Column(Float, nullable=True)

    results = Column(JSON, default=list)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    call_session = relationship("CallSession", back_populates="rag_queries")

    __table_args__ = (
        Index('idx_rag_queries_call_session', 'call_session_id'),
    )


class SystemConfig(Base):
    """System configuration and kill switch."""
    __tablename__ = "system_config"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(255), unique=True, nullable=False, index=True)
    value = Column(String(1024), nullable=True)
    value_json = Column(JSON, nullable=True)

    description = Column(Text, nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


# ============================================================
# Pydantic models for API/Agent usage
# ============================================================
from pydantic import BaseModel, Field


class ContactInfo(BaseModel):
    """
    phone_e164 is optional: telephony calls always have one, web/browser
    sessions generally do not.
    """
    phone_e164: Optional[str] = None
    name: Optional[str] = None


class VoiceTrigger(BaseModel):
    """
    Trigger for initiating outbound voice calls only.
    
    VoiceTrigger is specifically designed for outbound call initiation.
    For inbound calls and web sessions, the agent detects direction automatically
    based on the actual call context (SIP participant presence, trunk ID, etc.).
    
    `channel` is a dispatcher *hint* (e.g. the frontend/dialer sets it when
    creating the job). The agent does not trust it blindly -- it verifies /
    corrects it at runtime against the actual LiveKit room participants
    (see voice_agent.transfer.detect_call_channel) before persisting it,
    since metadata can be stale or missing.
    """
    contact: ContactInfo
    sip_trunk_id: Optional[str] = None
    channel: CallChannel = CallChannel.PHONE
    context: Dict[str, Any] = Field(default_factory=dict)
    voice_trigger_id: str = Field(default="", description="Unique call identifier")

    def model_post_init(self, __context: Any) -> None:
        """Generate voice_trigger_id once after initialization if not provided."""
        if not self.voice_trigger_id:
            ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
            identifier = (
                self.contact.phone_e164.replace('+', '')
                if self.contact.phone_e164
                else "web"
            )
            self.voice_trigger_id = f"call-{identifier}-{ts}"

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


class VoiceOutcome(BaseModel):
    """Outcome of a voice session."""
    event_type: str = "VOICE_OUTCOME"
    voice_trigger_id: str
    channel: CallChannel = CallChannel.PHONE
    connected: bool = False
    was_transferred: bool = False
    escalation_required: bool = False
    duration_seconds: Optional[int] = None
    transcript: Optional[str] = None
    transcript_hash: Optional[str] = None
    recording_url: Optional[str] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    notes: Optional[str] = None

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


class AuditInfo(BaseModel):
    agent_version: str
    transcript_hash: str
    recording_enabled: bool = False


# ==================== Consultation Models ====================

class ConsultationStatus(PyEnum):
    """Status of a consultation appointment."""
    SCHEDULED = "SCHEDULED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"
    RESCHEDULED = "RESCHEDULED"
    NO_SHOW = "NO_SHOW"

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            value_upper = value.upper()
            for member in cls:
                if member.value == value_upper:
                    return member
        return None


class ConsultationDuration(PyEnum):
    """Allowed consultation durations in minutes."""
    MINUTES_15 = 15
    MINUTES_30 = 30
    MINUTES_60 = 60


class Consultation(Base):
    """
    Consultation appointment model.
    Stores scheduled consultations with all relevant details.
    """
    __tablename__ = "consultations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    consultation_id = Column(String(50), unique=True, nullable=False, index=True)
    phone_number = Column(String(20), nullable=False, index=True)
    topic = Column(String(500), nullable=False)
    
    # Date and time fields
    consultation_date = Column(Date, nullable=False, index=True)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    duration_minutes = Column(Integer, nullable=False)
    
    # Timezone for the consultation (e.g., "America/New_York")
    timezone = Column(String(50), nullable=False, default="UTC")
    
    # Additional information
    notes = Column(Text, nullable=True)
    status = Column(SQLEnum(ConsultationStatus), default=ConsultationStatus.SCHEDULED, nullable=False, index=True)
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
    
    # Optional: Link to call session if consultation was created during a call
    call_session_id = Column(UUID(as_uuid=True), ForeignKey("call_sessions.id"), nullable=True)
    
    # Indexes for common queries
    __table_args__ = (
        Index("idx_consultations_phone_date", "phone_number", "consultation_date"),
        Index("idx_consultations_status_date", "status", "consultation_date"),
    )


class BusinessHours(Base):
    """
    Configurable business hours for consultations.
    Supports different hours per day of week.
    """
    __tablename__ = "business_hours"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    day_of_week = Column(Integer, nullable=False)  # 0=Monday, 6=Sunday
    start_time = Column(Time, nullable=False, default=time(9, 0))  # 9:00 AM
    end_time = Column(Time, nullable=False, default=time(17, 0))  # 5:00 PM
    is_available = Column(Boolean, default=True, nullable=False)
    
    # Timezone for these hours
    timezone = Column(String(50), nullable=False, default="UTC")
    
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
    
    __table_args__ = (
        UniqueConstraint("day_of_week", "timezone", name="uq_business_hours_day_tz"),
    )


class Holiday(Base):
    """
    Holiday or blocked dates when consultations cannot be scheduled.
    """
    __tablename__ = "holidays"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False)
    holiday_date = Column(Date, nullable=False, unique=True, index=True)
    is_recurring = Column(Boolean, default=False, nullable=False)  # If True, repeats every year
    
    # Optional: Specific time blocks (e.g., half-day)
    start_time = Column(Time, nullable=True)
    end_time = Column(Time, nullable=True)
    
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)