"""
AWS Lambda Handler for MedMatch Voice Agent
Consumes SQS messages and dispatches LiveKit agent jobs for outbound calls
"""

import asyncio
import json
import logging
import os
import random
import string
import requests
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional
import pytz

import boto3

from livekit import api

from .models import VoiceTrigger, VoiceOutcome, AuditInfo, Disposition
from .script_registry import is_script_allowed
from .db_operations import VoiceAgentDB

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# AWS clients
ssm_client = boto3.client('ssm')
secrets_client = boto3.client('secretsmanager')
sqs_client = boto3.client('sqs')

# LiveKit configuration
LIVEKIT_URL = os.environ.get('LIVEKIT_URL', '')
LIVEKIT_API_KEY = os.environ.get('LIVEKIT_API_KEY', '')
LIVEKIT_API_SECRET = os.environ.get('LIVEKIT_API_SECRET', '')

# Environment configuration
SQS_QUEUE_URL = os.environ.get('SQS_QUEUE_URL', '')
CALL_ATTEMPTS_TABLE = os.environ.get('CALL_ATTEMPTS_TABLE', '')
AUDIT_LOG_TABLE = os.environ.get('AUDIT_LOG_TABLE', '')
DNC_LIST_TABLE = os.environ.get('DNC_LIST_TABLE', '')
ENVIRONMENT = os.environ.get('ENVIRONMENT', 'dev')

# Initialize database client
db = VoiceAgentDB()
if CALL_ATTEMPTS_TABLE and AUDIT_LOG_TABLE and DNC_LIST_TABLE:
    db.initialize_tables(CALL_ATTEMPTS_TABLE, AUDIT_LOG_TABLE, DNC_LIST_TABLE)

def get_secret(secret_name: str) -> str:
    """Get secret from AWS Secrets Manager"""
    try:
        response = secrets_client.get_secret_value(SecretId=secret_name)
        return response['SecretString']
    except Exception as e:
        logger.error(f"Failed to get secret {secret_name}: {e}")
        raise

def get_parameter(parameter_name: str) -> str:
    """Get parameter from AWS Systems Manager Parameter Store"""
    try:
        response = ssm_client.get_parameter(Name=parameter_name, WithDecryption=True)
        return response['Parameter']['Value']
    except Exception as e:
        logger.error(f"Failed to get parameter {parameter_name}: {e}")
        raise

def check_kill_switch() -> bool:
    """Check if the voice agent is enabled via SSM Parameter Store"""
    try:
        enabled = get_parameter('/medmatch/voice-agent/enabled')
        return enabled.lower() == 'true'
    except Exception as e:
        logger.warning(f"Kill switch check failed, defaulting to disabled: {e}")
        return False

def validate_call_window(trigger: VoiceTrigger) -> Dict[str, Any]:
    """
    Validate that the current time is within the call window
    Returns dict with validation result and reason
    """
    try:
        # Parse call window (format: "09:00-17:00")
        start_time, end_time = trigger.contact.call_window.split('-')
        start_hour, start_min = map(int, start_time.split(':'))
        end_hour, end_min = map(int, end_time.split(':'))
        
        # Get current time in the specified timezone
        tz = pytz.timezone(trigger.contact.timezone)
        current_time = datetime.now(tz)
        
        # Create time objects for comparison
        call_start = current_time.replace(hour=start_hour, minute=start_min, second=0, microsecond=0)
        call_end = current_time.replace(hour=end_hour, minute=end_min, second=0, microsecond=0)
        
        # Handle overnight windows (e.g., "20:00-08:00")
        if call_end <= call_start:
            call_end += timedelta(days=1)
            # If current time is before midnight, check if it's after start time
            # If current time is after midnight, check if it's before end time
            if current_time.hour >= start_hour:
                in_window = current_time >= call_start
            else:
                in_window = current_time <= call_end
        else:
            in_window = call_start <= current_time <= call_end
        
        if in_window:
            return {'allowed': True, 'reason': ''}
        else:
            return {
                'allowed': False,
                'reason': f"Outside call window {trigger.contact.call_window} ({trigger.contact.timezone})"
            }
            
    except Exception as e:
        logger.error(f"Error validating call window: {e}")
        return {'allowed': False, 'reason': f"Invalid call window format: {e}"}

def validate_policy(trigger: VoiceTrigger) -> Dict[str, Any]:
    """
    Validate call policy (max attempts, retry interval, timebox)
    Returns dict with validation result and reason
    """
    try:
        return db.validate_call_policy(trigger)
    except Exception as e:
        logger.error(f"Error validating call policy: {e}")
        return {'allowed': False, 'reason': f"Policy validation error: {e}"}

def check_dnc_list(phone_number: str) -> bool:
    """Check if phone number is on Do Not Call list"""
    try:
        return db.is_phone_on_dnc_list(phone_number)
    except Exception as e:
        logger.error(f"Error checking DNC list: {e}")
        return False  # Default to allowing calls if check fails

def generate_room_name() -> str:
    """Generate unique room name for the call"""
    random_suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=10))
    return f"medmatch-call-{random_suffix}"

async def dispatch_agent_job_async(trigger: VoiceTrigger, room_name: str) -> str:
    """
    Dispatch agent job to LiveKit (async)
    Returns the job ID
    """
    lk_api = None
    try:
        lk_api = api.LiveKitAPI(
            url=LIVEKIT_URL,
            api_key=LIVEKIT_API_KEY,
            api_secret=LIVEKIT_API_SECRET
        )
        
        # Create agent dispatch request
        dispatch_request = api.CreateAgentDispatchRequest(
            agent_name="medmatch-voice-agent",
            room=room_name,
            metadata=trigger.to_json()  # Pass the trigger as metadata
        )
        
        # Dispatch the agent
        response = await lk_api.agent_dispatch.create_dispatch(dispatch_request)
        
        logger.info(f"Agent dispatched successfully, job_id: {response.id}")
        return response.id
        
    finally:
        # Properly close the client session to prevent resource leaks
        if lk_api is not None:
            try:
                await lk_api.aclose()
            except Exception as cleanup_error:
                logger.warning(f"Failed to properly close LiveKit API client: {cleanup_error}")

def dispatch_agent_job(trigger: VoiceTrigger, room_name: str) -> str:
    """
    Dispatch agent job to LiveKit (sync wrapper)
    Returns the job ID
    """
    try:
        logger.info("Entered the dispatch agent job functions")
        return asyncio.run(dispatch_agent_job_async(trigger, room_name))
    except Exception as e:
        logger.error(f"Failed to dispatch agent: {e}")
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
        # for attempt in range(max_retries):
        #     try:
        #         logger.info(f"Sending voice outcome to webhook (attempt {attempt + 1}/{max_retries})")
                
        #         response = requests.post(
        #             webhook_url,
        #             data=payload,
        #             headers=headers,
        #             timeout=30
        #         )
                
        #         if response.status_code == 200:
        #             logger.info(f"Voice outcome delivered successfully: {outcome.correlation_id}")
        #             return True
        #         else:
        #             logger.warning(f"Webhook returned {response.status_code}: {response.text}")
                    
        #     except requests.exceptions.Timeout:
        #         logger.warning(f"Webhook timeout on attempt {attempt + 1}")
        #     except requests.exceptions.RequestException as e:
        #         logger.warning(f"Webhook request failed on attempt {attempt + 1}: {e}")
            
        #     if attempt < max_retries - 1:
        #         wait_time = 2 ** attempt  # Exponential backoff: 1, 2, 4 seconds
        #         logger.info(f"Retrying in {wait_time} seconds...")
        #         import time
        #         time.sleep(wait_time)
        
        logger.error(f"Failed to deliver voice outcome after {max_retries} attempts")
        return False
        
    except Exception as e:
        logger.error(f"Unexpected error sending voice outcome: {e}")
        return False

def schedule_retry(trigger: VoiceTrigger, delay_minutes: int) -> bool:
    """
    Schedule a retry by sending a delayed message to SQS
    Returns True if successful, False otherwise
    """
    try:
        if not SQS_QUEUE_URL:
            logger.error("SQS queue URL not configured")
            return False
        
        # Create retry trigger with incremented attempt number
        retry_trigger = VoiceTrigger(
            event_type=trigger.event_type,
            correlation_id=trigger.correlation_id,
            referral_id=trigger.referral_id,
            trigger_source=trigger.trigger_source,
            contact=trigger.contact,
            script_id=trigger.script_id,
            context=trigger.context,
            policy=trigger.policy,
            attempt_number=trigger.attempt_number + 1,
            sip_trunk_id=trigger.sip_trunk_id
        )
        
        response = sqs_client.send_message(
            QueueUrl=SQS_QUEUE_URL,
            MessageBody=retry_trigger.to_json(),
            DelaySeconds=delay_minutes * 60,
            MessageAttributes={
                'retry_attempt': {
                    'StringValue': str(retry_trigger.attempt_number),
                    'DataType': 'Number'
                },
                'correlation_id': {
                    'StringValue': retry_trigger.correlation_id,
                    'DataType': 'String'
                }
            }
        )
        
        logger.info(f"Retry scheduled: {retry_trigger.correlation_id} attempt {retry_trigger.attempt_number} in {delay_minutes} minutes")
        return True
        
    except Exception as e:
        logger.error(f"Failed to schedule retry: {e}")
        return False

def send_timebox_expired_outcome(trigger: VoiceTrigger) -> bool:
    """Send TIMEBOX_EXPIRED outcome to Mladen's system"""
    try:
        outcome = VoiceOutcome(
            event_type="VOICE_OUTCOME",
            correlation_id=trigger.correlation_id,
            referral_id=trigger.referral_id,
            script_id=trigger.script_id,
            attempt_number=trigger.attempt_number,
            disposition=Disposition.NO_ANSWER,  # Use NO_ANSWER as closest match
            connected=False,
            voicemail_left=False,
            escalation_required=False,
            timestamp=datetime.utcnow().isoformat() + "Z",
            audit=AuditInfo(
                agent_version="lambda-1.0.0",
                transcript_hash="",
                recording_enabled=False
            )
        )
        
        # Record in database
        db.record_voice_outcome(outcome)
        
        # Send to webhook
        return send_voice_outcome(outcome)
        
    except Exception as e:
        logger.error(f"Failed to send timebox expired outcome: {e}")
        return False

def lambda_handler(event, context):
    """
    Main Lambda handler for processing SQS messages
    """
    logger.info(f"Processing event: {json.dumps(event)}")
    
    # Check kill switch first
    if not check_kill_switch():
        logger.info("Voice agent is disabled via kill switch")
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Voice agent disabled',
                'processed': 0
            })
        }
    
    processed_count = 0
    failed_count = 0
    
    # Process each SQS record
    for record in event.get('Records', []):
        try:
            # Parse the SQS message body
            message_body = json.loads(record['body'])
            
            # Handle SQS message format (may be wrapped)
            if 'Message' in message_body:
                # SNS -> SQS format
                trigger_data = json.loads(message_body['Message'])
            else:
                # Direct SQS format
                trigger_data = message_body
            
            # Parse voice trigger
            try:
                trigger = VoiceTrigger.from_json(json.dumps(trigger_data))
            except Exception as e:
                logger.error(f"Failed to parse voice trigger: {e}")
                failed_count += 1
                continue
            
            logger.info(f"Processing voice trigger: {trigger.correlation_id}")
            
            # Record call attempt initiation
            db.record_call_attempt(trigger, "INITIATED")
            
            # Log audit event for call initiation
            db.log_audit_event(
                event_type='CALL_INITIATED',
                correlation_id=trigger.correlation_id,
                details={
                    'script_id': trigger.script_id,
                    'phone_e164': trigger.contact.phone_e164,
                    'attempt_number': trigger.attempt_number,
                    'trigger_source': trigger.trigger_source
                }
            )
            
            # Validate script is approved
            if not is_script_allowed(trigger.script_id):
                logger.error(f"Script {trigger.script_id} not in approved registry")
                # Send failure outcome
                outcome = VoiceOutcome(
                    event_type="VOICE_OUTCOME",
                    correlation_id=trigger.correlation_id,
                    referral_id=trigger.referral_id,
                    script_id=trigger.script_id,
                    attempt_number=trigger.attempt_number,
                    disposition=Disposition.CALL_FAILED,
                    connected=False,
                    voicemail_left=False,
                    escalation_required=False,
                    timestamp=datetime.utcnow().isoformat() + "Z",
                    audit=AuditInfo(
                        agent_version="lambda-1.0.0",
                        transcript_hash="",
                        recording_enabled=False
                    )
                )
                send_voice_outcome(outcome)
                db.record_voice_outcome(outcome)
                failed_count += 1
                continue
            
            # Validate call window
            window_validation = validate_call_window(trigger)
            if not window_validation['allowed']:
                logger.info(f"Outside call window: {window_validation['reason']}")
                db.record_call_attempt(trigger, "POSTPONED", window_validation['reason'])
                
                # For now, skip the call. In the future, we could reschedule it
                # schedule_retry(trigger, 60)  # Retry in 1 hour
                continue
            
            # Validate policy (max attempts, retry interval, timebox)
            policy_validation = validate_policy(trigger)
            if not policy_validation['allowed']:
                logger.info(f"Policy validation failed: {policy_validation['reason']}")
                db.record_call_attempt(trigger, "POLICY_FAILED", policy_validation['reason'])
                
                # If timebox expired, send final outcome
                if "expired" in policy_validation['reason'].lower():
                    send_timebox_expired_outcome(trigger)
                elif policy_validation.get('retry_after_minutes'):
                    # Schedule retry if within policy limits
                    schedule_retry(trigger, policy_validation['retry_after_minutes'])
                
                continue
            
            # Check DNC list
            if check_dnc_list(trigger.contact.phone_e164):
                logger.info(f"Phone number {trigger.contact.phone_e164} on DNC list")
                db.record_call_attempt(trigger, "DNC_BLOCKED", "Phone number on Do Not Call list")
                
                # Add to DNC audit log and skip
                db.log_audit_event(
                    event_type='DNC_BLOCKED',
                    correlation_id=trigger.correlation_id,
                    details={'phone_e164': trigger.contact.phone_e164}
                )
                continue
            
            # Create LiveKit room and dispatch agent
            room_name = generate_room_name()
            
            try:
                # Dispatch agent job
                job_id = dispatch_agent_job(trigger, room_name)
                
                # Record successful dispatch
                db.record_call_attempt(trigger, "AGENT_DISPATCHED", f"Job ID: {job_id}")
                
                # Log audit event for agent dispatch
                db.log_audit_event(
                    event_type='AGENT_DISPATCHED',
                    correlation_id=trigger.correlation_id,
                    details={
                        'job_id': job_id,
                        'room_name': room_name,
                        'livekit_url': LIVEKIT_URL
                    }
                )
                
                # Log successful dispatch
                logger.info(f"Successfully dispatched agent job {job_id} for {trigger.correlation_id}")
                processed_count += 1
                
            except api.TwirpError as e:
                logger.error(f"LiveKit API error for {trigger.correlation_id}: {e}")
                db.record_call_attempt(trigger, "LIVEKIT_API_ERROR", f"TwirpError: {e}")
                
                # Send failure outcome
                outcome = VoiceOutcome(
                    event_type="VOICE_OUTCOME",
                    correlation_id=trigger.correlation_id,
                    referral_id=trigger.referral_id,
                    script_id=trigger.script_id,
                    attempt_number=trigger.attempt_number,
                    disposition=Disposition.CALL_FAILED,
                    connected=False,
                    voicemail_left=False,
                    escalation_required=False,
                    timestamp=datetime.utcnow().isoformat() + "Z",
                    audit=AuditInfo(
                        agent_version="lambda-1.0.0",
                        transcript_hash="",
                        recording_enabled=False
                    )
                )
                send_voice_outcome(outcome)
                db.record_voice_outcome(outcome)
                failed_count += 1
                
            except Exception as e:
                logger.error(f"Failed to dispatch agent for {trigger.correlation_id}: {e}")
                db.record_call_attempt(trigger, "DISPATCH_FAILED", str(e))
                
                # Log audit event for dispatch failure
                db.log_audit_event(
                    event_type='DISPATCH_FAILED',
                    correlation_id=trigger.correlation_id,
                    details={'error': str(e), 'error_type': type(e).__name__}
                )
                
                # Send failure outcome
                outcome = VoiceOutcome(
                    event_type="VOICE_OUTCOME",
                    correlation_id=trigger.correlation_id,
                    referral_id=trigger.referral_id,
                    script_id=trigger.script_id,
                    attempt_number=trigger.attempt_number,
                    disposition=Disposition.CALL_FAILED,
                    connected=False,
                    voicemail_left=False,
                    escalation_required=False,
                    timestamp=datetime.utcnow().isoformat() + "Z",
                    audit=AuditInfo(
                        agent_version="lambda-1.0.0",
                        transcript_hash="",
                        recording_enabled=False
                    )
                )
                send_voice_outcome(outcome)
                db.record_voice_outcome(outcome)
                failed_count += 1
                
        except Exception as e:
            logger.error(f"Error processing SQS record: {e}")
            failed_count += 1
            continue
    
    logger.info(f"Processed {processed_count} messages, {failed_count} failed")
    
    return {
        'statusCode': 200,
        'body': json.dumps({
            'message': f'Processed {processed_count} messages',
            'processed': processed_count,
            'failed': failed_count
        })
    }


# For testing the Lambda function locally
if __name__ == "__main__":
    # Sample test event
    test_event = {
        "Records": [
            {
                "body": json.dumps({
                    "event_type": "VOICE_TRIGGER",
                    "correlation_id": "test-123",
                    "referral_id": "ref-456", 
                    "trigger_source": "SLA_AT_RISK",
                    "contact": {
                        "entity_type": "PROVIDER",
                        "phone_e164": "+15551234567",
                        "call_window": "09:00-17:00",
                        "timezone": "America/New_York"
                    },
                    "script_id": "PROVIDER_RECEIPT_CONFIRMATION_V1",
                    "context": {
                        "org_name": "MedMatch",
                        "callback_number": "+18005550000",
                        "secure_link_sent_channel": "fax",
                        "office_role": "referral coordinator"
                    },
                    "policy": {
                        "max_attempts": 3,
                        "retry_interval_minutes": 60,
                        "timebox_hours": 48
                    },
                    "attempt_number": 1
                })
            }
        ]
    }
    
    result = lambda_handler(test_event, {})
    print(json.dumps(result, indent=2))
