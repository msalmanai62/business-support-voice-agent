"""
AWS Lambda Handler for Processing VOICE_OUTCOME Callbacks
Receives VOICE_OUTCOME events from LiveKit agents and processes them
"""

import json
import logging
import os
from datetime import datetime
from typing import Dict, Any

import boto3

from .models import VoiceOutcome, Disposition
from .db_operations import VoiceAgentDB
from .lambda_handler import send_voice_outcome, schedule_retry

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

def should_retry_call(outcome: VoiceOutcome) -> bool:
    """
    Determine if a call should be retried based on disposition
    According to the architecture: NO_ANSWER and VOICEMAIL_LEFT trigger retries
    """
    retry_dispositions = [
        Disposition.NO_ANSWER,
        Disposition.VOICEMAIL_LEFT
    ]
    return outcome.disposition in retry_dispositions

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
            audit=outcome_data.get('audit')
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
        
        # Check if we should retry the call
        if should_retry_call(outcome):
            logger.info(f"Checking retry eligibility for disposition: {outcome.disposition.value}")
            
            # Get the original trigger data to check retry policy
            attempts_record = db.get_call_attempts(outcome.correlation_id)
            
            if attempts_record:
                # Check if we should retry based on policy
                if (outcome.attempt_number < attempts_record['max_attempts'] and
                    not db.is_timebox_expired(attempts_record)):
                    
                    # Schedule retry
                    retry_delay = attempts_record['retry_interval_minutes']
                    success = schedule_retry_from_outcome(outcome, retry_delay)
                    
                    if success:
                        logger.info(f"Retry scheduled for {outcome.correlation_id} in {retry_delay} minutes")
                    else:
                        logger.error(f"Failed to schedule retry for {outcome.correlation_id}")
                else:
                    logger.info(f"No retry: exceeded policy limits for {outcome.correlation_id}")
                    # Send timebox expired outcome
                    send_timebox_expired_final_outcome(outcome)
        
        # Send final outcome to Mladen's system via webhook
        webhook_success = send_voice_outcome(outcome)
        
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

def schedule_retry_from_outcome(outcome: VoiceOutcome, delay_minutes: int) -> bool:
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
        
        # Reconstruct the VOICE_TRIGGER for retry
        retry_trigger = {
            "event_type": "VOICE_TRIGGER",
            "correlation_id": outcome.correlation_id,
            "referral_id": outcome.referral_id,
            "trigger_source": attempts_record.get('trigger_source', 'RETRY'),
            "contact": {
                "entity_type": "PROVIDER",  # Assume provider for now
                "phone_e164": attempts_record['phone_e164'],
                "call_window": attempts_record['call_window'],
                "timezone": attempts_record['timezone']
            },
            "script_id": outcome.script_id,
            "context": {
                "org_name": "MedMatch",
                "callback_number": "+18005550000",  # Default callback
                "secure_link_sent_channel": "fax",
                "office_role": "referral coordinator"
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
