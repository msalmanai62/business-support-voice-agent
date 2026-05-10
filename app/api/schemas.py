"""
Pydantic Schemas for API Request/Response Validation
"""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional, List, Dict, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict, field_validator


# ==================== Enums ====================

class CallDirection(str, Enum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class CallStatus(str, Enum):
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


class Disposition(str, Enum):
    RESOLVED = "resolved"
    TRANSFERRED_TO_HUMAN = "transferred_to_human"
    ESCALATION_REQUIRED = "escalation_required"
    CALLBACK_SCHEDULED = "callback_scheduled"
    INFORMATION_PROVIDED = "information_provided"
    VOICEMAIL_LEFT = "voicemail_left"
    NO_ANSWER = "no_answer"
    CALL_FAILED = "call_failed"
    WRONG_NUMBER = "wrong_number"
    DECLINE = "decline"
    NO_RESPONSE = "no_response"
    DNC_REQUESTED = "dnc_requested"


class DocumentType(str, Enum):
    PDF = "pdf"
    TXT = "txt"
    DOCX = "docx"
    MARKDOWN = "markdown"


# ==================== Common Schemas ====================

class PaginationParams(BaseModel):
    """Pagination parameters."""
    limit: int = Field(10, ge=1, le=100, description="Number of items to return")
    offset: int = Field(0, ge=0, description="Number of items to skip")


class PaginatedResponse(BaseModel):
    """Base paginated response."""
    total: int = Field(..., description="Total number of items")
    limit: int = Field(..., description="Items per page")
    offset: int = Field(..., description="Current offset")
    has_more: bool = Field(..., description="Whether there are more items")


class ErrorResponse(BaseModel):
    """Error response schema."""
    detail: str
    error_code: Optional[str] = None
    additional_info: Optional[Dict[str, Any]] = None


# ==================== Call Schemas ====================

class ContactInfo(BaseModel):
    """Contact information for a call."""
    phone_e164: str = Field(..., description="Phone number in E.164 format (e.g., +15551234567)")
    name: Optional[str] = Field(None, description="Contact name")
    call_window_start: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}$", description="Call window start time (HH:MM)")
    call_window_end: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}$", description="Call window end time (HH:MM)")
    timezone: str = Field("UTC", description="Timezone for call window")


class CallPolicy(BaseModel):
    """Call policy configuration."""
    max_attempts: int = Field(3, ge=1, le=10, description="Maximum number of call attempts")
    retry_interval_minutes: int = Field(60, ge=5, le=1440, description="Minutes between retries")
    timebox_hours: int = Field(48, ge=1, le=168, description="Hours from first attempt to stop retrying")


class OutboundCallRequest(BaseModel):
    """Request to initiate an outbound call."""
    contact: ContactInfo
    policy: CallPolicy = Field(default_factory=CallPolicy)
    context: Dict[str, Any] = Field(default_factory=dict, description="Additional context for the call")
    sip_trunk_id: Optional[str] = Field(None, description="SIP trunk ID (uses default if not provided)")
    skip_validation: bool = Field(False, description="Skip call window validation")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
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
                "context": {
                    "org_name": "Business Support",
                    "callback_number": "+15559876543"
                }
            }
        }
    )


class OutboundCallResponse(BaseModel):
    """Response from initiating an outbound call."""
    success: bool
    correlation_id: Optional[str] = None
    job_id: Optional[str] = None
    room_name: Optional[str] = None
    status: str
    error: Optional[str] = None


class CallSessionResponse(BaseModel):
    """Call session response schema."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    correlation_id: str
    direction: CallDirection
    status: CallStatus
    disposition: Optional[Disposition] = None
    phone_e164: str
    contact_name: Optional[str] = None
    sip_trunk_id: Optional[str] = None
    room_name: Optional[str] = None
    max_attempts: int
    attempt_number: int
    duration_seconds: Optional[int] = None
    was_connected: bool
    voicemail_left: bool
    was_transferred: bool
    escalation_required: bool
    transcript: Optional[str] = None
    recording_url: Optional[str] = None
    context: Dict[str, Any]
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    first_attempt_at: datetime
    last_attempt_at: datetime
    connected_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None


class CallListResponse(PaginatedResponse):
    """Response for listing calls."""
    items: List[CallSessionResponse]


class CallStatsFilter(BaseModel):
    """Filter for call statistics."""
    hours: int = Field(24, ge=1, le=720, description="Hours to look back for stats")


class CallStatsResponse(BaseModel):
    """Call statistics response."""
    total_calls: int
    connected_calls: int
    completed_calls: int
    failed_calls: int
    escalated_calls: int
    period_hours: int
    connection_rate: float = Field(..., description="Percentage of calls that connected")
    escalation_rate: float = Field(..., description="Percentage of calls that required escalation")


class CallFilterParams(PaginationParams):
    """Filter parameters for listing calls."""
    phone_filter: Optional[str] = Field(None, description="Filter by phone number (partial match)")
    status_filter: Optional[CallStatus] = Field(None, description="Filter by call status")
    disposition_filter: Optional[Disposition] = Field(None, description="Filter by disposition")
    direction_filter: Optional[CallDirection] = Field(None, description="Filter by call direction")
    date_from: Optional[datetime] = Field(None, description="Filter calls from this date")
    date_to: Optional[datetime] = Field(None, description="Filter calls to this date")


# ==================== Audit Log Schemas ====================

class AuditLogResponse(BaseModel):
    """Audit log response schema."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    event_type: str
    correlation_id: Optional[str] = None
    details: Dict[str, Any]
    created_at: datetime
    call_session_id: Optional[UUID] = None


class AuditLogFilter(PaginationParams):
    """Filter parameters for audit logs."""
    correlation_id: Optional[str] = Field(None, description="Filter by correlation ID")
    event_type: Optional[str] = Field(None, description="Filter by event type")
    date_from: Optional[datetime] = Field(None, description="Filter logs from this date")
    date_to: Optional[datetime] = Field(None, description="Filter logs to this date")


class AuditLogListResponse(PaginatedResponse):
    """Response for listing audit logs."""
    items: List[AuditLogResponse]


# ==================== DNC List Schemas ====================

class DNCListEntryResponse(BaseModel):
    """DNC list entry response."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    phone_e164: str
    reason: Optional[str] = None
    source: Optional[str] = None
    created_at: datetime


class DNCListFilter(PaginationParams):
    """Filter parameters for DNC list."""
    phone_filter: Optional[str] = Field(None, description="Filter by phone number (partial match)")


class DNCListResponse(PaginatedResponse):
    """Response for listing DNC entries."""
    items: List[DNCListEntryResponse]


class AddToDNCRequest(BaseModel):
    """Request to add a number to DNC list."""
    phone_e164: str = Field(..., description="Phone number in E.164 format")
    reason: str = Field("User request", description="Reason for adding to DNC")
    source: str = Field("api_request", description="Source of the DNC request")


class RemoveFromDNCRequest(BaseModel):
    """Request to remove a number from DNC list."""
    phone_e164: str = Field(..., description="Phone number in E.164 format")


class DNCOperationResponse(BaseModel):
    """Response for DNC operations."""
    success: bool
    message: str
    phone_e164: str


# ==================== Knowledge Base Schemas ====================

class AddDocumentRequest(BaseModel):
    """Request to add a document to knowledge base."""
    source: str = Field(..., description="File path or URL to the document")
    source_tag: str = Field("uploaded_document", description="Tag to identify the source type")
    metadata: Optional[Dict[str, Any]] = Field(None, description="Additional metadata")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "source": "/path/to/document.pdf",
                "source_tag": "support_docs",
                "metadata": {
                    "category": "support",
                    "language": "en"
                }
            }
        }
    )


class AddDocumentResponse(BaseModel):
    """Response from adding a document."""
    success: bool
    document_id: Optional[UUID] = None
    chunks_added: int
    source: str
    source_tag: str
    namespace: str
    errors: Optional[List[str]] = None


class QueryKnowledgeBaseRequest(BaseModel):
    """Request to query the knowledge base."""
    query: str = Field(..., min_length=1, description="Search query string")
    k: int = Field(5, ge=1, le=20, description="Number of results to return")
    source_tag: Optional[str] = Field(None, description="Filter by source tag")
    min_score: float = Field(0.7, ge=0.0, le=1.0, description="Minimum relevance score")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "What are your business hours?",
                "k": 5,
                "source_tag": "support_docs",
                "min_score": 0.7
            }
        }
    )


class KnowledgeBaseResult(BaseModel):
    """Single knowledge base search result."""
    content: str
    source: str
    source_tag: str
    score: float
    metadata: Dict[str, Any]


class QueryKnowledgeBaseResponse(BaseModel):
    """Response from querying knowledge base."""
    query: str
    results: List[KnowledgeBaseResult]
    total_results: int
    namespace: str


class KnowledgeDocumentResponse(BaseModel):
    """Knowledge document response."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    source: str
    source_tag: str
    document_type: DocumentType
    title: Optional[str] = None
    document_metadata: Dict[str, Any]
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentFilter(PaginationParams):
    """Filter parameters for knowledge documents."""
    source_tag: Optional[str] = Field(None, description="Filter by source tag")


class KnowledgeDocumentListResponse(PaginatedResponse):
    """Response for listing knowledge documents."""
    items: List[KnowledgeDocumentResponse]


# ==================== System Schemas ====================

class SystemConfigRequest(BaseModel):
    """Request to set system configuration."""
    key: str
    value: Optional[str] = None
    value_json: Optional[Dict[str, Any]] = None
    description: Optional[str] = None


class SystemConfigResponse(BaseModel):
    """System configuration response."""
    key: str
    value: Optional[str] = None
    value_json: Optional[Dict[str, Any]] = None
    description: Optional[str] = None
    updated_at: datetime


class KillSwitchStatus(BaseModel):
    """Kill switch status response."""
    enabled: bool
    message: str
