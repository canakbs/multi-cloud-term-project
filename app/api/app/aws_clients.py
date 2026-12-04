from decimal import Decimal
from functools import lru_cache
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import Settings, get_settings


def _normalize_decimals(obj: Any) -> Any:
    if isinstance(obj, list):
        return [_normalize_decimals(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _normalize_decimals(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    return obj


class AWSStorageService:
    """Cross-cloud client used by the Azure-hosted API to access AWS S3 and DynamoDB."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        client_kwargs: dict[str, Any] = {"region_name": settings.aws_region}
        if settings.aws_endpoint_url:
            client_kwargs["endpoint_url"] = settings.aws_endpoint_url

        s3_config = Config(signature_version="s3v4")
        self._s3 = boto3.client("s3", config=s3_config, **client_kwargs)

        # Optional separate endpoint URL so LocalStack presigned URLs resolve from host browser
        presign_kwargs: dict[str, Any] = {"region_name": settings.aws_region}
        if settings.aws_public_s3_endpoint_url:
            presign_kwargs["endpoint_url"] = settings.aws_public_s3_endpoint_url
        elif settings.aws_endpoint_url:
            presign_kwargs["endpoint_url"] = settings.aws_endpoint_url
        self._s3_presign = boto3.client("s3", config=s3_config, **presign_kwargs)

        dynamodb = boto3.resource("dynamodb", **client_kwargs)
        self._table = dynamodb.Table(settings.dynamodb_table_name)

    def list_notes(self, user_id: str) -> list[dict[str, Any]]:
        response = self._table.query(
            KeyConditionExpression=Key("user_id").eq(user_id),
        )
        items = [_normalize_decimals(item) for item in response.get("Items", [])]
        items.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return items

    def get_note(self, user_id: str, note_id: str) -> dict[str, Any] | None:
        response = self._table.get_item(Key={"user_id": user_id, "note_id": note_id})
        item = response.get("Item")
        return _normalize_decimals(item) if item else None

    def put_note(self, item: dict[str, Any]) -> None:
        clean_item = {k: v for k, v in item.items() if v is not None}
        self._table.put_item(Item=clean_item)

    def update_note(
        self,
        user_id: str,
        note_id: str,
        *,
        title: str | None = None,
        course: str | None = None,
        updated_at: str,
    ) -> dict[str, Any] | None:
        expr_parts = ["#updated_at = :updated_at"]
        expr_names = {"#updated_at": "updated_at"}
        expr_values: dict[str, Any] = {":updated_at": updated_at}

        if title is not None:
            expr_parts.append("#title = :title")
            expr_names["#title"] = "title"
            expr_values[":title"] = title
        if course is not None:
            expr_parts.append("#course = :course")
            expr_names["#course"] = "course"
            expr_values[":course"] = course

        try:
            response = self._table.update_item(
                Key={"user_id": user_id, "note_id": note_id},
                UpdateExpression="SET " + ", ".join(expr_parts),
                ExpressionAttributeNames=expr_names,
                ExpressionAttributeValues=expr_values,
                ConditionExpression="attribute_exists(note_id)",
                ReturnValues="ALL_NEW",
            )
            return _normalize_decimals(response["Attributes"])
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return None
            raise

    def delete_note(self, user_id: str, note_id: str, s3_key: str) -> None:
        try:
            self._s3.delete_object(Bucket=self.settings.s3_bucket_name, Key=s3_key)
        except ClientError:
            # S3 delete is idempotent; proceed with metadata deletion even if object wasn't uploaded
            pass
        self._table.delete_item(Key={"user_id": user_id, "note_id": note_id})

    def generate_upload_url(self, s3_key: str) -> str:
        return self._s3_presign.generate_presigned_url(
            ClientMethod="put_object",
            Params={
                "Bucket": self.settings.s3_bucket_name,
                "Key": s3_key,
                "ContentType": "application/pdf",
            },
            ExpiresIn=self.settings.presign_expiry_seconds,
        )

    def generate_download_url(self, s3_key: str, filename: str) -> str:
        safe_filename = filename.replace('"', "").replace("\r", "").replace("\n", "")
        return self._s3_presign.generate_presigned_url(
            ClientMethod="get_object",
            Params={
                "Bucket": self.settings.s3_bucket_name,
                "Key": s3_key,
                "ResponseContentDisposition": f'inline; filename="{safe_filename}"',
                "ResponseContentType": "application/pdf",
            },
            ExpiresIn=self.settings.presign_expiry_seconds,
        )


@lru_cache
def get_aws_storage() -> AWSStorageService:
    return AWSStorageService(get_settings())
