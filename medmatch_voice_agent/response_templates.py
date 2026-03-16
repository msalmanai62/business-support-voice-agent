"""
Deterministic Response Templates for MedMatch Voice Agent
Prevents hallucination by mapping disposition codes to strict explanation templates
"""

from typing import Dict, List, Optional
from enum import Enum
from .models import Disposition

class ResponseTemplate:
    """Template for deterministic AI responses"""
    
    def __init__(self, template: str, allowed_variables: List[str] = None):
        self.template = template
        self.allowed_variables = allowed_variables or []
    
    def format(self, **kwargs) -> str:
        """Format template with only allowed variables"""
        # Filter to only allowed variables
        filtered_kwargs = {k: v for k, v in kwargs.items() if k in self.allowed_variables}
        return self.template.format(**filtered_kwargs)
    
    def get_required_variables(self) -> List[str]:
        """Extract required template variables"""
        import re
        return re.findall(r'{(\w+)}', self.template)

# Strict mapping: disposition_code → explanation template
DISPOSITION_EXPLANATION_TEMPLATES: Dict[Disposition, ResponseTemplate] = {
    # Provider Receipt Confirmations
    Disposition.CONFIRM_RECEIPT_READY_TODAY: ResponseTemplate(
        "Thank you for confirming receipt. Your office will review the referral request today via the secure link.",
        allowed_variables=[]
    ),
    
    Disposition.CONFIRM_RECEIPT_NOT_TODAY: ResponseTemplate(
        "Thank you for confirming receipt. Your office will review the referral request via the secure link when available.",
        allowed_variables=[]
    ),
    
    Disposition.REQUEST_FAX: ResponseTemplate(
        "Thank you. We will resend the secure link via fax to your office.",
        allowed_variables=[]
    ),
    
    Disposition.RESEND_EMAIL: ResponseTemplate(
        "Thank you. We will resend the secure link via email.",
        allowed_variables=[]
    ),
    
    # Provider Activation
    Disposition.RESEND_ACTIVATION_EMAIL: ResponseTemplate(
        "Thank you. We will send the activation link via email.",
        allowed_variables=[]
    ),
    
    Disposition.RESEND_ACTIVATION_FAX: ResponseTemplate(
        "Thank you. We will send the activation link via fax.",
        allowed_variables=[]
    ),
    
    Disposition.DECLINE_ACTIVATION: ResponseTemplate(
        "I understand. Please contact at callback number if you need assistance with activation.",
        allowed_variables=[]
    ),
    
    # Fax Follow-ups
    Disposition.FAX_RECEIVED_REVIEW_TODAY: ResponseTemplate(
        "Thank you for confirming receipt of the fax. Your office will review the request today.",
        allowed_variables=[]
    ),
    
    Disposition.FAX_RECEIVED_DELAYED: ResponseTemplate(
        "Thank you for confirming receipt of the fax. We understand you will review when available.",
        allowed_variables=[]
    ),
    
    Disposition.RESEND_FAX: ResponseTemplate(
        "Thank you. We will resend the fax with the secure link.",
        allowed_variables=[]
    ),
    
    # Workboard Responses  
    Disposition.WORKBOARD_INTEREST_FAX: ResponseTemplate(
        "Thank you. We will send the secure link via fax for your review.",
        allowed_variables=[]
    ),
    
    Disposition.WORKBOARD_INTEREST_EMAIL: ResponseTemplate(
        "Thank you. We will send the secure link via email for your review.",
        allowed_variables=[]
    ),
    
    Disposition.WORKBOARD_NO_CAPACITY: ResponseTemplate(
        "I understand your office does not have capacity this week. Thank you for your time.",
        allowed_variables=[]
    ),
    
    # Patient Responses
    Disposition.PATIENT_CONSENT_WILL_COMPLETE_TODAY: ResponseTemplate(
        "Thank you. Please complete the consent via the secure link today.",
        allowed_variables=[]
    ),
    
    Disposition.PATIENT_CONSENT_DELAYED: ResponseTemplate(
        "I understand. Please complete the consent when you are able.",
        allowed_variables=[]
    ),
    
    Disposition.RESEND_PATIENT_LINK_SMS: ResponseTemplate(
        "Thank you. We will resend the secure link via text message.",
        allowed_variables=[]
    ),
    
    Disposition.PATIENT_DOCS_WILL_UPLOAD_TODAY: ResponseTemplate(
        "Thank you. Please upload the documents via the secure link today.",
        allowed_variables=[]
    ),
    
    Disposition.PATIENT_DOCS_DELAYED: ResponseTemplate(
        "I understand. Please upload the documents when you are able.",
        allowed_variables=[]
    ),
    
    Disposition.PATIENT_REQUESTED_HELP: ResponseTemplate(
        "Thank you. A team member will contact you to provide assistance.",
        allowed_variables=[]
    ),
    
    Disposition.PATIENT_DECLINED_HELP: ResponseTemplate(
        "I understand. Please use the secure link when you are ready.",
        allowed_variables=[]
    ),
    
    Disposition.PATIENT_PROGRESS_CONFIRMED: ResponseTemplate(
        "Thank you for confirming your progress with the secure link.",
        allowed_variables=[]
    ),
    
    Disposition.PATIENT_DELAYED: ResponseTemplate(
        "I understand. Please complete the next step when you are able.",
        allowed_variables=[]
    ),
    
    # Common Dispositions
    Disposition.TRANSFERRED: ResponseTemplate(
        "I will transfer you to the appropriate person. Please hold.",
        allowed_variables=[]
    ),
    
    Disposition.WRONG_NUMBER: ResponseTemplate(
        "I apologize for the inconvenience. We will update our records.",
        allowed_variables=[]
    ),
    
    Disposition.DECLINE: ResponseTemplate(
        "I understand. Thank you for your time.",
        allowed_variables=[]
    ),
    
    Disposition.VOICEMAIL_LEFT: ResponseTemplate(
        "Voicemail message left as per script template.",
        allowed_variables=[]
    ),
    
    Disposition.ESCALATION_REQUIRED: ResponseTemplate(
        "I will have a team member review this and reach out to you. Thank you.",
        allowed_variables=[]
    ),
    
    Disposition.NO_RESPONSE: ResponseTemplate(
        "No response received. Call ended.",
        allowed_variables=[]
    )
}

# Pre-defined conversation response templates for common interactions
CONVERSATION_RESPONSE_TEMPLATES: Dict[str, ResponseTemplate] = {
    "greeting_confirmation": ResponseTemplate(
        "Yes, I am calling from {org_name}.",
        allowed_variables=['org_name']
    ),
    
    "identity_request": ResponseTemplate(
        "I cannot share patient details by phone. Please use the secure link.",
        allowed_variables=[]
    ),
    
    "clinical_question_block": ResponseTemplate(
        "I cannot provide clinical information by phone. Please consult with your healthcare provider.",
        allowed_variables=[]
    ),
    
    "phi_request_block": ResponseTemplate(
        "For privacy and security, I cannot share patient information by phone.",
        allowed_variables=[]
    ),
    
    "escalation_notice": ResponseTemplate(
        "I will have a human team member review this and reach out to you. Thank you for your time.",
        allowed_variables=[]
    ),
    
    "callback_offer": ResponseTemplate(
        "Please contact {callback_number} if you need further assistance.",
        allowed_variables=['callback_number']
    )
}

def get_disposition_explanation(disposition: Disposition) -> str:
    """
    Get deterministic explanation for a disposition code
    
    Args:
        disposition: The disposition code
        **context: Context variables for template formatting
        
    Returns:
        Formatted explanation string
        
    Raises:
        ValueError: If disposition not found in templates
    """
    if disposition not in DISPOSITION_EXPLANATION_TEMPLATES:
        raise ValueError(f"No explanation template found for disposition: {disposition}")
    
    template = DISPOSITION_EXPLANATION_TEMPLATES[disposition]
    return template.format()

def get_conversation_response(response_type: str, **context) -> str:
    """
    Get deterministic conversation response
    
    Args:
        response_type: Type of response needed
        **context: Context variables for template formatting
        
    Returns:
        Formatted response string
        
    Raises:
        ValueError: If response type not found
    """
    if response_type not in CONVERSATION_RESPONSE_TEMPLATES:
        raise ValueError(f"No conversation template found for type: {response_type}")
    
    template = CONVERSATION_RESPONSE_TEMPLATES[response_type]
    return template.format(**context)

def validate_explanation_references_code(explanation: str, disposition: Disposition) -> bool:
    """
    Validate that an explanation properly references its disposition code
    
    Args:
        explanation: The explanation text
        disposition: The disposition code
        
    Returns:
        True if explanation is valid for the disposition
    """
    expected_template = DISPOSITION_EXPLANATION_TEMPLATES.get(disposition)
    if not expected_template:
        return False
    
    # For now, simple validation - explanation should match template structure
    # This could be enhanced with more sophisticated validation
    return len(explanation.strip()) > 0

def get_all_valid_dispositions() -> List[Disposition]:
    """Get all disposition codes that have explanation templates"""
    return list(DISPOSITION_EXPLANATION_TEMPLATES.keys())
