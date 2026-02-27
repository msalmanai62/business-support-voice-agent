"""
Script Registry for MedMatch Voice Agent
Contains all approved scripts from the script library
"""

from typing import Dict
from .models import ScriptDefinition, Disposition

# Global rules that apply to every script
GLOBAL_RULES = """
CRITICAL PHI SAFETY RULES (ALWAYS ENFORCE):
- NEVER state patient name, DOB, diagnosis, treatment details, or appointment specifics
- NEVER ask for PHI or identifiers
- If asked "who is the patient?" → respond: "I cannot share patient details by phone. Please use the secure link."
- If conversation becomes open-ended or clinical → escalate to human immediately
- If threats, harassment, or wrong party → end call with appropriate disposition
- Once a disposition is determined → call end_call() and close the call immediately
- Always direct to a secure link already delivered (or offer to resend via approved channel)

CONVERSATION GUIDELINES:
- Keep responses brief and professional
- Only follow the script provided - no improvisation
- End call immediately after determining disposition
- Use constrained responses (yes/no or limited options)
"""

# Script definitions from the script library
SCRIPT_REGISTRY: Dict[str, ScriptDefinition] = {
    
    "PROVIDER_RECEIPT_CONFIRMATION_V1": ScriptDefinition(
        script_id="PROVIDER_RECEIPT_CONFIRMATION_V1",
        name="Provider Receipt Confirmation",
        purpose="Confirm the office received a referral request and can review it via secure link",
        triggers=["DELIVERY_UNCONFIRMED", "SLA_AT_RISK"],
        target_entity="PROVIDER",
        opening_template="""Hello. This is an automated call from {ORG_NAME}. 
Your office has a referral request to review in {ORG_NAME}. 
I cannot share patient details by phone. 
Can I speak with your {OFFICE_ROLE}?""",
        questions={
            "main_question": "Thank you. A referral request is waiting for your review via a secure link. Have you received the secure link we sent via {SECURE_LINK_SENT_CHANNEL}?",
            "if_yes": "Thank you. Are you able to review it today?",
            "if_no": "I can resend the secure link. Which method should we use: fax or email?"
        },
        voicemail_template="""This is {ORG_NAME}. A referral request is waiting for your office to review via a secure link. 
For security, no patient details are provided by phone. 
Please review the secure link already sent, or call {CALLBACK_NUMBER}.""",
        escalation_criteria=[
            "Requests patient details",
            "Wants clinical discussion", 
            "Unrecognized response or dispute"
        ],
        allowed_dispositions=[
            Disposition.CONFIRM_RECEIPT_READY_TODAY,
            Disposition.CONFIRM_RECEIPT_NOT_TODAY,
            Disposition.REQUEST_FAX,
            Disposition.RESEND_EMAIL,
            Disposition.TRANSFERRED,
            Disposition.WRONG_NUMBER,
            Disposition.DECLINE,
            Disposition.VOICEMAIL_LEFT,
            Disposition.NO_ANSWER,
            Disposition.CALL_FAILED,
            Disposition.ESCALATION_REQUIRED
        ]
    ),

    "PROVIDER_PORTAL_INVITE_REMINDER_V1": ScriptDefinition(
        script_id="PROVIDER_PORTAL_INVITE_REMINDER_V1", 
        name="Provider Portal Invite Reminder",
        purpose="Get the provider to activate portal access to view/referral queue",
        triggers=["PORTAL_INVITE_UNOPENED", "PORTAL_NOT_ENABLED"],
        target_entity="PROVIDER",
        opening_template="""Hello. This is {ORG_NAME}. 
Your office has a pending invitation to activate secure access for referral requests. 
For security, no patient details are provided by phone.""",
        questions={
            "main_question": "Would you like us to resend the activation link now?",
            "if_yes": "Thank you. Should we resend by email or fax?"
        },
        voicemail_template="""{ORG_NAME} calling about a secure portal activation link for referral requests. 
Please use the activation link previously sent, or call {CALLBACK_NUMBER}.""",
        escalation_criteria=[
            "I have questions about the referral/patient"
        ],
        allowed_dispositions=[
            Disposition.RESEND_ACTIVATION_EMAIL,
            Disposition.RESEND_ACTIVATION_FAX,
            Disposition.DECLINE_ACTIVATION,
            Disposition.VOICEMAIL_LEFT,
            Disposition.NO_ANSWER,
            Disposition.ESCALATION_REQUIRED
        ]
    ),

    "PROVIDER_FAX_REQUEST_FOLLOWUP_V1": ScriptDefinition(
        script_id="PROVIDER_FAX_REQUEST_FOLLOWUP_V1",
        name="Provider Fax Request Followup", 
        purpose="Confirm the office received a fax with the secure link and knows next step",
        triggers=["FAX_SENT", "DELIVERY_UNCONFIRMED"],
        target_entity="PROVIDER",
        opening_template="""Hello. This is {ORG_NAME}. 
We recently faxed a secure link to your office for a referral request. 
For security, no patient details are provided by phone.""",
        questions={
            "main_question": "Did your office receive the fax with the secure link?",
            "if_yes": "Thank you. Can your {OFFICE_ROLE} review the request today?",
            "if_no": "Thank you. Would you like us to resend the fax now?"
        },
        voicemail_template="""{ORG_NAME} following up on a faxed secure link for a referral request. 
Please review the secure link, or call {CALLBACK_NUMBER}.""",
        escalation_criteria=[
            "Requests patient details",
            "Clinical questions"
        ],
        allowed_dispositions=[
            Disposition.FAX_RECEIVED_REVIEW_TODAY,
            Disposition.FAX_RECEIVED_DELAYED,
            Disposition.RESEND_FAX,
            Disposition.DECLINE,
            Disposition.VOICEMAIL_LEFT,
            Disposition.ESCALATION_REQUIRED
        ]
    ),

    "PROVIDER_ENTITLEMENT_ACTIVATION_V1": ScriptDefinition(
        script_id="PROVIDER_ENTITLEMENT_ACTIVATION_V1",
        name="Provider Entitlement Activation",
        purpose="Resolve 'reachable but not entitled' by sending activation/upgrade link",
        triggers=["TRIAL_EXPIRED", "SUBSCRIPTION_REQUIRED", "ENTITLEMENT_LIMITED"],
        target_entity="PROVIDER", 
        opening_template="""Hello. This is {ORG_NAME}. 
Your office has a referral request waiting. Access to view and act on referral requests requires account activation. 
For security, no patient details are provided by phone.""",
        questions={
            "main_question": "Would you like us to send an activation link now?",
            "if_yes": "Email or fax?",
            "sales_question": "No. This call is only to support activation so your office can access referral requests securely."
        },
        voicemail_template="""{ORG_NAME} calling to support secure access activation for referral requests. 
Please use the activation link previously sent, or call {CALLBACK_NUMBER}.""",
        escalation_criteria=[
            "Complaints about billing/contract"
        ],
        allowed_dispositions=[
            Disposition.SEND_ACTIVATION_LINK_EMAIL,
            Disposition.SEND_ACTIVATION_LINK_FAX,
            Disposition.DECLINE_ACTIVATION,
            Disposition.VOICEMAIL_LEFT,
            Disposition.ESCALATION_REQUIRED
        ]
    ),

    "PROVIDER_WORKBOARD_OUTREACH_NONPHI_V1": ScriptDefinition(
        script_id="PROVIDER_WORKBOARD_OUTREACH_NONPHI_V1",
        name="Provider Workboard Outreach (Non-PHI)",
        purpose="Time-boxed outreach to validate if office can consider a referral request via secure link (no PHI)",
        triggers=["WORKBOARD_OUTREACH_OPTED_IN"],
        target_entity="PROVIDER",
        opening_template="""Hello. This is {ORG_NAME}. 
We are coordinating a referral request and are contacting offices to see who can review it via a secure link. 
For security, no patient details are provided by phone.""",
        questions={
            "main_question": "Is your office able to review a new referral request this week?",
            "if_yes": "Thank you. May I send a secure link for your coordinator to review? Fax or email?"
        },
        voicemail_template="""{ORG_NAME} calling to ask if your office can review a new referral request via secure link. 
Please call {CALLBACK_NUMBER} if your referral coordinator can review.""",
        escalation_criteria=[
            "They ask for patient details",
            "They request clinical discussion"
        ],
        allowed_dispositions=[
            Disposition.WORKBOARD_INTEREST_FAX,
            Disposition.WORKBOARD_INTEREST_EMAIL, 
            Disposition.WORKBOARD_NO_CAPACITY,
            Disposition.WORKBOARD_UNCERTAIN_ESCALATE,
            Disposition.VOICEMAIL_LEFT,
            Disposition.ESCALATION_REQUIRED
        ]
    ),

    "PATIENT_CONSENT_REMINDER_V1": ScriptDefinition(
        script_id="PATIENT_CONSENT_REMINDER_V1",
        name="Patient Consent Reminder",
        purpose="Prompt patient to complete consent via secure link",
        triggers=["PATIENT_CONSENT_PENDING"],
        target_entity="PATIENT",
        opening_template="""Hello. This is {ORG_NAME}. 
This is a reminder that an action is needed to continue your referral request. 
For your privacy, I will not discuss any medical details by phone.""",
        questions={
            "main_question": "Have you received the secure link we sent to complete your consent?",
            "if_yes": "Thank you. Can you open it and complete the consent today?",
            "if_no": "I can resend the secure link by text message. Would you like that now?"
        },
        voicemail_template="""This is {ORG_NAME}. A secure link was sent to you for an action needed to continue your referral request. 
Please use the secure link, or call {CALLBACK_NUMBER}.""",
        escalation_criteria=[
            "Patient asks for clinical advice or details"
        ],
        allowed_dispositions=[
            Disposition.PATIENT_CONSENT_WILL_COMPLETE_TODAY,
            Disposition.PATIENT_CONSENT_DELAYED,
            Disposition.RESEND_PATIENT_LINK_SMS,
            Disposition.DECLINE,
            Disposition.VOICEMAIL_LEFT,
            Disposition.ESCALATION_REQUIRED
        ]
    ),

    "PATIENT_DOCUMENT_UPLOAD_REMINDER_V1": ScriptDefinition(
        script_id="PATIENT_DOCUMENT_UPLOAD_REMINDER_V1",
        name="Patient Document Upload Reminder",
        purpose="Prompt patient to upload requested documents via secure link",
        triggers=["PATIENT_DOCUMENTS_MISSING"],
        target_entity="PATIENT",
        opening_template="""Hello. This is {ORG_NAME}. 
An action is needed to continue your referral request: uploading requested documents using a secure link. 
For privacy, no medical details will be discussed by phone.""",
        questions={
            "main_question": "Can you upload the documents today using the secure link?",
            "if_no": "Would you like the secure link resent by text message?"
        },
        voicemail_template="""{ORG_NAME} reminder: please use the secure link sent to you to upload requested documents for your referral request. 
Call {CALLBACK_NUMBER} if you need help accessing the link.""",
        escalation_criteria=[
            "Patient asks for clinical advice or details"
        ],
        allowed_dispositions=[
            Disposition.PATIENT_DOCS_WILL_UPLOAD_TODAY,
            Disposition.RESEND_PATIENT_LINK_SMS,
            Disposition.PATIENT_DOCS_DELAYED,
            Disposition.VOICEMAIL_LEFT,
            Disposition.ESCALATION_REQUIRED
        ]
    ),

    "PATIENT_TASK_ACKNOWLEDGEMENT_V1": ScriptDefinition(
        script_id="PATIENT_TASK_ACKNOWLEDGEMENT_V1",
        name="Patient Task Acknowledgement",
        purpose="Confirm the patient understands there is a pending task; route help if needed",
        triggers=["PATIENT_NON_RESPONSIVE"],
        target_entity="PATIENT",
        opening_template="""Hello. This is {ORG_NAME}. 
This is a reminder that your referral request is waiting for a required action. 
For privacy, I cannot share details by phone.""",
        questions={
            "main_question": "Do you want help completing the next step using the secure link?"
        },
        voicemail_template="""{ORG_NAME} reminder: an action is needed to continue your referral request. 
Please use the secure link previously sent, or call {CALLBACK_NUMBER}.""",
        escalation_criteria=[
            "Patient asks for clinical advice or details"
        ],
        allowed_dispositions=[
            Disposition.PATIENT_REQUESTED_HELP,
            Disposition.PATIENT_DECLINED_HELP,
            Disposition.NO_RESPONSE,
            Disposition.VOICEMAIL_LEFT,
            Disposition.ESCALATION_REQUIRED
        ]
    ),

    "PATIENT_SCHEDULING_NUDGE_V1": ScriptDefinition(
        script_id="PATIENT_SCHEDULING_NUDGE_V1",
        name="Patient Scheduling Nudge",
        purpose="Encourage patient to complete scheduling step through secure link/portal",
        triggers=["PROVIDER_ACCEPTED", "SCHEDULING_PENDING"],
        target_entity="PATIENT",
        opening_template="""Hello. This is {ORG_NAME}. 
Your referral request is ready for the next step. 
For privacy, I cannot share medical details by phone.""",
        questions={
            "main_question": "Have you been able to use the secure link to complete the next step?",
            "if_no": "Would you like the link resent by text message now?"
        },
        voicemail_template="""{ORG_NAME} reminder: please use the secure link sent to you to complete the next step for your referral request. 
Call {CALLBACK_NUMBER} if you need help.""",
        escalation_criteria=[
            "Patient asks for clinical advice or details"
        ],
        allowed_dispositions=[
            Disposition.PATIENT_PROGRESS_CONFIRMED,
            Disposition.RESEND_PATIENT_LINK_SMS,
            Disposition.PATIENT_DELAYED,
            Disposition.VOICEMAIL_LEFT,
            Disposition.ESCALATION_REQUIRED
        ]
    )
}


def get_script(script_id: str) -> ScriptDefinition:
    """Get script definition by ID"""
    if script_id not in SCRIPT_REGISTRY:
        raise ValueError(f"Script {script_id} not found in registry")
    return SCRIPT_REGISTRY[script_id]


def is_script_allowed(script_id: str) -> bool:
    """Check if script ID is in the approved registry"""
    return script_id in SCRIPT_REGISTRY


def get_all_script_ids() -> list[str]:
    """Get list of all approved script IDs"""
    return list(SCRIPT_REGISTRY.keys())
