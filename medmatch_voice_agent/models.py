"""
Data models for MedMatch Voice Agent system
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any, Literal
from enum import Enum
import json
from datetime import datetime

# Disposition codes from the script library
class Disposition(str, Enum):
    # Provider dispositions
    CONFIRM_RECEIPT_READY_TODAY = "CONFIRM_RECEIPT_READY_TODAY"
    CONFIRM_RECEIPT_NOT_TODAY = "CONFIRM_RECEIPT_NOT_TODAY"
    REQUEST_FAX = "REQUEST_FAX"
    RESEND_EMAIL = "RESEND_EMAIL"
    RESEND_ACTIVATION_EMAIL = "RESEND_ACTIVATION_EMAIL"
    RESEND_ACTIVATION_FAX = "RESEND_ACTIVATION_FAX"
    DECLINE_ACTIVATION = "DECLINE_ACTIVATION"
    RESEND_FAX = "RESEND_FAX"
    FAX_RECEIVED_REVIEW_TODAY = "FAX_RECEIVED_REVIEW_TODAY"
    FAX_RECEIVED_DELAYED = "FAX_RECEIVED_DELAYED"
    SEND_ACTIVATION_LINK_EMAIL = "SEND_ACTIVATION_LINK_EMAIL"
    SEND_ACTIVATION_LINK_FAX = "SEND_ACTIVATION_LINK_FAX"
    WORKBOARD_INTEREST_FAX = "WORKBOARD_INTEREST_FAX"
    WORKBOARD_INTEREST_EMAIL = "WORKBOARD_INTEREST_EMAIL"
    WORKBOARD_NO_CAPACITY = "WORKBOARD_NO_CAPACITY"
    WORKBOARD_UNCERTAIN_ESCALATE = "WORKBOARD_UNCERTAIN_ESCALATE"
    
    # Patient dispositions
    PATIENT_CONSENT_WILL_COMPLETE_TODAY = "PATIENT_CONSENT_WILL_COMPLETE_TODAY"
    PATIENT_CONSENT_DELAYED = "PATIENT_CONSENT_DELAYED"
    RESEND_PATIENT_LINK_SMS = "RESEND_PATIENT_LINK_SMS"
    PATIENT_DOCS_WILL_UPLOAD_TODAY = "PATIENT_DOCS_WILL_UPLOAD_TODAY"
    PATIENT_DOCS_DELAYED = "PATIENT_DOCS_DELAYED"
    PATIENT_REQUESTED_HELP = "PATIENT_REQUESTED_HELP"
    PATIENT_DECLINED_HELP = "PATIENT_DECLINED_HELP"
    PATIENT_PROGRESS_CONFIRMED = "PATIENT_PROGRESS_CONFIRMED"
    PATIENT_DELAYED = "PATIENT_DELAYED"
    
    # Common dispositions
    TRANSFERRED = "TRANSFERRED"
    WRONG_NUMBER = "WRONG_NUMBER"
    DECLINE = "DECLINE"
    VOICEMAIL_LEFT = "VOICEMAIL_LEFT"
    NO_ANSWER = "NO_ANSWER"
    CALL_FAILED = "CALL_FAILED"
    ESCALATION_REQUIRED = "ESCALATION_REQUIRED"
    NO_RESPONSE = "NO_RESPONSE"


@dataclass
class Contact:
    entity_type: Literal["PROVIDER", "PATIENT"]
    phone_e164: str
    call_window: str  # "09:00-17:00"
    timezone: str     # "America/New_York"


@dataclass
class Context:
    org_name: str
    callback_number: str
    secure_link_sent_channel: Optional[str] = None
    office_role: Optional[str] = None
    referrer_org: Optional[str] = None


@dataclass
class Policy:
    max_attempts: int
    retry_interval_minutes: int
    timebox_hours: int


@dataclass
class VoiceTrigger:
    """Input event from Mladen's system"""
    event_type: str  # "VOICE_TRIGGER"
    correlation_id: str
    referral_id: str
    trigger_source: str  # "SLA_AT_RISK", "DELIVERY_UNCONFIRMED", etc.
    contact: Contact
    script_id: str
    context: Context
    policy: Policy
    attempt_number: int
    sip_trunk_id: Optional[str] = None  # SIP trunk ID for outbound calls

    @classmethod
    def from_json(cls, json_str: str) -> 'VoiceTrigger':
        data = json.loads(json_str)
        return cls(
            event_type=data["event_type"],
            correlation_id=data["correlation_id"],
            referral_id=data["referral_id"],
            trigger_source=data["trigger_source"],
            contact=Contact(**data["contact"]),
            script_id=data["script_id"],
            context=Context(**data["context"]),
            policy=Policy(**data["policy"]),
            attempt_number=data["attempt_number"],
            sip_trunk_id=data.get("sip_trunk_id")
        )
    
    def to_json(self) -> str:
        """Convert VoiceTrigger to JSON string"""
        return json.dumps({
            "event_type": self.event_type,
            "correlation_id": self.correlation_id,
            "referral_id": self.referral_id,
            "trigger_source": self.trigger_source,
            "contact": {
                "entity_type": self.contact.entity_type,
                "phone_e164": self.contact.phone_e164,
                "call_window": self.contact.call_window,
                "timezone": self.contact.timezone
            },
            "script_id": self.script_id,
            "context": {
                "org_name": self.context.org_name,
                "callback_number": self.context.callback_number,
                "secure_link_sent_channel": self.context.secure_link_sent_channel,
                "office_role": self.context.office_role,
                "referrer_org": self.context.referrer_org
            },
            "policy": {
                "max_attempts": self.policy.max_attempts,
                "retry_interval_minutes": self.policy.retry_interval_minutes,
                "timebox_hours": self.policy.timebox_hours
            },
            "attempt_number": self.attempt_number,
            "sip_trunk_id": self.sip_trunk_id
        })


@dataclass
class AuditInfo:
    agent_version: str
    transcript_hash: str
    recording_enabled: bool = False


@dataclass
class VoiceOutcome:
    """Output event to Mladen's system"""
    event_type: str  # "VOICE_OUTCOME"
    correlation_id: str
    referral_id: str
    script_id: str
    attempt_number: int
    disposition: Disposition
    connected: bool
    voicemail_left: bool
    escalation_required: bool
    timestamp: str
    audit: AuditInfo

    def to_json(self) -> str:
        return json.dumps({
            "event_type": self.event_type,
            "correlation_id": self.correlation_id,
            "referral_id": self.referral_id,
            "script_id": self.script_id,
            "attempt_number": self.attempt_number,
            "disposition": self.disposition.value,
            "connected": self.connected,
            "voicemail_left": self.voicemail_left,
            "escalation_required": self.escalation_required,
            "timestamp": self.timestamp,
            "audit": {
                "agent_version": self.audit.agent_version,
                "transcript_hash": self.audit.transcript_hash,
                "recording_enabled": self.audit.recording_enabled
            }
        })


@dataclass
class ScriptDefinition:
    """Script configuration from the script library"""
    script_id: str
    name: str
    purpose: str
    triggers: list[str]
    target_entity: Literal["PROVIDER", "PATIENT"]
    opening_template: str
    questions: Dict[str, Any]
    voicemail_template: str
    escalation_criteria: list[str]
    allowed_dispositions: list[Disposition]
    
    def format_opening(self, context: Context) -> str:
        """Format opening template with context variables"""
        return self.opening_template.format(
            ORG_NAME=context.org_name,
            CALLBACK_NUMBER=context.callback_number,
            SECURE_LINK_SENT_CHANNEL=context.secure_link_sent_channel or "secure link",
            OFFICE_ROLE=context.office_role or "coordinator",
            REFERRER_ORG=context.referrer_org or ""
        )
    
    def format_voicemail(self, context: Context) -> str:
        """Format voicemail template with context variables"""
        return self.voicemail_template.format(
            ORG_NAME=context.org_name,
            CALLBACK_NUMBER=context.callback_number,
            SECURE_LINK_SENT_CHANNEL=context.secure_link_sent_channel or "secure link",
            OFFICE_ROLE=context.office_role or "coordinator",
            REFERRER_ORG=context.referrer_org or ""
        )

    def format_questions(self, context: Context) -> Dict[str, str]:
        """Format the conversation tree with context variables"""
        formatted_q = {}
        for k, v in self.questions.items():
            if isinstance(v, str):
                formatted_q[k] = v.format(
                    ORG_NAME=context.org_name,
                    CALLBACK_NUMBER=context.callback_number,
                    SECURE_LINK_SENT_CHANNEL=context.secure_link_sent_channel or "secure link",
                    OFFICE_ROLE=context.office_role or "coordinator",
                    REFERRER_ORG=context.referrer_org or ""
                )
            else:
                formatted_q[k] = v
        return formatted_q