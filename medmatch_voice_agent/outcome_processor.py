"""
AWS Lambda Handler for Processing VOICE_OUTCOME Callbacks
Receives VOICE_OUTCOME events from LiveKit agents and processes them
"""

import json
import logging
import os
import requests
from datetime import datetime
from typing import Dict, Any, Optional
from decimal import Decimal

import boto3

from .models import VoiceOutcome, Disposition, AuditInfo
from .db_operations import VoiceAgentDB

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Environment configuration
CALL_ATTEMPTS_TABLE = os.environ.get('CALL_ATTEMPTS_TABLE', '')
AUDIT_LOG_TABLE = os.environ.get('AUDIT_LOG_TABLE', '')
DNC_LIST_TABLE = os.environ.get('DNC_LIST_TABLE', '')
SQS_QUEUE_URL = os.environ.get('SQS_QUEUE_URL', '')
ENVIRONMENT = os.environ.get('ENVIRONMENT', 'dev')

# Initialize database client
db = VoiceAgentDB()
if CALL_ATTEMPTS_TABLE and AUDIT_LOG_TABLE and DNC_LIST_TABLE:
    db.initialize_tables(CALL_ATTEMPTS_TABLE, AUDIT_LOG_TABLE, DNC_LIST_TABLE)

# AWS SSM client for parameter retrieval
ssm_client = boto3.client('ssm')

def convert_decimals_to_numbers(obj):
    """Recursively convert Decimal objects in a dictionary to numbers"""
    if isinstance(obj, dict):
        return {k: convert_decimals_to_numbers(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [convert_decimals_to_numbers(v) for v in obj]
    elif isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    else:
        return obj

def parse_audit_info(audit_data: Any) -> Optional[AuditInfo]:
    """Parse audit data from JSON into AuditInfo object"""
    if not audit_data:
        return None
    
    if isinstance(audit_data, dict):
        return AuditInfo(
            agent_version=audit_data.get('agent_version', 'unknown'),
            transcript_hash=audit_data.get('transcript_hash', ''),
            recording_enabled=audit_data.get('recording_enabled', False)
        )
    elif isinstance(audit_data, AuditInfo):
        return audit_data
    else:
        logger.warning(f"Unexpected audit data type: {type(audit_data)}")
        return None

def get_parameter(parameter_name: str) -> str:
    """Get parameter from AWS Systems Manager Parameter Store"""
    try:
        response = ssm_client.get_parameter(Name=parameter_name, WithDecryption=True)
        return response['Parameter']['Value']
    except Exception as e:
        logger.error(f"Failed to get parameter {parameter_name}: {e}")
        raise

def send_voice_outcome(outcome: VoiceOutcome, webhook_url: Optional[str] = None) -> bool:
    """
    Send voice outcome to Mladen's webhook with retries
    Returns True if successful, False otherwise
    """
    if not webhook_url:
        try:
            webhook_url = get_parameter('/medmatch/voice-agent/webhook-url')
        except Exception as e:
            logger.error(f"Failed to get webhook URL from SSM: {e}")
            return False
    
    if not webhook_url:
        logger.warning("No webhook URL configured, skipping voice outcome delivery")
        return True
    
    try:
        payload = outcome.to_json()
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': f'MedMatch-Voice-Agent/{ENVIRONMENT}',
            'X-Correlation-ID': outcome.correlation_id
        }
        
        # Retry logic: 3 attempts with exponential backoff
        max_retries = 3
        for attempt in range(max_retries):
            try:
                logger.info(f"Sending voice outcome to webhook (attempt {attempt + 1}/{max_retries})")
                
                # response = requests.post(
                #     webhook_url,
                #     data=payload,
                #     headers=headers,
                #     timeout=30
                # )
                
                # if response.status_code == 200:
                #     logger.info(f"Voice outcome delivered successfully: {outcome.correlation_id}")
                #     return True
                # else:
                #     logger.warning(f"Webhook returned {response.status_code}: {response.text}")
                    
            except requests.exceptions.Timeout:
                logger.warning(f"Webhook timeout on attempt {attempt + 1}")
            except requests.exceptions.RequestException as e:
                logger.warning(f"Webhook request failed on attempt {attempt + 1}: {e}")
            
            if attempt < max_retries - 1:
                wait_time = 2 ** attempt  # Exponential backoff: 1, 2, 4 seconds
                logger.info(f"Retrying in {wait_time} seconds...")
                import time
                time.sleep(wait_time)
        
        logger.error(f"Failed to deliver voice outcome after {max_retries} attempts")
        return False
        
    except Exception as e:
        logger.error(f"Unexpected error sending voice outcome: {e}")
        return False

def should_retry_call(outcome: VoiceOutcome) -> bool:
    """
    Determine if a call should be retried based on disposition
    According to the architecture document retry logic flow
    """
    # Retry-eligible dispositions - calls that didn't reach a person or conclusion
    retry_dispositions = [
        Disposition.NO_ANSWER,
        Disposition.VOICEMAIL_LEFT,
        Disposition.NO_RESPONSE,
        Disposition.CALL_FAILED  # Technical failures should be retried
    ]
    return outcome.disposition in retry_dispositions

def should_add_to_dnc_list(outcome: VoiceOutcome) -> bool:
    """
    Determine if phone number should be added to Do Not Call list
    Based on disposition indicating clear rejection or wrong number
    """
    dnc_dispositions = [
        Disposition.WRONG_NUMBER,  # Incorrect number, don't call again
        Disposition.DECLINE,       # Explicit rejection
    ]
    return outcome.disposition in dnc_dispositions

def is_successful_outcome(outcome: VoiceOutcome) -> bool:
    """
    Determine if the outcome represents a successful interaction
    These outcomes don't require retries and represent task completion
    """
    successful_dispositions = [
        # Provider successful outcomes
        Disposition.CONFIRM_RECEIPT_READY_TODAY,
        Disposition.CONFIRM_RECEIPT_NOT_TODAY,
        Disposition.REQUEST_FAX,
        Disposition.RESEND_EMAIL,
        Disposition.RESEND_ACTIVATION_EMAIL,
        Disposition.RESEND_ACTIVATION_FAX,
        Disposition.DECLINE_ACTIVATION,
        Disposition.RESEND_FAX,
        Disposition.FAX_RECEIVED_REVIEW_TODAY,
        Disposition.FAX_RECEIVED_DELAYED,
        Disposition.SEND_ACTIVATION_LINK_EMAIL,
        Disposition.SEND_ACTIVATION_LINK_FAX,
        Disposition.WORKBOARD_INTEREST_FAX,
        Disposition.WORKBOARD_INTEREST_EMAIL,
        Disposition.WORKBOARD_NO_CAPACITY,
        
        # Patient successful outcomes
        Disposition.PATIENT_CONSENT_WILL_COMPLETE_TODAY,
        Disposition.PATIENT_CONSENT_DELAYED,
        Disposition.RESEND_PATIENT_LINK_SMS,
        Disposition.PATIENT_DOCS_WILL_UPLOAD_TODAY,
        Disposition.PATIENT_DOCS_DELAYED,
        Disposition.PATIENT_REQUESTED_HELP,
        Disposition.PATIENT_DECLINED_HELP,
        Disposition.PATIENT_PROGRESS_CONFIRMED,
        Disposition.PATIENT_DELAYED,
        
        # Common successful outcomes
        Disposition.TRANSFERRED,  # Successfully transferred to correct person
    ]
    return outcome.disposition in successful_dispositions

def requires_escalation(outcome: VoiceOutcome) -> bool:
    """
    Determine if the outcome requires human escalation
    """
    escalation_dispositions = [
        Disposition.ESCALATION_REQUIRED,
        Disposition.WORKBOARD_UNCERTAIN_ESCALATE,
    ]
    return (outcome.disposition in escalation_dispositions or 
            outcome.escalation_required)

def lambda_handler(event, context):
    """
    Lambda handler for processing VOICE_OUTCOME callbacks from LiveKit agents
    """
    logger.info(f"Processing VOICE_OUTCOME callback: {json.dumps(event)}")
    
    try:
        # Handle both direct invocation and HTTP API Gateway format
        if 'body' in event:
            # API Gateway format
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            # Direct invocation format
            body = event
        
        # Validate event structure
        if body.get('event_type') != 'VOICE_OUTCOME_CALLBACK':
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Invalid event type'})
            }
        
        if 'outcome' not in body:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Missing outcome data'})
            }
        
        # Parse the VOICE_OUTCOME
        outcome_data = body['outcome']
        
        # Parse audit data properly
        audit_info = parse_audit_info(outcome_data.get('audit'))
        
        outcome = VoiceOutcome(
            event_type=outcome_data['event_type'],
            correlation_id=outcome_data['correlation_id'],
            referral_id=outcome_data['referral_id'],
            script_id=outcome_data['script_id'],
            attempt_number=outcome_data['attempt_number'],
            disposition=Disposition(outcome_data['disposition']),
            connected=outcome_data['connected'],
            voicemail_left=outcome_data['voicemail_left'],
            escalation_required=outcome_data['escalation_required'],
            timestamp=outcome_data['timestamp'],
            audit=audit_info
        )
        
        logger.info(f"Processing VOICE_OUTCOME: {outcome.correlation_id} - {outcome.disposition.value}")
        
        # Update DynamoDB with final outcome
        db.record_voice_outcome(outcome)
        
        # Record final call attempt status
        db.record_call_attempt_from_outcome(outcome)
        
        # Log audit event for voice outcome
        db.log_audit_event(
            event_type='VOICE_OUTCOME_RECEIVED',
            correlation_id=outcome.correlation_id,
            details={
                'disposition': outcome.disposition.value,
                'connected': outcome.connected,
                'voicemail_left': outcome.voicemail_left,
                'escalation_required': outcome.escalation_required,
                'attempt_number': outcome.attempt_number
            }
        )
        
        # Get original call attempt data for policy decisions
        attempts_record = db.get_call_attempts(outcome.correlation_id)
        if not attempts_record:
            logger.warning(f"No call attempt record found for {outcome.correlation_id}")
        
        # Process outcome based on disposition category
        processing_results = {}
        
        # 1. Handle DNC list additions
        if should_add_to_dnc_list(outcome):
            logger.info(f"Adding phone number to DNC list: {outcome.disposition.value}")
            phone_number = attempts_record.get('phone_e164') if attempts_record else 'unknown'
            if phone_number != 'unknown':
                dnc_success = db.add_to_dnc_list(
                    phone_number, 
                    reason=outcome.disposition.value
                )
                processing_results['dnc_added'] = dnc_success
                
                # Log DNC addition
                db.log_audit_event(
                    event_type='DNC_ADDED',
                    correlation_id=outcome.correlation_id,
                    details={
                        'phone_e164': phone_number,
                        'reason': outcome.disposition.value,
                        'success': dnc_success
                    }
                )
                
                if dnc_success:
                    logger.info(f"Phone {phone_number} added to DNC list")
                else:
                    logger.error(f"Failed to add {phone_number} to DNC list")
        
        # 2. Handle escalations
        if requires_escalation(outcome):
            logger.info(f"Escalation required: {outcome.disposition.value}")
            escalation_success = handle_escalation(outcome, attempts_record)
            processing_results['escalation_handled'] = escalation_success
        
        # 3. Handle successful outcomes (no retry needed)
        elif is_successful_outcome(outcome):
            logger.info(f"Successful outcome: {outcome.disposition.value}")
            # Update final call attempt status as successful
            db.record_call_attempt_by_correlation_id(
                outcome.correlation_id,
                "COMPLETED_SUCCESS",
                f"Final disposition: {outcome.disposition.value}"
            )
            processing_results['completion_status'] = 'success'
        
        # 4. Handle retry-eligible outcomes
        elif should_retry_call(outcome) and attempts_record:
            logger.info(f"Checking retry eligibility for disposition: {outcome.disposition.value}")
            
            # Check if we should retry based on policy
            if (outcome.attempt_number < attempts_record['max_attempts'] and
                not db.is_timebox_expired(attempts_record)):
                
                # Schedule retry with a short SQS delay (1 minute for quick processing)
                # The retry interval enforcement is based on time since FIRST attempt, not SQS delay
                sqs_delay_minutes = 1  # Quick processing delay
                success = schedule_retry_from_outcome(outcome, delay_minutes=sqs_delay_minutes)
                
                if success:
                    retry_interval_minutes = attempts_record['retry_interval_minutes']
                    logger.info(f"Retry scheduled for {outcome.correlation_id} in {sqs_delay_minutes} minutes (retry interval: {retry_interval_minutes} min since first attempt)")
                    processing_results['retry_scheduled'] = True
                    processing_results['retry_delay'] = sqs_delay_minutes
                    processing_results['retry_interval'] = retry_interval_minutes
                else:
                    logger.error(f"Failed to schedule retry for {outcome.correlation_id}")
                    processing_results['retry_scheduled'] = False
            else:
                logger.info(f"No retry: exceeded policy limits for {outcome.correlation_id}")
                # Send timebox expired outcome
                send_timebox_expired_final_outcome(outcome)
                processing_results['completion_status'] = 'timebox_expired'
        
        # 5. Handle other outcomes (neither retry nor success - e.g., technical failures)
        else:
            logger.info(f"Final outcome (no retry): {outcome.disposition.value}")
            db.record_call_attempt_by_correlation_id(
                outcome.correlation_id,
                "COMPLETED_FINAL",
                f"Final disposition: {outcome.disposition.value}"
            )
            processing_results['completion_status'] = 'final'
        
        # Send final outcome to Mladen's system via webhook
        webhook_success = send_voice_outcome(outcome)
        processing_results['webhook_delivered'] = webhook_success
        
        if webhook_success:
            logger.info(f"VOICE_OUTCOME webhook delivered successfully: {outcome.correlation_id}")
        else:
            logger.error(f"Failed to deliver VOICE_OUTCOME webhook: {outcome.correlation_id}")
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'VOICE_OUTCOME processed successfully',
                'correlation_id': outcome.correlation_id,
                'disposition': outcome.disposition.value,
                'webhook_delivered': webhook_success
            })
        }
        
    except Exception as e:
        logger.error(f"Error processing VOICE_OUTCOME callback: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': 'Internal server error',
                'message': str(e)
            })
        }

def schedule_retry_from_outcome(outcome: VoiceOutcome, delay_minutes: int=1) -> bool:
    """
    Schedule a retry call based on the VOICE_OUTCOME
    This recreates the original VOICE_TRIGGER with incremented attempt number
    """
    try:
        sqs_client = boto3.client('sqs')
        
        if not SQS_QUEUE_URL:
            logger.error("SQS queue URL not configured")
            return False
        
        # Get the original attempt record to reconstruct the trigger
        attempts_record = db.get_call_attempts(outcome.correlation_id)
        if not attempts_record:
            logger.error(f"Cannot find original attempt record for {outcome.correlation_id}")
            return False
        
        # Ensure all values are JSON serializable (convert any remaining Decimals)
        attempts_record = convert_decimals_to_numbers(attempts_record)
        
        # Reconstruct the VOICE_TRIGGER for retry using stored original data
        retry_trigger = {
            "event_type": "VOICE_TRIGGER",
            "correlation_id": outcome.correlation_id,
            "referral_id": outcome.referral_id,
            "trigger_source": attempts_record.get('trigger_source', 'RETRY'),
            "contact": {
                "entity_type": attempts_record.get('entity_type', 'PROVIDER'),
                "phone_e164": attempts_record['phone_e164'],
                "call_window": attempts_record['call_window'],
                "timezone": attempts_record['timezone']
            },
            "script_id": outcome.script_id,
            "context": {
                "org_name": attempts_record.get('org_name', 'MedMatch'),
                "callback_number": attempts_record.get('callback_number', '+18005550000'),
                "secure_link_sent_channel": attempts_record.get('secure_link_sent_channel', 'fax'),
                "office_role": attempts_record.get('office_role', 'referral coordinator'),
                "referrer_org": attempts_record.get('referrer_org', '')
            },
            "policy": {
                "max_attempts": attempts_record['max_attempts'],
                "retry_interval_minutes": attempts_record['retry_interval_minutes'],
                "timebox_hours": attempts_record['timebox_hours']
            },
            "attempt_number": outcome.attempt_number + 1,
            "sip_trunk_id": attempts_record.get('sip_trunk_id', '')
        }
        
        response = sqs_client.send_message(
            QueueUrl=SQS_QUEUE_URL,
            MessageBody=json.dumps(retry_trigger),
            DelaySeconds=delay_minutes * 60,
            MessageAttributes={
                'retry_attempt': {
                    'StringValue': str(retry_trigger['attempt_number']),
                    'DataType': 'Number'
                },
                'correlation_id': {
                    'StringValue': retry_trigger['correlation_id'],
                    'DataType': 'String'
                },
                'source': {
                    'StringValue': 'outcome_processor',
                    'DataType': 'String'
                }
            }
        )
        
        logger.info(f"Retry scheduled: {retry_trigger['correlation_id']} attempt {retry_trigger['attempt_number']} in {delay_minutes} minutes")
        return True
        
    except Exception as e:
        logger.error(f"Failed to schedule retry: {e}")
        return False

def handle_escalation(outcome: VoiceOutcome, attempts_record: Dict[str, Any]) -> bool:
    """
    Handle escalation outcomes by flagging for human review
    According to architecture: escalations create human tasks in Mladen's system
    """
    try:
        # Log escalation event
        db.log_audit_event(
            event_type='ESCALATION_FLAGGED',
            correlation_id=outcome.correlation_id,
            details={
                'disposition': outcome.disposition.value,
                'escalation_reason': outcome.disposition.value,
                'attempt_number': outcome.attempt_number,
                'connected': outcome.connected,
                'script_id': outcome.script_id
            }
        )
        
        # Update call attempt record with escalation status
        db.record_call_attempt_by_correlation_id(
            outcome.correlation_id,
            "ESCALATED",
            f"Escalation required: {outcome.disposition.value}"
        )
        
        # Create escalation-flagged outcome to send to Mladen's system
        # The escalation_required flag tells Mladen's system to create human task
        escalation_outcome = VoiceOutcome(
            event_type="VOICE_OUTCOME",
            correlation_id=outcome.correlation_id,
            referral_id=outcome.referral_id,
            script_id=outcome.script_id,
            attempt_number=outcome.attempt_number,
            disposition=outcome.disposition,  # Keep original disposition
            connected=outcome.connected,
            voicemail_left=outcome.voicemail_left,
            escalation_required=True,  # Always true for escalations
            timestamp=outcome.timestamp,
            audit=outcome.audit
        )
        
        # Record escalation outcome in database
        db.record_voice_outcome(escalation_outcome)
        
        # Send escalation outcome to webhook (Mladen's system will create human task)
        webhook_success = send_voice_outcome(escalation_outcome)
        
        if webhook_success:
            logger.info(f"Escalation outcome sent successfully: {outcome.correlation_id}")
        else:
            logger.error(f"Failed to send escalation outcome: {outcome.correlation_id}")
        
        return webhook_success
        
    except Exception as e:
        logger.error(f"Failed to handle escalation: {e}")
        return False

def send_timebox_expired_final_outcome(original_outcome: VoiceOutcome) -> bool:
    """Send final timebox expired outcome when no more retries are allowed"""
    try:
        # Create a final outcome indicating timebox expiration
        final_outcome = VoiceOutcome(
            event_type="VOICE_OUTCOME",
            correlation_id=original_outcome.correlation_id,
            referral_id=original_outcome.referral_id,
            script_id=original_outcome.script_id,
            attempt_number=original_outcome.attempt_number,
            disposition=Disposition.NO_ANSWER,  # Use NO_ANSWER as the final disposition
            connected=False,
            voicemail_left=False,
            escalation_required=False,
            timestamp=datetime.utcnow().isoformat() + "Z",
            audit=original_outcome.audit
        )
        
        # Record in database
        db.record_voice_outcome(final_outcome)
        
        # Update call attempt record
        db.record_call_attempt_by_correlation_id(
            original_outcome.correlation_id, 
            "TIMEBOX_EXPIRED", 
            "Maximum attempts reached or timebox expired"
        )
        
        # Send to webhook
        return send_voice_outcome(final_outcome)
        
    except Exception as e:
        logger.error(f"Failed to send timebox expired outcome: {e}")
        return False

# For testing the Lambda function locally
if __name__ == "__main__":
    # Sample test event
    test_event = {
        "event_type": "VOICE_OUTCOME_CALLBACK",
        "outcome": {
            "event_type": "VOICE_OUTCOME",
            "correlation_id": "test-outcome-123",
            "referral_id": "ref-456",
            "script_id": "PROVIDER_RECEIPT_CONFIRMATION_V1",
            "attempt_number": 1,
            "disposition": "CONFIRM_RECEIPT_READY_TODAY",
            "connected": True,
            "voicemail_left": False,
            "escalation_required": False,
            "timestamp": "2026-03-05T22:21:00Z",
            "audit": {
                "agent_version": "voice-agent-1.0.0",
                "transcript_hash": "abc123hash",
                "recording_enabled": False
            }
        }
    }
    
    result = lambda_handler(test_event, {})
    print(json.dumps(result, indent=2))
