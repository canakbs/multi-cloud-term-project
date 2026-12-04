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

variable "location" {
  description = "Azure region for Resource Group, Container Apps, Log Analytics, and Key Vault."
  type        = string
  default     = "polandcentral"
}

variable "static_web_app_location" {
  description = "Azure region for Static Web Apps (only supported in westeurope, eastus2, westus2, centralus, eastasia)."
  type        = string
  default     = "eastus2"
}

variable "container_image" {
  description = "Full container image URI for the FastAPI backend (e.g. ghcr.io/owner/repo/notarsiv-api:latest)."
  type        = string
}

variable "entra_tenant_id" {
  description = "Microsoft Entra ID tenant ID (or 'common' for multi-tenant + personal Microsoft accounts)."
  type        = string
  default     = "common"
}

variable "entra_client_id" {
  description = "Microsoft Entra ID Application (client) ID."
  type        = string
}

variable "aws_region" {
  description = "AWS region hosting S3 and DynamoDB."
  type        = string
  default     = "eu-central-1"
}

variable "aws_s3_bucket_name" {
  description = "Private AWS S3 bucket name from the AWS Terraform stack."
  type        = string
}

variable "aws_dynamodb_table_name" {
  description = "AWS DynamoDB table name from the AWS Terraform stack."
  type        = string
}

variable "aws_access_key_id" {
  description = "Least-privilege AWS access key ID stored securely in Azure Key Vault."
  type        = string
  sensitive   = true
}

variable "aws_secret_access_key" {
  description = "Least-privilege AWS secret access key stored securely in Azure Key Vault."
  type        = string
  sensitive   = true
}

variable "extra_cors_origins" {
  description = "Additional CORS origins besides the Azure Static Web App hostname."
  type        = list(string)
  default     = ["http://localhost:5173"]
}
