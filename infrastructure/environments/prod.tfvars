# MedMatch Voice Agent - Production Environment Configuration
# Terraform variables for production environment

# Environment settings
environment = "prod"
aws_region  = "us-east-1"

# Webhook configuration (production)
webhook_url = "https://api.medmatch.com/webhooks/voice-outcomes"

# LiveKit configuration (production)
livekit_url        = "wss://medmatch-prod.livekit.cloud"
livekit_api_key    = ""  # Set via environment variable or terraform.tfvars.local
livekit_api_secret = ""  # Set via environment variable or terraform.tfvars.local

# Lambda configuration (production settings)
lambda_timeout            = 150  # 2.5 minutes
lambda_log_retention_days = 90   # Extended retention for production

# SQS configuration
sqs_visibility_timeout = 900     # 15 minutes (6x lambda timeout)
sqs_message_retention  = 1209600 # 14 days

# Call policy configuration (production values from architecture doc)
default_max_attempts           = 3
default_retry_interval_minutes = 60
default_timebox_hours          = 48

# Call window configuration (business hours)
default_call_window_start = "09:00"
default_call_window_end   = "17:00"
default_timezone          = "America/New_York"

# Audit and compliance (full retention for production)
audit_log_ttl_days            = 90
enable_point_in_time_recovery = true

# Security settings (full security for production)
enable_encryption_at_rest = true

# Monitoring (full monitoring for production)
enable_detailed_monitoring = true
alert_email               = "ops-alerts@medmatch.com"

# Additional tags for production resources
additional_tags = {
  Environment    = "production"
  Owner          = "operations"
  Purpose        = "voice-agent-production"
  CostCenter     = "operations"
  Compliance     = "HIPAA"
  DataClass      = "PHI"
  BackupRequired = "true"
}
