"""
SQLAlchemy Data Models for Business Support Voice Agent
Replaces DynamoDB with PostgreSQL
"""

import uuid
from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import Optional, List, Dict, Any

from sqlalchemy import (
    Column, String, Integer, Boolean, DateTime, Text, 
    ForeignKey, JSON, Index, Float, Enum as SQLEnum, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class CallDirection(PyEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class CallStatus(PyEnum):
    INITIATED = "initiated"
    RINGING = "ringing"
    CONNECTED = "connected"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    NO_ANSWER = "no_answer"
    BUSY = "busy"
    VOICEMAIL = "voicemail"
    TRANSFERRED = "transferred"
    ESCALATED = "escalated"
    DNC_BLOCKED = "dnc_blocked"
    POLICY_BLOCKED = "policy_blocked"
    POSTPONED = "postponed"


class Disposition(PyEnum):
    # Business support dispositions
    RESOLVED = "resolved"
    TRANSFERRED_TO_HUMAN = "transferred_to_human"
    ESCALATION_REQUIRED = "escalation_required"
    CALLBACK_SCHEDULED = "callback_scheduled"
    INFORMATION_PROVIDED = "information_provided"
    
    # Common dispositions
    VOICEMAIL_LEFT = "voicemail_left"
    NO_ANSWER = "no_answer"
    CALL_FAILED = "call_failed"
    WRONG_NUMBER = "wrong_number"
    DECLINE = "decline"
    NO_RESPONSE = "no_response"
    DNC_REQUESTED = "dnc_requested"


class DocumentType(PyEnum):
    PDF = "pdf"
    TXT = "txt"
    DOCX = "docx"
    MARKDOWN = "markdown"


class CallSession(Base):
    """Main call session record"""
    __tablename__ = "call_sessions"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    correlation_id = Column(String(255), unique=True, nullable=False, index=True)
    
    # Call metadata
    direction = Column(SQLEnum(CallDirection, values_callable=lambda e: [m.value for m in e]), nullable=False)
    status = Column(SQLEnum(CallStatus, values_callable=lambda e: [m.value for m in e]), default=CallStatus.INITIATED)
    disposition = Column(SQLEnum(Disposition, values_callable=lambda e: [m.value for m in e]), nullable=True)
    
    # Contact information
    phone_e164 = Column(String(50), nullable=False, index=True)
    contact_name = Column(String(255), nullable=True)
    
    # Call configuration
    call_window_start = Column(String(5), nullable=True)  # HH:MM
    call_window_end = Column(String(5), nullable=True)   # HH:MM
    timezone = Column(String(50), default="UTC")
    
    # SIP trunk configuration
    sip_trunk_id = Column(String(255), nullable=True)
    room_name = Column(String(255), nullable=True)
    
    # Retry policy
    max_attempts = Column(Integer, default=3)
    attempt_number = Column(Integer, default=1)
    retry_interval_minutes = Column(Integer, default=60)
    timebox_hours = Column(Integer, default=48)
    
    # Timestamps
    first_attempt_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    last_attempt_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    connected_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    
    # Call metrics
    duration_seconds = Column(Integer, nullable=True)
    was_connected = Column(Boolean, default=False)
    voicemail_left = Column(Boolean, default=False)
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
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Relationships
    audit_logs = relationship("AuditLog", back_populates="call_session", cascade="all, delete-orphan")
    rag_queries = relationship("RAGQuery", back_populates="call_session")
    
    __table_args__ = (
        Index('idx_call_sessions_phone_status', 'phone_e164', 'status'),
        Index('idx_call_sessions_created_at', 'created_at'),
        Index('idx_call_sessions_disposition', 'disposition'),
    )


class AuditLog(Base):
    """Audit log for all system events"""
    __tablename__ = "audit_logs"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_session_id = Column(UUID(as_uuid=True), ForeignKey("call_sessions.id"), nullable=True)
    
    event_type = Column(String(100), nullable=False, index=True)
    correlation_id = Column(String(255), nullable=True, index=True)
    
    # Event details
    details = Column(JSON, default=dict)
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    # Relationships
    call_session = relationship("CallSession", back_populates="audit_logs")
    
    __table_args__ = (
        Index('idx_audit_logs_event_type_created', 'event_type', 'created_at'),
    )


class DNCList(Base):
    """Do Not Call list"""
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
    """Documents stored in the knowledge base"""
    __tablename__ = "knowledge_documents"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source = Column(String(1024), nullable=False)  # File path or URL
    source_tag = Column(String(255), nullable=False, index=True)  # e.g., 'support_docs', 'faq'
    document_type = Column(SQLEnum(DocumentType, values_callable=lambda e: [m.value for m in e]), nullable=False)
    
    # Content hash for deduplication
    content_hash = Column(String(64), nullable=True)
    
    # Metadata
    title = Column(String(1024), nullable=True)
    document_metadata = Column(JSON, default=dict)
    
    # Vector store reference
    vector_namespace = Column(String(255), nullable=True)
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Relationships
    chunks = relationship("KnowledgeChunk", back_populates="document", cascade="all, delete-orphan")
    
    __table_args__ = (
        Index('idx_knowledge_source_tag', 'source_tag'),
        Index('idx_knowledge_content_hash', 'content_hash'),
    )


class KnowledgeChunk(Base):
    """Individual chunks of knowledge documents"""
    __tablename__ = "knowledge_chunks"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_documents.id"), nullable=False)
    
    # Content
    content = Column(Text, nullable=False)
    chunk_index = Column(Integer, nullable=False)
    
    # Vector store ID for retrieval
    vector_id = Column(String(255), nullable=True)
    
    # Metadata from chunking
    start_index = Column(Integer, nullable=True)
    end_index = Column(Integer, nullable=True)
    
    # Relationships
    document = relationship("KnowledgeDocument", back_populates="chunks")
    
    __table_args__ = (
        UniqueConstraint('document_id', 'chunk_index', name='uq_document_chunk'),
    )


class RAGQuery(Base):
    """Log of RAG queries made during calls"""
    __tablename__ = "rag_queries"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_session_id = Column(UUID(as_uuid=True), ForeignKey("call_sessions.id"), nullable=True)
    
    query = Column(Text, nullable=False)
    source_tag = Column(String(255), nullable=True)
    
    # Results summary
    results_count = Column(Integer, default=0)
    top_score = Column(Float, nullable=True)
    
    # Full results stored as JSON
    results = Column(JSON, default=list)
    
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    # Relationships
    call_session = relationship("CallSession", back_populates="rag_queries")
    
    __table_args__ = (
        Index('idx_rag_queries_call_session', 'call_session_id'),
    )


class SystemConfig(Base):
    """System configuration and kill switch"""
    __tablename__ = "system_config"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(255), unique=True, nullable=False, index=True)
    value = Column(String(1024), nullable=True)
    value_json = Column(JSON, nullable=True)
    
    description = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


# Pydantic models for API/Agent usage
from pydantic import BaseModel, Field
from typing import Literal


class ContactInfo(BaseModel):
    phone_e164: str
    name: Optional[str] = None
    call_window_start: Optional[str] = None  # HH:MM
    call_window_end: Optional[str] = None
    timezone: str = "UTC"


class CallPolicy(BaseModel):
    max_attempts: int = 3
    retry_interval_minutes: int = 60
    timebox_hours: int = 48


class VoiceTrigger(BaseModel):
    """Trigger for voice calls - direction determined by phone/sip_trunk presence"""
    contact: ContactInfo
    policy: CallPolicy = Field(default_factory=CallPolicy)
    sip_trunk_id: Optional[str] = None
    attempt_number: int = 1
    context: Dict[str, Any] = Field(default_factory=dict)
    correlation_id: str = Field(default="", description="Unique call identifier")

    def model_post_init(self, __context: Any) -> None:
        """Generate correlation_id once after initialization if not provided"""
        if not self.correlation_id:
            from datetime import datetime, timezone
            ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
            phone_clean = self.contact.phone_e164.replace('+', '') if self.contact.phone_e164 else 'unknown'
            self.correlation_id = f"call-{phone_clean}-{ts}"

    @property
    def is_outbound(self) -> bool:
        """Determine if this is an outbound call based on phone and trunk"""
        return bool(self.contact.phone_e164 and self.sip_trunk_id)

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


class VoiceOutcome(BaseModel):
    """Outcome of a voice call"""
    event_type: str = "VOICE_OUTCOME"
    correlation_id: str
    disposition: Optional[str] = None
    connected: bool = False
    voicemail_left: bool = False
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
