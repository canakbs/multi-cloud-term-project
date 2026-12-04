"""Local helper that emulates S3 -> Lambda triggering against LocalStack."""

import os
import sys
import time

import boto3
from botocore.exceptions import ClientError

sys.path.insert(0, "/workspace/lambda")
from handler import lambda_handler  # noqa: E402


def main() -> None:
    endpoint_url = os.environ["AWS_ENDPOINT_URL"]
    region = os.environ.get("AWS_REGION", "eu-central-1")
    bucket = os.environ["S3_BUCKET_NAME"]
    table_name = os.environ["DYNAMODB_TABLE_NAME"]

    s3 = boto3.client("s3", region_name=region, endpoint_url=endpoint_url)
    table = boto3.resource("dynamodb", region_name=region, endpoint_url=endpoint_url).Table(
        table_name
    )

    print("Local Lambda watcher running (emulating S3 ObjectCreated -> Lambda)...", flush=True)
    while True:
        try:
            resp = table.scan(
                FilterExpression="#s = :processing",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":processing": "processing"},
            )
            for item in resp.get("Items", []):
                key = item.get("s3_key")
                if not key:
                    continue
                try:
                    s3.head_object(Bucket=bucket, Key=key)
                except ClientError:
                    continue

                event = {
                    "Records": [
                        {
                            "s3": {
                                "bucket": {"name": bucket},
                                "object": {"key": key},
                            }
                        }
                    ]
                }
                print(f"Triggering local Lambda handler for s3://{bucket}/{key}", flush=True)
                lambda_handler(event, None)
        except Exception as exc:
            print(f"Watcher error: {exc}", flush=True)

        time.sleep(2)


if __name__ == "__main__":
    main()
