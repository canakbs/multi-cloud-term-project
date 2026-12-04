resource "random_id" "suffix" {
  byte_length = 4
}

# ---------------------------------------------------------------------------
# Private S3 Bucket for PDF Lecture Notes
# ---------------------------------------------------------------------------
resource "aws_s3_bucket" "pdfs" {
  bucket        = "${var.project_name}-pdfs-${random_id.suffix.hex}"
  force_destroy = var.force_destroy_bucket
}

resource "aws_s3_bucket_public_access_block" "pdfs" {
  bucket = aws_s3_bucket.pdfs.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "pdfs" {
  bucket = aws_s3_bucket.pdfs.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "pdfs" {
  bucket = aws_s3_bucket.pdfs.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_cors_configuration" "pdfs" {
  bucket = aws_s3_bucket.pdfs.id

  cors_rule {
    allowed_headers = ["*"]
    allowed_methods = ["GET", "PUT", "HEAD"]
    allowed_origins = var.allowed_origins
    expose_headers  = ["ETag"]
    max_age_seconds = 3000
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "pdfs" {
  bucket = aws_s3_bucket.pdfs.id

  rule {
    id     = "abort-incomplete-multipart-uploads"
    status = "Enabled"

    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

# ---------------------------------------------------------------------------
# DynamoDB Table for Note Metadata (On-Demand, scales to zero)
# ---------------------------------------------------------------------------
resource "aws_dynamodb_table" "notes" {
  name         = "${var.project_name}-notes-${var.environment}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "user_id"
  range_key    = "note_id"

  attribute {
    name = "user_id"
    type = "S"
  }

  attribute {
    name = "note_id"
    type = "S"
  }

  server_side_encryption {
    enabled = true
  }
}

# ---------------------------------------------------------------------------
# AWS Lambda Function triggered by S3 ObjectCreated (.pdf)
# ---------------------------------------------------------------------------
resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${var.project_name}-pdf-processor-${var.environment}"
  retention_in_days = 7
}

resource "aws_iam_role" "lambda_exec" {
  name = "${var.project_name}-lambda-exec-${var.environment}"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_role_policy" "lambda_exec" {
  name = "${var.project_name}-lambda-least-privilege"
  role = aws_iam_role.lambda_exec.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "${aws_cloudwatch_log_group.lambda.arn}:*"
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject"
        ]
        Resource = "${aws_s3_bucket.pdfs.arn}/notes/*"
      },
      {
        Effect = "Allow"
        Action = [
          "dynamodb:UpdateItem"
        ]
        Resource = aws_dynamodb_table.notes.arn
      }
    ]
  })
}

resource "aws_lambda_function" "pdf_processor" {
  function_name    = "${var.project_name}-pdf-processor-${var.environment}"
  role             = aws_iam_role.lambda_exec.arn
  runtime          = "python3.12"
  handler          = "handler.lambda_handler"
  architectures    = ["x86_64"]
  memory_size      = 256
  timeout          = 30
  filename         = var.lambda_zip_path
  source_code_hash = filebase64sha256(var.lambda_zip_path)

  environment {
    variables = {
      DYNAMODB_TABLE_NAME = aws_dynamodb_table.notes.name
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.lambda,
    aws_iam_role_policy.lambda_exec
  ]
}

resource "aws_lambda_permission" "allow_s3" {
  statement_id  = "AllowExecutionFromS3Bucket"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.pdf_processor.function_name
  principal     = "s3.amazonaws.com"
  source_arn    = aws_s3_bucket.pdfs.arn
}

resource "aws_s3_bucket_notification" "pdf_uploaded" {
  bucket = aws_s3_bucket.pdfs.id

  lambda_function {
    lambda_function_arn = aws_lambda_function.pdf_processor.arn
    events              = ["s3:ObjectCreated:*"]
    filter_prefix       = "notes/"
    filter_suffix       = ".pdf"
  }

  depends_on = [aws_lambda_permission.allow_s3]
}

# ---------------------------------------------------------------------------
# Least-Privilege IAM Identity + Secrets Manager for Azure-Hosted API
# ---------------------------------------------------------------------------
resource "aws_iam_user" "azure_api_client" {
  name = "${var.project_name}-azure-api-client-${var.environment}"
}

resource "aws_iam_user_policy" "azure_api_client" {
  name = "${var.project_name}-azure-api-least-privilege"
  user = aws_iam_user.azure_api_client.name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject",
          "s3:DeleteObject"
        ]
        Resource = "${aws_s3_bucket.pdfs.arn}/notes/*"
      },
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem",
          "dynamodb:Query"
        ]
        Resource = aws_dynamodb_table.notes.arn
      }
    ]
  })
}

resource "aws_iam_access_key" "azure_api_client" {
  user = aws_iam_user.azure_api_client.name
}

resource "aws_secretsmanager_secret" "api_aws_credentials" {
  name                    = "${var.project_name}/${var.environment}/azure-api-aws-credentials"
  description             = "Least-privilege AWS credentials used by the Azure Container Apps API."
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "api_aws_credentials" {
  secret_id = aws_secretsmanager_secret.api_aws_credentials.id
  secret_string = jsonencode({
    aws_access_key_id     = aws_iam_access_key.azure_api_client.id
    aws_secret_access_key = aws_iam_access_key.azure_api_client.secret
  })
}
