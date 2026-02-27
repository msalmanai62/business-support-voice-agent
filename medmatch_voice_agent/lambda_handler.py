"""
AWS Lambda Handler for MedMatch Voice Agent
Consumes SQS messages and dispatches LiveKit agent jobs for outbound calls
"""

import json
import logging
import os
import random
import string
from datetime import datetime
from typing import Dict, Any, Optional

import boto3
from livekit import api

from .models import VoiceTrigger, VoiceOutcome, AuditInfo, Disposition
from .script_registry import is_script_allowed

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# AWS clients
ssm_client = boto3.client('ssm')
secrets_client = boto3.client('secretsmanager')

# LiveKit configuration
LIVEKIT_URL = os.environ.get('LIVEKIT_URL', '')
LIVEKIT_API_KEY = os.environ.get('LIVEKIT_API_KEY', '')
LIVEKIT_API_SECRET = os.environ.get('LIVEKIT_API_SECRET', '')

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

def validate_call_window(trigger: VoiceTrigger) -> bool:
    """
    Validate that the current time is within the call window
    TODO: Implement timezone-aware call window validation
    """
    # For MVP, always return True
    # In production, this would check current time against call_window and timezone
    return True

def validate_policy(trigger: VoiceTrigger) -> bool:
    """
    Validate call policy (max attempts, retry interval, timebox)
    TODO: Implement policy validation against DynamoDB records
    """
    # For MVP, always return True
    # In production, this would check against DynamoDB for:
    # - Number of previous attempts
    # - Time since last attempt
    # - Total time since first attempt
    return True

def check_dnc_list(phone_number: str) -> bool:
    """
    Check if phone number is on Do Not Call list
    TODO: Implement DNC list check
    """
    # For MVP, always return False (not on DNC list)
    # In production, this would check against DNC database
    return False

def generate_room_name() -> str:
    """Generate unique room name for the call"""
    random_suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=10))
    return f"medmatch-call-{random_suffix}"

def create_livekit_client() -> api.LiveKitAPI:
    """Create LiveKit API client"""
    return api.LiveKitAPI(
        url=LIVEKIT_URL,
        api_key=LIVEKIT_API_KEY,
        api_secret=LIVEKIT_API_SECRET
    )

def dispatch_agent_job(lk_api: api.LiveKitAPI, trigger: VoiceTrigger, room_name: str) -> str:
    """
    Dispatch agent job to LiveKit
    Returns the job ID
    """
    try:
        # Create agent dispatch request
        dispatch_request = api.CreateAgentDispatchRequest(
            agent_name="medmatch-voice-agent",
            room=room_name,
            metadata=trigger.to_json()  # Pass the trigger as metadata
        )
        
        # Dispatch the agent
        response = lk_api.agent_dispatch.create_dispatch(dispatch_request)
        
        logger.info(f"Agent dispatched successfully, job_id: {response.job.id}")
        return response.job.id
        
    except Exception as e:
        logger.error(f"Failed to dispatch agent: {e}")
        raise

def send_voice_outcome(outcome: VoiceOutcome, webhook_url: Optional[str] = None):
    """
    Send voice outcome to Mladen's webhook
    TODO: Implement HTTP POST to webhook
    """
    # For MVP, just log the outcome
    logger.info(f"Voice outcome would be sent to webhook: {outcome.to_json()}")
    
    # In production, this would:
    # 1. POST to webhook_url with outcome.to_json()
    # 2. Handle retries and dead letter queue
    # 3. Track delivery status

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
                failed_count += 1
                continue
            
            # Validate call window
            if not validate_call_window(trigger):
                logger.info(f"Outside call window for {trigger.contact.phone_e164}")
                # TODO: Reschedule for later
                continue
            
            # Validate policy (max attempts, etc.)
            if not validate_policy(trigger):
                logger.info(f"Policy validation failed for {trigger.correlation_id}")
                continue
            
            # Check DNC list
            if check_dnc_list(trigger.contact.phone_e164):
                logger.info(f"Phone number {trigger.contact.phone_e164} on DNC list")
                continue
            
            # Create LiveKit room and dispatch agent
            room_name = generate_room_name()
            
            try:
                # Create LiveKit client
                lk_api = create_livekit_client()
                
                # Dispatch agent job
                job_id = dispatch_agent_job(lk_api, trigger, room_name)
                
                # Log successful dispatch
                logger.info(f"Successfully dispatched agent job {job_id} for {trigger.correlation_id}")
                processed_count += 1
                
                # TODO: Store job tracking in DynamoDB
                # - correlation_id, job_id, room_name, timestamp, status
                
            except Exception as e:
                logger.error(f"Failed to dispatch agent for {trigger.correlation_id}: {e}")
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
