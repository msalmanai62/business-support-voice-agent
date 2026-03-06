# MedMatch Voice Agent - AWS Infrastructure
# Terraform configuration for SQS, DynamoDB, Lambda, and IAM resources

terraform {
  required_version = ">= 1.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
  
  default_tags {
    tags = {
      Project     = "MedMatch Voice Agent"
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}

# Local values for resource naming
locals {
  name_prefix = "medmatch-voice-agent-${var.environment}"
  
  common_tags = {
    Project     = "MedMatch Voice Agent"
    Environment = var.environment
    ManagedBy   = "Terraform"
  }
}

# SQS Dead Letter Queue
resource "aws_sqs_queue" "voice_triggers_dlq" {
  name                       = "${local.name_prefix}-triggers-dlq"
  message_retention_seconds  = 1209600  # 14 days
  visibility_timeout_seconds = 60
  
  tags = local.common_tags
}

# SQS Main Queue for Voice Triggers
resource "aws_sqs_queue" "voice_triggers" {
  name                       = "${local.name_prefix}-triggers"
  visibility_timeout_seconds = 900  # 15 minutes (should be 6x Lambda timeout)
  message_retention_seconds  = 1209600  # 14 days
  delay_seconds             = 0
  
  # Dead letter queue configuration
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.voice_triggers_dlq.arn
    maxReceiveCount     = 3
  })
  
  tags = local.common_tags
}

# DynamoDB Table for Call Attempts (Policy Tracking)
resource "aws_dynamodb_table" "voice_call_attempts" {
  name           = "${local.name_prefix}-call-attempts"
  billing_mode   = "PAY_PER_REQUEST"
  hash_key       = "correlation_id"
  
  # Primary key
  attribute {
    name = "correlation_id"
    type = "S"
  }
  
  attribute {
    name = "referral_id"
    type = "S"
  }
  
  attribute {
    name = "phone_e164"
    type = "S"
  }
  
  # GSI for querying by referral_id
  global_secondary_index {
    name            = "referral-id-index"
    hash_key        = "referral_id"
    projection_type = "ALL"
  }
  
  # GSI for querying by phone number (DNC checking and call history)
  global_secondary_index {
    name            = "phone-index"
    hash_key        = "phone_e164"
    projection_type = "ALL"
  }
  
  point_in_time_recovery {
    enabled = true
  }
  
  tags = local.common_tags
}

# DynamoDB Table for Audit Log
resource "aws_dynamodb_table" "voice_audit_log" {
  name           = "${local.name_prefix}-audit-log"
  billing_mode   = "PAY_PER_REQUEST"
  hash_key       = "log_id"
  range_key      = "timestamp"
  
  attribute {
    name = "log_id"
    type = "S"
  }
  
  attribute {
    name = "timestamp"
    type = "S"
  }
  
  attribute {
    name = "correlation_id"
    type = "S"
  }
  
  # GSI for querying by correlation_id
  global_secondary_index {
    name            = "correlation-id-index"
    hash_key        = "correlation_id"
    range_key       = "timestamp"
    projection_type = "ALL"
  }
  
  # TTL for automatic cleanup after 90 days (compliance requirement)
  ttl {
    attribute_name = "ttl"
    enabled        = true
  }
  
  point_in_time_recovery {
    enabled = true
  }
  
  tags = local.common_tags
}

# DynamoDB Table for Do Not Call List
resource "aws_dynamodb_table" "voice_dnc_list" {
  name           = "${local.name_prefix}-dnc-list"
  billing_mode   = "PAY_PER_REQUEST"
  hash_key       = "phone_e164"
  
  attribute {
    name = "phone_e164"
    type = "S"
  }
  
  point_in_time_recovery {
    enabled = true
  }
  
  tags = local.common_tags
}

# SSM Parameter for Kill Switch
resource "aws_ssm_parameter" "voice_agent_enabled" {
  name  = "/medmatch/voice-agent/enabled"
  type  = "String"
  value = "true"
  description = "Kill switch for MedMatch Voice Agent - set to 'false' to disable all calls"
  
  tags = local.common_tags
}

# SSM Parameter for Webhook URL
resource "aws_ssm_parameter" "webhook_url" {
  name  = "/medmatch/voice-agent/webhook-url"
  type  = "String"
  value = var.webhook_url
  description = "Webhook URL for sending VOICE_OUTCOME events to Mladen's system"
  
  tags = local.common_tags
}

# IAM Role for Lambda Function
resource "aws_iam_role" "lambda_role" {
  name = "${local.name_prefix}-lambda-role"
  
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      }
    ]
  })
  
  tags = local.common_tags
}

# IAM Policy for Lambda Function
resource "aws_iam_policy" "lambda_policy" {
  name        = "${local.name_prefix}-lambda-policy"
  description = "IAM policy for MedMatch Voice Agent Lambda function"
  
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # CloudWatch Logs
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:${var.aws_region}:*:*"
      },
      {
        # SQS permissions
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:GetQueueAttributes",
          "sqs:SendMessage"
        ]
        Resource = [
          aws_sqs_queue.voice_triggers.arn,
          aws_sqs_queue.voice_triggers_dlq.arn
        ]
      },
      {
        # DynamoDB permissions
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem",
          "dynamodb:Query",
          "dynamodb:Scan"
        ]
        Resource = [
          aws_dynamodb_table.voice_call_attempts.arn,
          "${aws_dynamodb_table.voice_call_attempts.arn}/index/*",
          aws_dynamodb_table.voice_audit_log.arn,
          "${aws_dynamodb_table.voice_audit_log.arn}/index/*",
          aws_dynamodb_table.voice_dnc_list.arn
        ]
      },
      {
        # SSM Parameter Store permissions
        Effect = "Allow"
        Action = [
          "ssm:GetParameter",
          "ssm:GetParameters",
          "ssm:PutParameter"
        ]
        Resource = [
          aws_ssm_parameter.voice_agent_enabled.arn,
          aws_ssm_parameter.webhook_url.arn,
          "arn:aws:ssm:${var.aws_region}:*:parameter/medmatch/voice-agent/*"
        ]
      },
      {
        # Secrets Manager permissions
        Effect = "Allow"
        Action = [
          "secretsmanager:GetSecretValue"
        ]
        Resource = [
          "arn:aws:secretsmanager:${var.aws_region}:*:secret:medmatch/voice-agent/*"
        ]
      }
    ]
  })
  
  tags = local.common_tags
}

# Attach policy to role
resource "aws_iam_role_policy_attachment" "lambda_policy_attachment" {
  role       = aws_iam_role.lambda_role.name
  policy_arn = aws_iam_policy.lambda_policy.arn
}

# Lambda function for Call Initiation (processes SQS triggers)
resource "aws_lambda_function" "voice_agent_lambda" {
  function_name = "${local.name_prefix}-call-initiator"
  role          = aws_iam_role.lambda_role.arn
  
  # Placeholder for deployment package
  filename         = var.lambda_deployment_package
  source_code_hash = filesha256(var.lambda_deployment_package)
  
  handler = "medmatch_voice_agent.lambda_handler.lambda_handler"
  runtime = "python3.11"
  timeout = 150  # 2.5 minutes
  
  environment {
    variables = {
      ENVIRONMENT                = var.environment
      SQS_QUEUE_URL             = aws_sqs_queue.voice_triggers.url
      CALL_ATTEMPTS_TABLE       = aws_dynamodb_table.voice_call_attempts.name
      AUDIT_LOG_TABLE           = aws_dynamodb_table.voice_audit_log.name
      DNC_LIST_TABLE            = aws_dynamodb_table.voice_dnc_list.name
      LIVEKIT_URL               = var.livekit_url
      LIVEKIT_API_KEY           = var.livekit_api_key
      LIVEKIT_API_SECRET        = var.livekit_api_secret
    }
  }
  
  tags = local.common_tags
}

# Lambda function for Outcome Processing (processes VOICE_OUTCOME callbacks)
resource "aws_lambda_function" "outcome_processor_lambda" {
  function_name = "${local.name_prefix}-outcome-processor"
  role          = aws_iam_role.lambda_role.arn
  
  # Same deployment package but different handler
  filename         = var.lambda_deployment_package
  source_code_hash = filesha256(var.lambda_deployment_package)
  
  handler = "medmatch_voice_agent.outcome_processor.lambda_handler"
  runtime = "python3.11"
  timeout = 60  # 1 minute (shorter than call initiator)
  
  environment {
    variables = {
      ENVIRONMENT                = var.environment
      SQS_QUEUE_URL             = aws_sqs_queue.voice_triggers.url
      CALL_ATTEMPTS_TABLE       = aws_dynamodb_table.voice_call_attempts.name
      AUDIT_LOG_TABLE           = aws_dynamodb_table.voice_audit_log.name
      DNC_LIST_TABLE            = aws_dynamodb_table.voice_dnc_list.name
    }
  }
  
  tags = local.common_tags
}

# Lambda Function URL for Outcome Processor (HTTP endpoint for VOICE_OUTCOME callbacks)
resource "aws_lambda_function_url" "outcome_processor_url" {
  function_name      = aws_lambda_function.outcome_processor_lambda.function_name
  authorization_type = "NONE"  # Public endpoint - consider AWS_IAM for production
  
  cors {
    allow_credentials = false
    allow_methods     = ["POST"]
    allow_origins     = ["*"]  # Consider restricting in production
    allow_headers     = ["content-type", "x-correlation-id", "user-agent"]
    max_age          = 86400
  }
}

# SQS trigger for Lambda
resource "aws_lambda_event_source_mapping" "sqs_trigger" {
  event_source_arn = aws_sqs_queue.voice_triggers.arn
  function_name    = aws_lambda_function.voice_agent_lambda.arn
  batch_size       = 1
  enabled          = true
  
  # Configure partial batch failure handling
  function_response_types = ["ReportBatchItemFailures"]
}

# CloudWatch Log Group for Call Initiator Lambda
resource "aws_cloudwatch_log_group" "lambda_logs" {
  name              = "/aws/lambda/${aws_lambda_function.voice_agent_lambda.function_name}"
  retention_in_days = 30
  
  tags = local.common_tags
}

# CloudWatch Log Group for Outcome Processor Lambda
resource "aws_cloudwatch_log_group" "outcome_processor_logs" {
  name              = "/aws/lambda/${aws_lambda_function.outcome_processor_lambda.function_name}"
  retention_in_days = 30
  
  tags = local.common_tags
}
