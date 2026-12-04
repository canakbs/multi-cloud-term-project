variable "project_name" {
  description = "Short project identifier used in resource names."
  type        = string
  default     = "notarsiv"
}

variable "environment" {
  description = "Deployment environment name."
  type        = string
  default     = "prod"
}

variable "aws_region" {
  description = "AWS region for S3, DynamoDB, Lambda, and Secrets Manager."
  type        = string
  default     = "eu-central-1"
}

variable "allowed_origins" {
  description = "Allowed CORS origins for direct browser uploads/downloads against the private S3 bucket."
  type        = list(string)
  default = [
    "https://*.azurestaticapps.net",
    "http://localhost:5173"
  ]
}

variable "lambda_zip_path" {
  description = "Path to the built AWS Lambda deployment zip."
  type        = string
  default     = "../../app/lambda/dist/lambda.zip"
}

variable "force_destroy_bucket" {
  description = "Allow Terraform destroy to delete the S3 bucket even when it contains objects."
  type        = bool
  default     = true
}
