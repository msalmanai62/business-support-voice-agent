# MedMatch Voice Agent - Terraform Outputs
# Output values for AWS infrastructure resources

output "sqs_queue_url" {
  description = "URL of the main SQS queue for voice triggers"
  value       = aws_sqs_queue.voice_triggers.url
}

output "sqs_queue_arn" {
  description = "ARN of the main SQS queue for voice triggers"
  value       = aws_sqs_queue.voice_triggers.arn
}

output "sqs_dlq_url" {
  description = "URL of the dead letter queue"
  value       = aws_sqs_queue.voice_triggers_dlq.url
}

output "sqs_dlq_arn" {
  description = "ARN of the dead letter queue"
  value       = aws_sqs_queue.voice_triggers_dlq.arn
}

output "call_initiator_function_name" {
  description = "Name of the Call Initiator Lambda function"
  value       = aws_lambda_function.voice_agent_lambda.function_name
}

output "call_initiator_function_arn" {
  description = "ARN of the Call Initiator Lambda function"
  value       = aws_lambda_function.voice_agent_lambda.arn
}

output "outcome_processor_function_name" {
  description = "Name of the Outcome Processor Lambda function"
  value       = aws_lambda_function.outcome_processor_lambda.function_name
}

output "outcome_processor_function_arn" {
  description = "ARN of the Outcome Processor Lambda function"
  value       = aws_lambda_function.outcome_processor_lambda.arn
}

output "outcome_processor_function_url" {
  description = "Function URL for the Outcome Processor Lambda (for VOICE_OUTCOME callbacks)"
  value       = aws_lambda_function_url.outcome_processor_url.function_url
}

# Legacy outputs for backward compatibility
output "lambda_function_name" {
  description = "Name of the main Lambda function (legacy - use call_initiator_function_name)"
  value       = aws_lambda_function.voice_agent_lambda.function_name
}

output "lambda_function_arn" {
  description = "ARN of the main Lambda function (legacy - use call_initiator_function_arn)"
  value       = aws_lambda_function.voice_agent_lambda.arn
}

output "lambda_role_arn" {
  description = "ARN of the Lambda execution role"
  value       = aws_iam_role.lambda_role.arn
}

output "call_attempts_table_name" {
  description = "Name of the DynamoDB table for call attempts"
  value       = aws_dynamodb_table.voice_call_attempts.name
}

output "call_attempts_table_arn" {
  description = "ARN of the DynamoDB table for call attempts"
  value       = aws_dynamodb_table.voice_call_attempts.arn
}

output "audit_log_table_name" {
  description = "Name of the DynamoDB table for audit logs"
  value       = aws_dynamodb_table.voice_audit_log.name
}

output "audit_log_table_arn" {
  description = "ARN of the DynamoDB table for audit logs"
  value       = aws_dynamodb_table.voice_audit_log.arn
}

output "dnc_list_table_name" {
  description = "Name of the DynamoDB table for Do Not Call list"
  value       = aws_dynamodb_table.voice_dnc_list.name
}

output "dnc_list_table_arn" {
  description = "ARN of the DynamoDB table for Do Not Call list"
  value       = aws_dynamodb_table.voice_dnc_list.arn
}

output "kill_switch_parameter_name" {
  description = "SSM Parameter name for the kill switch"
  value       = aws_ssm_parameter.voice_agent_enabled.name
}

output "webhook_url_parameter_name" {
  description = "SSM Parameter name for the webhook URL"
  value       = aws_ssm_parameter.webhook_url.name
}

output "cloudwatch_log_group_name" {
  description = "Name of the CloudWatch log group for Lambda"
  value       = aws_cloudwatch_log_group.lambda_logs.name
}

# Environment-specific outputs for integration
output "environment_config" {
  description = "Environment configuration for application deployment"
  value = {
    environment                = var.environment
    aws_region                = var.aws_region
    sqs_queue_url             = aws_sqs_queue.voice_triggers.url
    call_attempts_table       = aws_dynamodb_table.voice_call_attempts.name
    audit_log_table           = aws_dynamodb_table.voice_audit_log.name
    dnc_list_table            = aws_dynamodb_table.voice_dnc_list.name
    lambda_function_name      = aws_lambda_function.voice_agent_lambda.function_name
    kill_switch_parameter     = aws_ssm_parameter.voice_agent_enabled.name
    webhook_url_parameter     = aws_ssm_parameter.webhook_url.name
  }
  sensitive = false
}

# Infrastructure resource names for scripts
output "resource_names" {
  description = "Resource names for deployment and testing scripts"
  value = {
    sqs_queue_name            = aws_sqs_queue.voice_triggers.name
    sqs_dlq_name              = aws_sqs_queue.voice_triggers_dlq.name
    lambda_function_name      = aws_lambda_function.voice_agent_lambda.function_name
    lambda_role_name          = aws_iam_role.lambda_role.name
    call_attempts_table_name  = aws_dynamodb_table.voice_call_attempts.name
    audit_log_table_name      = aws_dynamodb_table.voice_audit_log.name
    dnc_list_table_name       = aws_dynamodb_table.voice_dnc_list.name
    cloudwatch_log_group_name = aws_cloudwatch_log_group.lambda_logs.name
  }
}

# Configuration for external integrations
output "integration_endpoints" {
  description = "Endpoints for external system integration"
  value = {
    sqs_queue_url    = aws_sqs_queue.voice_triggers.url
    webhook_endpoint = var.webhook_url
    aws_region       = var.aws_region
    environment      = var.environment
  }
  sensitive = false
}
