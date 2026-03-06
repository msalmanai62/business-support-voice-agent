# MedMatch Voice Agent - Development Environment Configuration
# Terraform variables for dev environment

# Environment settings
environment = "dev"
aws_region  = "us-east-1"

# Webhook configuration (placeholder for dev)
webhook_url = "https://dev-api.medmatch.com/webhooks/voice-outcomes"

# LiveKit configuration (dev environment)
livekit_url        = ""
livekit_api_key    = ""  # Set via environment variable or terraform.tfvars.local
livekit_api_secret = ""  # Set via environment variable or terraform.tfvars.local

# Lambda configuration
lambda_timeout            = 120  # 2 minutes for dev
lambda_log_retention_days = 7    # Shorter retention for dev

# SQS configuration
sqs_visibility_timeout = 720  # 12 minutes (6x lambda timeout)
sqs_message_retention  = 345600  # 4 days for dev

# Call policy configuration (more lenient for testing)
default_max_attempts           = 2
default_retry_interval_minutes = 30  # Shorter retry for dev testing
default_timebox_hours          = 24

# Call window configuration
default_call_window_start = "08:00"  # Extended hours for dev testing
default_call_window_end   = "20:00"
default_timezone          = "America/New_York"

# Audit and compliance
audit_log_ttl_days = 30  # Shorter retention for dev
enable_point_in_time_recovery = false  # Disabled for cost savings in dev

# Security settings
enable_encryption_at_rest = false  # Disabled for cost savings in dev

# Monitoring
enable_detailed_monitoring = false  # Basic monitoring for dev
alert_email               = ""

# Additional tags for dev resources
additional_tags = {
  Environment   = "development"
  Owner         = "engineering"
  Purpose       = "voice-agent-development"
  CostCenter    = "engineering"
  AutoShutdown  = "true"
}
