output "aws_region" {
  description = "AWS region where the storage and serverless stack is deployed."
  value       = var.aws_region
}

output "s3_bucket_name" {
  description = "Private S3 bucket name storing uploaded PDF lecture notes."
  value       = aws_s3_bucket.pdfs.id
}

output "s3_bucket_arn" {
  description = "Private S3 bucket ARN."
  value       = aws_s3_bucket.pdfs.arn
}

output "dynamodb_table_name" {
  description = "DynamoDB table storing lecture note metadata."
  value       = aws_dynamodb_table.notes.name
}

output "lambda_function_name" {
  description = "AWS Lambda function triggered on S3 PDF uploads."
  value       = aws_lambda_function.pdf_processor.function_name
}

output "api_credentials_secret_arn" {
  description = "AWS Secrets Manager ARN holding the least-privilege IAM credentials for the Azure API."
  value       = aws_secretsmanager_secret.api_aws_credentials.arn
}

output "api_credentials_secret_name" {
  description = "AWS Secrets Manager name holding the least-privilege IAM credentials for the Azure API."
  value       = aws_secretsmanager_secret.api_aws_credentials.name
}
