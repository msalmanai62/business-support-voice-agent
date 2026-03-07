"""
DynamoDB Operations for MedMatch Voice Agent
Handles all database operations for call attempts, audit logs, and DNC list
"""

import boto3
import json
import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional, List
from botocore.exceptions import ClientError
from decimal import Decimal

from .models import VoiceTrigger, VoiceOutcome, Disposition

logger = logging.getLogger(__name__)

def convert_decimals(obj):
    """Convert Decimal objects to regular Python numbers"""
    if isinstance(obj, dict):
        return {k: convert_decimals(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [convert_decimals(v) for v in obj]
    elif isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    else:
        return obj

class VoiceAgentDB:
    """Database operations for the MedMatch Voice Agent"""
    
    def __init__(self, region: str = 'us-east-1'):
        self.dynamodb = boto3.resource('dynamodb', region_name=region)
        self.region = region
        
        # Table names will be set from environment variables
        self.call_attempts_table = None
        self.audit_log_table = None
        self.dnc_list_table = None
        
    def initialize_tables(self, call_attempts_table: str, audit_log_table: str, dnc_list_table: str):
        """Initialize table references"""
        self.call_attempts_table = self.dynamodb.Table(call_attempts_table)
        self.audit_log_table = self.dynamodb.Table(audit_log_table)
        self.dnc_list_table = self.dynamodb.Table(dnc_list_table)
        
        logger.info(f"DynamoDB tables initialized:")
        logger.info(f"  Call attempts: {call_attempts_table}")
        logger.info(f"  Audit log: {audit_log_table}")
        logger.info(f"  DNC list: {dnc_list_table}")

    def record_call_attempt(self, trigger: VoiceTrigger, status: str = "INITIATED", 
                          notes: Optional[str] = None) -> bool:
        """
        Record a call attempt in DynamoDB
        Returns True if successful, False otherwise
        """
        if not self.call_attempts_table:
            logger.error("Call attempts table not initialized")
            return False
            
        try:
            timestamp = datetime.utcnow().isoformat() + "Z"
            
            # Check if record already exists
            existing_record = self.get_call_attempts(trigger.correlation_id)
            
            if existing_record:
                # Update existing record
                response = self.call_attempts_table.update_item(
                    Key={'correlation_id': trigger.correlation_id},
                    UpdateExpression="""
                        SET attempt_number = :attempt_num,
                            last_attempt_timestamp = :timestamp,
                            last_status = :status,
                            notes = :notes,
                            updated_at = :updated_at
                    """,
                    ExpressionAttributeValues={
                        ':attempt_num': trigger.attempt_number,
                        ':timestamp': timestamp,
                        ':status': status,
                        ':notes': notes or "",
                        ':updated_at': timestamp
                    }
                )
            else:
                # Create new record - store ALL original trigger data for proper retries
                response = self.call_attempts_table.put_item(
                    Item={
                        # Core identifiers
                        'correlation_id': trigger.correlation_id,
                        'referral_id': trigger.referral_id,
                        'script_id': trigger.script_id,
                        'trigger_source': trigger.trigger_source,
                        'attempt_number': trigger.attempt_number,
                        
                        # Contact information (all fields needed for retry)
                        'entity_type': trigger.contact.entity_type,
                        'phone_e164': trigger.contact.phone_e164,
                        'call_window': trigger.contact.call_window,
                        'timezone': trigger.contact.timezone,
                        
                        # Context information (all fields needed for retry)
                        'org_name': trigger.context.org_name,
                        'callback_number': trigger.context.callback_number,
                        'secure_link_sent_channel': trigger.context.secure_link_sent_channel,
                        'office_role': trigger.context.office_role,
                        'referrer_org': trigger.context.referrer_org,
                        
                        # Policy information
                        'max_attempts': trigger.policy.max_attempts,
                        'retry_interval_minutes': trigger.policy.retry_interval_minutes,
                        'timebox_hours': trigger.policy.timebox_hours,
                        
                        # SIP trunk (if provided)
                        'sip_trunk_id': trigger.sip_trunk_id or '',
                        
                        # Status and timestamps
                        'first_attempt_timestamp': timestamp,
                        'last_attempt_timestamp': timestamp,
                        'last_status': status,
                        'notes': notes or "",
                        'created_at': timestamp,
                        'updated_at': timestamp,
                        
                        # TTL: cleanup after 30 days
                        'ttl': int((datetime.utcnow() + timedelta(days=30)).timestamp())
                    }
                )
            
            logger.info(f"Call attempt recorded: {trigger.correlation_id} - {status}")
            return True
            
        except ClientError as e:
            logger.error(f"Failed to record call attempt: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error recording call attempt: {e}")
            return False

    def get_call_attempts(self, correlation_id: str) -> Optional[Dict[str, Any]]:
        """Get call attempt record by correlation ID"""
        if not self.call_attempts_table:
            logger.error("Call attempts table not initialized")
            return None
            
        try:
            response = self.call_attempts_table.get_item(
                Key={'correlation_id': correlation_id}
            )
            item = response.get('Item')
            # Convert Decimal objects to regular Python numbers to avoid JSON serialization issues
            return convert_decimals(item) if item else None
            
        except ClientError as e:
            logger.error(f"Failed to get call attempts: {e}")
            return None

    def get_attempts_by_phone(self, phone_e164: str, hours_lookback: int = 24) -> List[Dict[str, Any]]:
        """Get recent call attempts for a phone number"""
        if not self.call_attempts_table:
            logger.error("Call attempts table not initialized")
            return []
            
        try:
            # Calculate cutoff time
            cutoff_time = datetime.utcnow() - timedelta(hours=hours_lookback)
            cutoff_timestamp = cutoff_time.isoformat() + "Z"
            
            response = self.call_attempts_table.query(
                IndexName='phone-index',
                KeyConditionExpression='phone_e164 = :phone',
                FilterExpression='last_attempt_timestamp > :cutoff',
                ExpressionAttributeValues={
                    ':phone': phone_e164,
                    ':cutoff': cutoff_timestamp
                }
            )
            
            return response.get('Items', [])
            
        except ClientError as e:
            logger.error(f"Failed to get attempts by phone: {e}")
            return []

    def validate_call_policy(self, trigger: VoiceTrigger) -> Dict[str, Any]:
        """
        Validate if a call should be made based on policy rules
        Returns dict with validation result and reason
        """
        result = {
            'allowed': True,
            'reason': '',
            'retry_after_minutes': None
        }
        
        # Get existing attempts record
        attempts_record = self.get_call_attempts(trigger.correlation_id)
        
        if attempts_record:
            # Check max attempts
            if trigger.attempt_number > attempts_record['max_attempts']:
                result['allowed'] = False
                result['reason'] = f"Exceeded max attempts ({attempts_record['max_attempts']})"
                return result
            
            # Check timebox expiration
            first_attempt = datetime.fromisoformat(
                attempts_record['first_attempt_timestamp'].replace('Z', '+00:00')
            )
            timebox_expired = datetime.now(timezone.utc) > (
                first_attempt + timedelta(hours=int(attempts_record['timebox_hours']))
            )
            
            if timebox_expired:
                result['allowed'] = False
                result['reason'] = f"Timebox expired ({attempts_record['timebox_hours']} hours)"
                return result
            
            # Check if we're still within the retry window (measured from FIRST attempt)
            if trigger.attempt_number > 1:
                first_attempt = datetime.fromisoformat(
                    attempts_record['first_attempt_timestamp'].replace('Z', '+00:00')
                )
                time_since_first = datetime.now(timezone.utc) - first_attempt
                retry_window = timedelta(minutes=attempts_record['retry_interval_minutes'])
                
                if time_since_first > retry_window:
                    minutes_elapsed = int(time_since_first.total_seconds() / 60)
                    logger.info(f"Retry window check: first_attempt={first_attempt}, time_since_first={minutes_elapsed} min, retry_window={attempts_record['retry_interval_minutes']} min")
                    result['allowed'] = False
                    result['reason'] = f"Retry window expired ({minutes_elapsed} minutes since first attempt, limit: {attempts_record['retry_interval_minutes']} minutes)"
                    return result
                else:
                    minutes_elapsed = int(time_since_first.total_seconds() / 60)
                    logger.info(f"Retry allowed: {minutes_elapsed} minutes since first attempt (within {attempts_record['retry_interval_minutes']} minute window)")
        
        return result

    def is_phone_on_dnc_list(self, phone_e164: str) -> bool:
        """Check if phone number is on Do Not Call list"""
        if not self.dnc_list_table:
            logger.error("DNC list table not initialized")
            return False
            
        try:
            response = self.dnc_list_table.get_item(
                Key={'phone_e164': phone_e164}
            )
            
            is_on_list = 'Item' in response
            if is_on_list:
                logger.info(f"Phone {phone_e164} is on DNC list")
            
            return is_on_list
            
        except ClientError as e:
            logger.error(f"Failed to check DNC list: {e}")
            return False

    def add_to_dnc_list(self, phone_e164: str, reason: str = "Manual addition") -> bool:
        """Add phone number to Do Not Call list"""
        if not self.dnc_list_table:
            logger.error("DNC list table not initialized")
            return False
            
        try:
            timestamp = datetime.utcnow().isoformat() + "Z"
            
            self.dnc_list_table.put_item(
                Item={
                    'phone_e164': phone_e164,
                    'reason': reason,
                    'added_timestamp': timestamp,
                    'added_by': 'system'
                }
            )
            
            logger.info(f"Added {phone_e164} to DNC list: {reason}")
            return True
            
        except ClientError as e:
            logger.error(f"Failed to add to DNC list: {e}")
            return False

    def log_audit_event(self, event_type: str, correlation_id: str, details: Dict[str, Any]) -> bool:
        """Log an audit event"""
        if not self.audit_log_table:
            logger.error("Audit log table not initialized")
            return False
            
        try:
            timestamp = datetime.utcnow().isoformat() + "Z"
            log_id = str(uuid.uuid4())
            
            self.audit_log_table.put_item(
                Item={
                    'log_id': log_id,
                    'timestamp': timestamp,
                    'correlation_id': correlation_id,
                    'event_type': event_type,
                    'details': details,
                    # TTL: cleanup after 90 days (compliance requirement)
                    'ttl': int((datetime.utcnow() + timedelta(days=90)).timestamp())
                }
            )
            
            logger.info(f"Audit event logged: {event_type} for {correlation_id}")
            return True
            
        except ClientError as e:
            logger.error(f"Failed to log audit event: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error logging audit event: {e}")
            return False

    def record_voice_outcome(self, outcome: VoiceOutcome) -> bool:
        """Record the final voice outcome"""
        try:
            # Update call attempts table with final outcome
            if self.call_attempts_table:
                self.call_attempts_table.update_item(
                    Key={'correlation_id': outcome.correlation_id},
                    UpdateExpression="""
                        SET final_disposition = :disposition,
                            final_timestamp = :timestamp,
                            connected = :connected,
                            voicemail_left = :voicemail,
                            escalation_required = :escalation,
                            last_status = :status,
                            updated_at = :updated_at
                    """,
                    ExpressionAttributeValues={
                        ':disposition': outcome.disposition.value,
                        ':timestamp': outcome.timestamp,
                        ':connected': outcome.connected,
                        ':voicemail': outcome.voicemail_left,
                        ':escalation': outcome.escalation_required,
                        ':status': 'COMPLETED',
                        ':updated_at': outcome.timestamp
                    }
                )
            
            # Log audit event
            self.log_audit_event(
                event_type='VOICE_OUTCOME',
                correlation_id=outcome.correlation_id,
                details={
                    'disposition': outcome.disposition.value,
                    'connected': outcome.connected,
                    'voicemail_left': outcome.voicemail_left,
                    'escalation_required': outcome.escalation_required,
                    'attempt_number': outcome.attempt_number,
                    'agent_version': outcome.audit.agent_version if outcome.audit else 'unknown',
                    'transcript_hash': outcome.audit.transcript_hash if outcome.audit else ''
                }
            )
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to record voice outcome: {e}")
            return False

    def record_call_attempt_from_outcome(self, outcome: VoiceOutcome) -> bool:
        """Record call attempt status based on VOICE_OUTCOME"""
        try:
            if not self.call_attempts_table:
                logger.error("Call attempts table not initialized")
                return False
                
            timestamp = datetime.utcnow().isoformat() + "Z"
            
            self.call_attempts_table.update_item(
                Key={'correlation_id': outcome.correlation_id},
                UpdateExpression="""
                    SET last_status = :status,
                        final_disposition = :disposition,
                        final_timestamp = :timestamp,
                        connected = :connected,
                        voicemail_left = :voicemail,
                        escalation_required = :escalation,
                        updated_at = :updated_at
                """,
                ExpressionAttributeValues={
                    ':status': 'CALL_COMPLETED',
                    ':disposition': outcome.disposition.value,
                    ':timestamp': outcome.timestamp,
                    ':connected': outcome.connected,
                    ':voicemail': outcome.voicemail_left,
                    ':escalation': outcome.escalation_required,
                    ':updated_at': timestamp
                }
            )
            
            logger.info(f"Call attempt updated from outcome: {outcome.correlation_id} - {outcome.disposition.value}")
            return True
            
        except ClientError as e:
            logger.error(f"Failed to record call attempt from outcome: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error recording call attempt from outcome: {e}")
            return False

    def record_call_attempt_by_correlation_id(self, correlation_id: str, status: str, notes: str = "") -> bool:
        """Update call attempt record by correlation ID"""
        try:
            if not self.call_attempts_table:
                logger.error("Call attempts table not initialized")
                return False
                
            timestamp = datetime.utcnow().isoformat() + "Z"
            
            self.call_attempts_table.update_item(
                Key={'correlation_id': correlation_id},
                UpdateExpression="""
                    SET last_status = :status,
                        notes = :notes,
                        updated_at = :updated_at
                """,
                ExpressionAttributeValues={
                    ':status': status,
                    ':notes': notes,
                    ':updated_at': timestamp
                }
            )
            
            logger.info(f"Call attempt updated: {correlation_id} - {status}")
            return True
            
        except ClientError as e:
            logger.error(f"Failed to update call attempt by correlation ID: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error updating call attempt by correlation ID: {e}")
            return False

    def is_timebox_expired(self, attempts_record: Dict[str, Any]) -> bool:
        """Check if the timebox has expired for a call attempt record"""
        try:
            if not attempts_record or 'first_attempt_timestamp' not in attempts_record:
                return False
                
            first_attempt = datetime.fromisoformat(
                attempts_record['first_attempt_timestamp'].replace('Z', '+00:00')
            )
            timebox_hours = int(attempts_record.get('timebox_hours', 48))

            timebox_expired = datetime.now(timezone.utc) > (
                first_attempt + timedelta(hours=timebox_hours)
            )
            
            return timebox_expired
            
        except Exception as e:
            logger.error(f"Error checking timebox expiration: {e}")
            return False  # Default to not expired if we can't determine
