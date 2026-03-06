# MedMatch Voice Agent - Terraform Variables
# Input variables for AWS infrastructure configuration

variable "aws_region" {
  description = "AWS region for deployment"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment name (dev, staging, prod)"
  type        = string
  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "Environment must be one of: dev, staging, prod."
  }
}

variable "lambda_deployment_package" {
  description = "Path to Lambda deployment package (zip file)"
  type        = string
  default     = "../deployment/medmatch-voice-agent.zip"
}

variable "webhook_url" {
  description = "Webhook URL for sending VOICE_OUTCOME events to Mladen's system"
  type        = string
}

variable "livekit_url" {
  description = "LiveKit Cloud URL"
  type        = string
}

variable "livekit_api_key" {
  description = "LiveKit API Key"
  type        = string
  sensitive   = true
}

variable "livekit_api_secret" {
  description = "LiveKit API Secret"
  type        = string
  sensitive   = true
}

# Optional variables with defaults
variable "lambda_timeout" {
  description = "Lambda function timeout in seconds"
  type        = number
  default     = 150
}

variable "sqs_visibility_timeout" {
  description = "SQS visibility timeout in seconds (should be 6x Lambda timeout)"
  type        = number
  default     = 900
}

variable "sqs_message_retention" {
  description = "SQS message retention in seconds"
  type        = number
  default     = 1209600  # 14 days
}

variable "lambda_log_retention_days" {
  description = "CloudWatch log retention in days"
  type        = number
  default     = 30
}

variable "enable_point_in_time_recovery" {
  description = "Enable point-in-time recovery for DynamoDB tables"
  type        = bool
  default     = true
}

variable "audit_log_ttl_days" {
  description = "TTL for audit log entries in days (compliance requirement)"
  type        = number
  default     = 90
}

# Call policy defaults
variable "default_max_attempts" {
  description = "Default maximum call attempts per trigger"
  type        = number
  default     = 3
}

variable "default_retry_interval_minutes" {
  description = "Default retry interval in minutes"
  type        = number
  default     = 60
}

variable "default_timebox_hours" {
  description = "Default timebox window in hours"
  type        = number
  default     = 48
}

# Call window defaults
variable "default_call_window_start" {
  description = "Default call window start time (24h format)"
  type        = string
  default     = "09:00"
}

variable "default_call_window_end" {
  description = "Default call window end time (24h format)"
  type        = string
  default     = "17:00"
}

variable "default_timezone" {
  description = "Default timezone for call windows"
  type        = string
  default     = "America/New_York"
}

# Security settings
variable "enable_encryption_at_rest" {
  description = "Enable encryption at rest for DynamoDB and SQS"
  type        = bool
  default     = true
}

variable "kms_key_deletion_window" {
  description = "KMS key deletion window in days"
  type        = number
  default     = 7
}

# Monitoring and alerting
variable "enable_detailed_monitoring" {
  description = "Enable detailed CloudWatch monitoring"
  type        = bool
  default     = true
}

variable "alert_email" {
  description = "Email address for CloudWatch alerts"
  type        = string
  default     = ""
}

# Tags
variable "additional_tags" {
  description = "Additional tags to apply to all resources"
  type        = map(string)
  default     = {}
}
