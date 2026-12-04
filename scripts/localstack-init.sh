#!/bin/bash
set -euo pipefail

echo "Initializing LocalStack S3 bucket and DynamoDB table for notarsiv..."

awslocal s3 mb s3://notarsiv-local-pdfs || true

awslocal s3api put-bucket-cors --bucket notarsiv-local-pdfs --cors-configuration '{
  "CORSRules": [
    {
      "AllowedHeaders": ["*"],
      "AllowedMethods": ["GET", "PUT", "HEAD"],
      "AllowedOrigins": ["http://localhost:5173"],
      "ExposeHeaders": ["ETag"],
      "MaxAgeSeconds": 3000
    }
  ]
}'

awslocal dynamodb create-table \
  --table-name notarsiv-notes \
  --attribute-definitions \
    AttributeName=user_id,AttributeType=S \
    AttributeName=note_id,AttributeType=S \
  --key-schema \
    AttributeName=user_id,KeyType=HASH \
    AttributeName=note_id,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST || true

echo "LocalStack initialization complete."
