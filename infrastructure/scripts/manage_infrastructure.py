#!/usr/bin/env python3
"""
MedMatch Voice Agent Infrastructure Management Utilities
Provides helper functions for managing AWS infrastructure components
"""
from dotenv import load_dotenv

load_dotenv()

import boto3
import json, os
import sys
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
import argparse

from dotenv import load_dotenv
load_dotenv()

SECRET_KEY = os.environ.get('aws_access_key_id')
ACCESS_KEY = os.environ.get('aws_secret_access_key')

def get_boto3_client(service: str, region: str = 'us-east-1'):
    """Get boto3 client for a service"""
    return boto3.client(
        service_name=service, 
        region_name=region,
        aws_access_key_id=ACCESS_KEY,
        aws_secret_access_key=SECRET_KEY,
        )

def check_infrastructure_status(environment: str, region: str = 'us-east-1') -> Dict[str, Any]:
    """Check the status of all infrastructure components"""
    prefix = f"medmatch-voice-agent-{environment}"
    
    print(f"🔍 Checking infrastructure status for {environment} environment...")
    
    status = {
        'environment': environment,
        'region': region,
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'components': {}
    }
    
    # Check SQS Queues
    print("  📬 Checking SQS queues...")
    sqs = get_boto3_client('sqs', region)
    try:
        queues = sqs.list_queues(QueueNamePrefix=prefix)
        queue_urls = queues.get('QueueUrls', [])
        
        queue_details = []
        for queue_url in queue_urls:
            attrs = sqs.get_queue_attributes(
                QueueUrl=queue_url,
                AttributeNames=['All']
            )
            queue_name = queue_url.split('/')[-1]
            queue_details.append({
                'name': queue_name,
                'url': queue_url,
                'messages_available': int(attrs['Attributes'].get('ApproximateNumberOfMessages', 0)),
                'messages_in_flight': int(attrs['Attributes'].get('ApproximateNumberOfMessagesNotVisible', 0)),
                'dlq_messages': int(attrs['Attributes'].get('ApproximateNumberOfMessagesDelayed', 0))
            })
        
        status['components']['sqs'] = {
            'status': 'healthy' if queue_details else 'missing',
            'queues': queue_details
        }
        
    except Exception as e:
        status['components']['sqs'] = {'status': 'error', 'error': str(e)}
    
    # Check DynamoDB Tables
    print("  🗄️ Checking DynamoDB tables...")
    dynamodb = get_boto3_client('dynamodb', region)
    try:
        tables = dynamodb.list_tables()
        matching_tables = [t for t in tables['TableNames'] if t.startswith(prefix)]
        
        table_details = []
        for table_name in matching_tables:
            table_desc = dynamodb.describe_table(TableName=table_name)
            table_details.append({
                'name': table_name,
                'status': table_desc['Table']['TableStatus'],
                'item_count': table_desc['Table'].get('ItemCount', 0),
                'size_bytes': table_desc['Table'].get('TableSizeBytes', 0)
            })
        
        status['components']['dynamodb'] = {
            'status': 'healthy' if table_details else 'missing',
            'tables': table_details
        }
        
    except Exception as e:
        status['components']['dynamodb'] = {'status': 'error', 'error': str(e)}
    
    # Check Lambda Function
    print("  🚀 Checking Lambda function...")
    lambda_client = get_boto3_client('lambda', region)
    try:
        function_name = f"{prefix}-call-initiator"
        func = lambda_client.get_function(FunctionName=function_name)
        
        status['components']['lambda'] = {
            'status': 'healthy',
            'function_name': function_name,
            'runtime': func['Configuration']['Runtime'],
            'last_modified': func['Configuration']['LastModified'],
            'timeout': func['Configuration']['Timeout'],
            'memory_size': func['Configuration']['MemorySize']
        }
        
    except lambda_client.exceptions.ResourceNotFoundException:
        status['components']['lambda'] = {'status': 'missing'}
    except Exception as e:
        status['components']['lambda'] = {'status': 'error', 'error': str(e)}
    
    # Check SSM Parameters
    print("  ⚙️ Checking SSM parameters...")
    ssm = get_boto3_client('ssm', region)
    try:
        params = ssm.get_parameters_by_path(Path='/medmatch/voice-agent/')
        param_details = []
        for param in params['Parameters']:
            param_details.append({
                'name': param['Name'],
                'type': param['Type'],
                'last_modified': param['LastModifiedDate'].isoformat()
            })
        
        status['components']['ssm'] = {
            'status': 'healthy' if param_details else 'missing',
            'parameters': param_details
        }
        
    except Exception as e:
        status['components']['ssm'] = {'status': 'error', 'error': str(e)}
    
    return status

def send_test_message(environment: str, region: str = 'us-east-1', phone_number: str = "+15551234567"):
    """Send a test message to the SQS queue"""
    queue_name = f"medmatch-voice-agent-{environment}-triggers"
    
    print(f"📤 Sending test message to {queue_name}...")
    
    sqs = get_boto3_client('sqs', region)
    
    # Get queue URL
    try:
        queue_url = sqs.get_queue_url(QueueName=queue_name)['QueueUrl']
    except sqs.exceptions.QueueDoesNotExist:
        print(f"❌ Queue {queue_name} does not exist")
        return False
    
    # Create test message
    test_trigger = {
        "event_type": "VOICE_TRIGGER",
        "correlation_id": f"test-{datetime.now().strftime('%Y%m%d-%H%M%S')}",
        "referral_id": "test-referral-001",
        "trigger_source": "MANUAL_TEST",
        "contact": {
            "entity_type": "PROVIDER",
            "phone_e164": phone_number,
            "call_window": "00:00-23:59",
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
            "max_attempts": 2,
            "retry_interval_minutes": 30,
            "timebox_hours": 24
        },
        "attempt_number": 1,
        "sip_trunk_id": "ST_wt2Lwpxdx2Ut"
    }
    
    try:
        response = sqs.send_message(
            QueueUrl=queue_url,
            MessageBody=json.dumps(test_trigger),
            MessageAttributes={
                'test_message': {
                    'StringValue': 'true',
                    'DataType': 'String'
                }
            }
        )
        
        print(f"✅ Test message sent successfully!")
        print(f"   Message ID: {response['MessageId']}")
        print(f"   Correlation ID: {test_trigger['correlation_id']}")
        return True
        
    except Exception as e:
        print(f"❌ Failed to send test message: {e}")
        return False

def toggle_kill_switch(environment: str, enabled: bool, region: str = 'us-east-1'):
    """Toggle the voice agent kill switch"""
    param_name = '/medmatch/voice-agent/enabled'
    value = 'true' if enabled else 'false'
    
    print(f"🔄 Setting kill switch to: {'ENABLED' if enabled else 'DISABLED'}")
    
    ssm = get_boto3_client('ssm', region)
    
    try:
        ssm.put_parameter(
            Name=param_name,
            Value=value,
            Type='String',
            Overwrite=True
        )
        
        print(f"✅ Kill switch updated successfully!")
        print(f"   Voice agent is now: {'ENABLED' if enabled else 'DISABLED'}")
        return True
        
    except Exception as e:
        print(f"❌ Failed to update kill switch: {e}")
        return False

def view_recent_logs(environment: str, region: str = 'us-east-1', hours: int = 1):
    """View recent CloudWatch logs for the Lambda function"""
    function_name = f"medmatch-voice-agent-{environment}-call-initiator"
    log_group_name = f"/aws/lambda/{function_name}"
    
    print(f"📋 Viewing recent logs for {function_name} (last {hours} hours)...")
    
    logs = get_boto3_client('logs', region)
    
    try:
        # Get log streams
        streams = logs.describe_log_streams(
            logGroupName=log_group_name,
            orderBy='LastEventTime',
            descending=True,
            limit=5
        )
        
        if not streams['logStreams']:
            print("   No log streams found")
            return
        
        # Get events from the most recent stream
        stream_name = streams['logStreams'][0]['logStreamName']
        
        events = logs.get_log_events(
            logGroupName=log_group_name,
            logStreamName=stream_name,
            limit=50
        )
        
        print(f"   Log stream: {stream_name}")
        print("   Recent events:")
        
        for event in events['events'][-20:]:  # Show last 20 events
            timestamp = datetime.fromtimestamp(event['timestamp'] / 1000)
            print(f"   {timestamp.strftime('%Y-%m-%d %H:%M:%S')} | {event['message'].strip()}")
        
    except Exception as e:
        print(f"❌ Failed to retrieve logs: {e}")

def main():
    parser = argparse.ArgumentParser(description='MedMatch Voice Agent Infrastructure Management')
    parser.add_argument('--environment', '-e', choices=['dev', 'prod'], required=True,
                        help='Environment to manage')
    parser.add_argument('--region', '-r', default='us-east-1',
                        help='AWS region (default: us-east-1)')
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # Status command
    subparsers.add_parser('status', help='Check infrastructure status')
    
    # Test message command
    test_parser = subparsers.add_parser('test-message', help='Send test message')
    test_parser.add_argument('--phone', default='+15551234567',
                            help='Phone number for test call (default: +15551234567)')
    
    # Kill switch command
    kill_parser = subparsers.add_parser('kill-switch', help='Toggle kill switch')
    kill_parser.add_argument('--enable', action='store_true', help='Enable voice agent')
    kill_parser.add_argument('--disable', action='store_true', help='Disable voice agent')
    
    # Logs command
    logs_parser = subparsers.add_parser('logs', help='View recent logs')
    logs_parser.add_argument('--hours', type=int, default=1,
                            help='Hours of logs to retrieve (default: 1)')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    try:
        if args.command == 'status':
            status = check_infrastructure_status(args.environment, args.region)
            print(f"\n📊 Infrastructure Status Report")
            print(f"   Environment: {status['environment']}")
            print(f"   Region: {status['region']}")
            print(f"   Timestamp: {status['timestamp']}")
            
            for component, details in status['components'].items():
                print(f"\n   {component.upper()}:")
                print(f"     Status: {details['status']}")
                if 'error' in details:
                    print(f"     Error: {details['error']}")
        
        elif args.command == 'test-message':
            send_test_message(args.environment, args.region, args.phone)
        
        elif args.command == 'kill-switch':
            if args.enable and args.disable:
                print("❌ Cannot both enable and disable. Choose one option.")
                return
            elif args.enable:
                toggle_kill_switch(args.environment, True, args.region)
            elif args.disable:
                toggle_kill_switch(args.environment, False, args.region)
            else:
                print("❌ Must specify --enable or --disable")
        
        elif args.command == 'logs':
            view_recent_logs(args.environment, args.region, args.hours)
            
    except KeyboardInterrupt:
        print("\n⏹️ Operation cancelled by user")
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        sys.exit(1)

if __name__ == '__main__':
    main()
