# MedMatch AI Voice Agent - Script Library

Below is a V1 call script library for Provider and Patient voice agents. All scripts are non-PHI, templated, versioned, and designed for constrained responses (yes/no or limited options). Each script includes: purpose, trigger, talk track, allowed branches, voicemail, escalation criteria, and disposition codes.

## MedMatch Voice Agent Script Library (V1)

### Global Rules (apply to every script)
• Do not state patient name, DOB, diagnosis, treatment details, or appointment specifics.
• Do not ask for PHI or identifiers.
• Always direct to a secure link already delivered (or offer to resend via approved channel).
• If the callee asks "who is the patient?" → respond: "I cannot share patient details by phone. Please use the secure link."
• If conversation becomes open-ended or clinical → escalate to human.

### Standard variables (tokens)
• {ORG_NAME} e.g., "MedMatch"
• {CALLBACK_NUMBER} (non-PHI support line)
• {SECURE_LINK_SENT_CHANNEL} = "email" | "fax" | "text message" (only if already sent)
• {SCRIPT_LANGUAGE} default English
• {OFFICE_ROLE} = "referral coordinator" | "front desk"
• {REFERRER_ORG} optional (safe if it is not patient-specific)

## Provider Scripts (V1)

### 1) PROVIDER_RECEIPT_CONFIRMATION_V1

**Purpose:** Confirm the office received a referral request and can review it via secure link.

**Trigger:** DELIVERY_UNCONFIRMED OR SLA_AT_RISK (provider action pending).

**Allowed responses:** YES / NO / "Send again" / "Fax it" / "Wrong number" / Transfer.

#### Opening
Hello. This is an automated call from {ORG_NAME}.
Your office has a referral request to review in {ORG_NAME}.
I cannot share patient details by phone.
Can I speak with your {OFFICE_ROLE}?

#### If transferred / correct person
Thank you. A referral request is waiting for your review via a secure link.
Have you received the secure link we sent via {SECURE_LINK_SENT_CHANNEL}?

#### Question (constrained)
• **If YES:**
Thank you. Are you able to review it today?
	○ YES → Disposition CONFIRM_RECEIPT_READY_TODAY
	○ NO → Disposition CONFIRM_RECEIPT_NOT_TODAY

• **If NO:**
I can resend the secure link. Which method should we use: fax or email?
	○ "Fax" → Disposition REQUEST_FAX
	○ "Email" → Disposition RESEND_EMAIL
	○ Other/unclear → ESCALATION_REQUIRED

#### Voicemail
This is {ORG_NAME}. A referral request is waiting for your office to review via a secure link.
For security, no patient details are provided by phone.
Please review the secure link already sent, or call {CALLBACK_NUMBER}.

#### Escalate if
• Requests patient details
• Wants clinical discussion
• Unrecognized response or dispute

#### Dispositions
• CONFIRM_RECEIPT_READY_TODAY, CONFIRM_RECEIPT_NOT_TODAY, REQUEST_FAX, RESEND_EMAIL, TRANSFERRED, WRONG_NUMBER, DECLINE, VOICEMAIL_LEFT, NO_ANSWER, CALL_FAILED, ESCALATION_REQUIRED

### 2) PROVIDER_PORTAL_INVITE_REMINDER_V1

**Purpose:** Get the provider to activate portal access to view/referral queue.

**Trigger:** PORTAL_INVITE_UNOPENED OR PORTAL_NOT_ENABLED.

#### Opening
Hello. This is {ORG_NAME}.
Your office has a pending invitation to activate secure access for referral requests.
For security, no patient details are provided by phone.

#### Question
Would you like us to resend the activation link now?

• **YES →**
Thank you. Should we resend by email or fax?
	○ Email → RESEND_ACTIVATION_EMAIL
	○ Fax → RESEND_ACTIVATION_FAX

• **NO →** DECLINE_ACTIVATION

#### Voicemail
{ORG_NAME} calling about a secure portal activation link for referral requests.
Please use the activation link previously sent, or call {CALLBACK_NUMBER}.

#### Escalate if
• "I have questions about the referral/patient" → human

### 3) PROVIDER_FAX_REQUEST_FOLLOWUP_V1

**Purpose:** Confirm the office received a fax with the secure link and knows next step.

**Trigger:** FAX_SENT then DELIVERY_UNCONFIRMED.

#### Opening
Hello. This is {ORG_NAME}.
We recently faxed a secure link to your office for a referral request.
For security, no patient details are provided by phone.

#### Question
Did your office receive the fax with the secure link?

• **YES →**
Thank you. Can your {OFFICE_ROLE} review the request today?
	○ YES → FAX_RECEIVED_REVIEW_TODAY
	○ NO → FAX_RECEIVED_DELAYED

• **NO →**
Thank you. Would you like us to resend the fax now?
	○ YES → RESEND_FAX
	○ NO → DECLINE

#### Voicemail
{ORG_NAME} following up on a faxed secure link for a referral request.
Please review the secure link, or call {CALLBACK_NUMBER}.

### 4) PROVIDER_ENTITLEMENT_ACTIVATION_V1

**Purpose:** Resolve "reachable but not entitled" by sending activation/upgrade link.

**Trigger:** TRIAL_EXPIRED / SUBSCRIPTION_REQUIRED / ENTITLEMENT_LIMITED with action pending.

**Tone:** Neutral, non-coercive.

#### Opening
Hello. This is {ORG_NAME}.
Your office has a referral request waiting. Access to view and act on referral requests requires account activation.
For security, no patient details are provided by phone.

#### Question
Would you like us to send an activation link now?

• **YES →** "Email or fax?" → SEND_ACTIVATION_LINK_EMAIL / SEND_ACTIVATION_LINK_FAX

• **NO →** DECLINE_ACTIVATION

#### If asked "Is this a sales call?"
No. This call is only to support activation so your office can access referral requests securely.

#### Voicemail
{ORG_NAME} calling to support secure access activation for referral requests.
Please use the activation link previously sent, or call {CALLBACK_NUMBER}.

#### Escalate if
• Complaints about billing/contract → human task

### 5) PROVIDER_WORKBOARD_OUTREACH_NONPHI_V1

**Purpose:** Time-boxed outreach to validate if office can consider a referral request via secure link (no PHI).

**Trigger:** Work Board outreach opted-in (48h).

#### Opening
Hello. This is {ORG_NAME}.
We are coordinating a referral request and are contacting offices to see who can review it via a secure link.
For security, no patient details are provided by phone.

#### Question
Is your office able to review a new referral request this week?

• **YES →**
Thank you. May I send a secure link for your coordinator to review? Fax or email?
	○ Fax → WORKBOARD_INTEREST_FAX
	○ Email → WORKBOARD_INTEREST_EMAIL

• **NO →** WORKBOARD_NO_CAPACITY

• **Unsure →** WORKBOARD_UNCERTAIN_ESCALATE

#### Voicemail
{ORG_NAME} calling to ask if your office can review a new referral request via secure link.
Please call {CALLBACK_NUMBER} if your referral coordinator can review.

#### Escalate if
• They ask for patient details
• They request clinical discussion

## Patient Scripts (V1)

### 6) PATIENT_CONSENT_REMINDER_V1

**Purpose:** Prompt patient to complete consent via secure link.

**Trigger:** PATIENT_CONSENT_PENDING.

#### Opening
Hello. This is {ORG_NAME}.
This is a reminder that an action is needed to continue your referral request.
For your privacy, I will not discuss any medical details by phone.

#### Question
Have you received the secure link we sent to complete your consent?

• **YES →**
Thank you. Can you open it and complete the consent today?
	○ YES → PATIENT_CONSENT_WILL_COMPLETE_TODAY
	○ NO → PATIENT_CONSENT_DELAYED

• **NO →**
I can resend the secure link by text message. Would you like that now?
	○ YES → RESEND_PATIENT_LINK_SMS
	○ NO → DECLINE

#### Voicemail
This is {ORG_NAME}. A secure link was sent to you for an action needed to continue your referral request.
Please use the secure link, or call {CALLBACK_NUMBER}.

#### Escalate if
• Patient asks for clinical advice or details → human

### 7) PATIENT_DOCUMENT_UPLOAD_REMINDER_V1

**Purpose:** Prompt patient to upload requested documents via secure link.

**Trigger:** PATIENT_DOCUMENTS_MISSING.

#### Opening
Hello. This is {ORG_NAME}.
An action is needed to continue your referral request: uploading requested documents using a secure link.
For privacy, no medical details will be discussed by phone.

#### Question
Can you upload the documents today using the secure link?

• **YES →** PATIENT_DOCS_WILL_UPLOAD_TODAY

• **NO →**
Would you like the secure link resent by text message?
	○ YES → RESEND_PATIENT_LINK_SMS
	○ NO → PATIENT_DOCS_DELAYED

#### Voicemail
{ORG_NAME} reminder: please use the secure link sent to you to upload requested documents for your referral request.
Call {CALLBACK_NUMBER} if you need help accessing the link.

### 8) PATIENT_TASK_ACKNOWLEDGEMENT_V1

**Purpose:** Confirm the patient understands there is a pending task; route help if needed.

**Trigger:** PATIENT_NON_RESPONSIVE approaching timebox or SLA.

#### Opening
Hello. This is {ORG_NAME}.
This is a reminder that your referral request is waiting for a required action.
For privacy, I cannot share details by phone.

#### Question
Do you want help completing the next step using the secure link?

• **YES →** PATIENT_REQUESTED_HELP (create human support task)

• **NO →** PATIENT_DECLINED_HELP

• **No answer →** NO_RESPONSE

#### Voicemail
{ORG_NAME} reminder: an action is needed to continue your referral request.
Please use the secure link previously sent, or call {CALLBACK_NUMBER}.

### 9) PATIENT_SCHEDULING_NUDGE_V1 (Optional, non-booking)

**Purpose:** Encourage patient to complete scheduling step through secure link/portal.

**Trigger:** Provider accepted; scheduling pending.

#### Opening
Hello. This is {ORG_NAME}.
Your referral request is ready for the next step.
For privacy, I cannot share medical details by phone.

#### Question
Have you been able to use the secure link to complete the next step?

• **YES →** PATIENT_PROGRESS_CONFIRMED

• **NO →**
Would you like the link resent by text message now?
	○ YES → RESEND_PATIENT_LINK_SMS
	○ NO → PATIENT_DELAYED

#### Voicemail
{ORG_NAME} reminder: please use the secure link sent to you to complete the next step for your referral request.
Call {CALLBACK_NUMBER} if you need help.

## Standard Escalation Triggers (All Scripts)

Escalate to a human task immediately if any of the following occur:
• Requests PHI or patient identity
• Clinical questions or advice requested
• Billing disputes or contractual complaints (provider)
• Threats, harassment, or legal complaints
• Unrecognized/ambiguous responses
• "Wrong party" / identity mismatch

## Standard Outcome Event Payload (for every disposition)

All scripts map to a single deterministic event envelope:

```json
{
  "event_type": "VOICE_OUTCOME",
  "referral_id": "uuid",
  "call_id": "uuid",
  "script_id": "PROVIDER_RECEIPT_CONFIRMATION_V1",
  "attempt_number": 1,
  "disposition": "REQUEST_FAX",
  "connected": true,
  "voicemail_left": false,
  "escalation_required": false,
  "timestamp": "date-time",
  "audit": {
    "agent_version": "voice-agent-x.y.z",
    "transcript_hash": "sha256:...",
    "recording_enabled": false
  }
}
```

---

**If you want, I can also provide:**
• A Script Registry JSON (machine-readable list of scripts + allowed dispositions)
• A disposition-to-task mapping (what Mladen's layer does for each outcome)
• A shorter "office-friendly" phrasing set tailored to specialty practices vs imaging centers vs wound clinics
