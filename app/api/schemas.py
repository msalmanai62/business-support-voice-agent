"""
Pydantic Schemas for API Request/Response Validation
"""

from datetime import datetime, date, time
from decimal import Decimal
from enum import Enum
from typing import Optional, List, Dict, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator


# ==================== Enums ====================

class CallDirection(str, Enum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class CallChannel(str, Enum):
    PHONE = "phone"
    WEB = "web"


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
    """Contact information for a call. Phone number is optional for web sessions."""
    phone_e164: Optional[str] = Field(None, description="Phone number in E.164 format (e.g., +15551234567). Required for phone calls, optional for web sessions.")
    name: Optional[str] = Field(None, description="Contact name")


class OutboundCallRequest(BaseModel):
    """Request to initiate an outbound call."""
    contact: ContactInfo
    context: Dict[str, Any] = Field(default_factory=dict, description="Additional context for the call")
    sip_trunk_id: Optional[str] = Field(None, description="SIP trunk ID (uses default if not provided)")
    skip_validation: bool = Field(False, description="Skip call window validation")
    
    @field_validator('contact')
    @classmethod
    def validate_phone_for_outbound(cls, v: ContactInfo) -> ContactInfo:
        """Phone number is required for outbound calls."""
        if not v.phone_e164:
            raise ValueError("Phone number is required for outbound calls")
        return v
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "contact": {
                    "phone_e164": "+15551234567",
                    "name": "John Doe"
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
    voice_trigger_id: Optional[str] = None
    job_id: Optional[str] = None
    room_name: Optional[str] = None
    status: str
    error: Optional[str] = None


class CallSessionResponse(BaseModel):
    """Call session response schema."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    voice_trigger_id: str
    direction: Optional[CallDirection] = None  # Nullable for web calls
    channel: CallChannel = CallChannel.PHONE
    status: CallStatus
    phone_e164: Optional[str] = None
    contact_name: Optional[str] = None
    sip_trunk_id: Optional[str] = None
    room_name: Optional[str] = None
    duration_seconds: Optional[int] = None
    was_connected: bool
    voicemail_left: bool = False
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

    @model_validator(mode="after")
    def nullify_web_fields(self) -> "CallSessionResponse":
        if self.channel == CallChannel.WEB or self.channel == "web":
            self.phone_e164 = None
            self.direction = None
        return self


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
    direction_filter: Optional[CallDirection] = Field(None, description="Filter by call direction")
    channel_filter: Optional[CallChannel] = Field(None, description="Filter by call channel (phone/web)")
    date_from: Optional[datetime] = Field(None, description="Filter calls from this date")
    date_to: Optional[datetime] = Field(None, description="Filter calls to this date")


# ==================== Audit Log Schemas ====================

class AuditLogResponse(BaseModel):
    """Audit log response schema."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    event_type: str
    voice_trigger_id: Optional[str] = None
    details: Dict[str, Any]
    created_at: datetime
    call_session_id: Optional[UUID] = None


class AuditLogFilter(PaginationParams):
    """Filter parameters for audit logs."""
    voice_trigger_id: Optional[str] = Field(None, description="Filter by correlation ID")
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
    source_filter: Optional[str] = Field(None, description="Filter by source of DNC entry")
    date_from: Optional[datetime] = Field(None, description="Filter from date")
    date_to: Optional[datetime] = Field(None, description="Filter to date")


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
    k: Optional[int] = Field(None, ge=1, le=20, description="Number of results to return (defaults to RAG_TOP_K)")
    source_tag: Optional[str] = Field(None, description="Filter by source tag")
    min_score: Optional[float] = Field(None, ge=0.0, le=1.0, description="Minimum relevance score (defaults to RAG_MIN_SCORE)")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "What are your business hours?",
                "k": 3,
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


# ==================== Consultation Schemas ====================

class ConsultationStatus(str, Enum):
    """Status of a consultation."""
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


class ConsultationDuration(str, Enum):
    """Allowed consultation durations."""
    MINUTES_15 = "15"
    MINUTES_30 = "30"
    MINUTES_60 = "60"


class CreateConsultationRequest(BaseModel):
    """Request to create a consultation."""
    phone_number: str = Field(..., description="Phone number in E.164 format")
    topic: str = Field(..., min_length=1, max_length=500, description="Consultation topic/reason")
    consultation_date: date = Field(..., description="Date of the consultation")
    start_time: time = Field(..., description="Start time")
    duration_minutes: int = Field(..., ge=15, le=60, description="Duration in minutes (15, 30, or 60)")
    timezone: str = Field("UTC", description="Timezone (e.g., America/New_York)")
    notes: Optional[str] = Field(None, description="Optional notes")
    
    @field_validator('duration_minutes')
    @classmethod
    def validate_duration(cls, v: int) -> int:
        """Ensure duration is one of the allowed values."""
        if v not in [15, 30, 60]:
            raise ValueError("Duration must be 15, 30, or 60 minutes")
        return v
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "phone_number": "+15551234567",
                "topic": "AI automation consultation",
                "consultation_date": "2024-08-15",
                "start_time": "10:00:00",
                "duration_minutes": 30,
                "timezone": "America/New_York",
                "notes": "Discuss implementation strategy"
            }
        }
    )


class UpdateConsultationRequest(BaseModel):
    """Request to update a consultation."""
    topic: Optional[str] = Field(None, min_length=1, max_length=500)
    consultation_date: Optional[date] = None
    start_time: Optional[time] = None
    duration_minutes: Optional[int] = Field(None, ge=15, le=60)
    timezone: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[ConsultationStatus] = None
    
    @field_validator('duration_minutes')
    @classmethod
    def validate_duration(cls, v: Optional[int]) -> Optional[int]:
        """Ensure duration is one of the allowed values if provided."""
        if v is not None and v not in [15, 30, 60]:
            raise ValueError("Duration must be 15, 30, or 60 minutes")
        return v


class UpdateConsultationTimeRequest(BaseModel):
    """Request to update a consultation's scheduled time and date with availability check."""
    consultation_date: date = Field(..., description="New date of the consultation")
    start_time: time = Field(..., description="New start time")
    duration_minutes: int = Field(..., ge=15, le=60, description="Duration in minutes (15, 30, or 60)")
    timezone: Optional[str] = Field("UTC", description="Timezone (e.g. America/New_York)")

    @field_validator('duration_minutes')
    @classmethod
    def validate_duration(cls, v: int) -> int:
        if v not in [15, 30, 60]:
            raise ValueError("Duration must be 15, 30, or 60 minutes")
        return v


class UpdateConsultationDataRequest(BaseModel):
    """Request to update non-temporal consultation details (no availability check required)."""
    phone_number: Optional[str] = Field(None, description="Phone number in E.164 format")
    topic: Optional[str] = Field(None, min_length=1, max_length=500, description="Consultation topic/reason")
    notes: Optional[str] = Field(None, description="Notes")
    status: Optional[ConsultationStatus] = Field(None, description="Consultation status")


class ConsultationResponse(BaseModel):
    """Consultation response."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    consultation_id: str
    phone_number: str
    topic: str
    consultation_date: date
    start_time: time
    end_time: time
    duration_minutes: int
    timezone: str
    notes: Optional[str]
    status: ConsultationStatus
    created_at: datetime
    updated_at: datetime
    call_session_id: Optional[UUID]


class AvailabilityCheckRequest(BaseModel):
    """Request to check availability."""
    consultation_date: date = Field(..., description="Date to check")
    start_time: time = Field(..., description="Start time")
    duration_minutes: int = Field(..., ge=15, le=60, description="Duration in minutes")
    timezone: str = Field("UTC", description="Timezone")
    exclude_consultation_id: Optional[str] = Field(None, description="Exclude this consultation from conflict check")


class AvailabilityCheckResponse(BaseModel):
    """Availability check response."""
    is_available: bool
    reason: str


class FindAvailableSlotsRequest(BaseModel):
    """Request to find available slots."""
    requested_date: date = Field(..., description="Preferred date")
    requested_time: time = Field(..., description="Preferred time")
    duration_minutes: int = Field(..., ge=15, le=60, description="Duration in minutes")
    timezone: str = Field("UTC", description="Timezone")
    num_slots: int = Field(3, ge=1, le=10, description="Number of slots to return")
    search_days: int = Field(7, ge=1, le=30, description="Number of days to search")


class AvailableSlot(BaseModel):
    """Available time slot."""
    date: str
    start_time: str
    end_time: str
    duration_minutes: int
    timezone: str


class FindAvailableSlotsResponse(BaseModel):
    """Response with available slots."""
    slots: List[AvailableSlot]


class BusinessHoursRequest(BaseModel):
    """Request to set business hours."""
    day_of_week: int = Field(..., ge=0, le=6, description="Day of week (0=Monday, 6=Sunday)")
    start_time: time = Field(..., description="Business hours start")
    end_time: time = Field(..., description="Business hours end")
    timezone: str = Field("UTC", description="Timezone")
    is_available: bool = Field(True, description="Whether this day is available")


class BusinessHoursResponse(BaseModel):
    """Business hours response."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    day_of_week: int
    start_time: time
    end_time: time
    timezone: str
    is_available: bool


class HolidayRequest(BaseModel):
    """Request to create a holiday."""
    name: str = Field(..., min_length=1, max_length=200)
    holiday_date: date = Field(..., description="Holiday date")
    is_recurring: bool = Field(False, description="Whether this holiday recurs annually")
    start_time: Optional[time] = Field(None, description="Start time for partial-day holidays")
    end_time: Optional[time] = Field(None, description="End time for partial-day holidays")
    notes: Optional[str] = Field(None)


class HolidayResponse(BaseModel):
    """Holiday response."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    name: str
    holiday_date: date
    is_recurring: bool
    start_time: Optional[time]
    end_time: Optional[time]
    notes: Optional[str]
    created_at: datetime
    updated_at: datetime
