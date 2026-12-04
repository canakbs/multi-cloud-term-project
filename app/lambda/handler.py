import hashlib
import io
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote_plus

import boto3
from pypdf import PdfReader

logger = logging.getLogger()
logger.setLevel(logging.INFO)

KEY_PATTERN = re.compile(r"^notes/(?P<user_id>[^/]+)/(?P<note_id>[^/]+)\.pdf$", re.IGNORECASE)


def parse_s3_key(key: str) -> tuple[str, str] | None:
    match = KEY_PATTERN.match(key)
    if not match:
        return None
    return match.group("user_id"), match.group("note_id")


def inspect_pdf_bytes(raw_bytes: bytes) -> dict[str, Any]:
    if not raw_bytes.startswith(b"%PDF-"):
        raise ValueError("Uploaded file is not a valid PDF document.")

    reader = PdfReader(io.BytesIO(raw_bytes))
    if reader.is_encrypted:
        # Attempt empty-password decrypt; fail gracefully if password-protected
        if reader.decrypt("") == 0:
            raise ValueError("Password-protected PDFs cannot be inspected.")

    page_count = len(reader.pages)
    sha256 = hashlib.sha256(raw_bytes).hexdigest()

    pdf_title: str | None = None
    if reader.metadata and reader.metadata.title:
        candidate = str(reader.metadata.title).strip()
        if candidate:
            pdf_title = candidate[:200]

    return {
        "page_count": page_count,
        "file_size_bytes": len(raw_bytes),
        "sha256": sha256,
        "pdf_title": pdf_title,
    }


def process_record(
    record: dict[str, Any],
    *,
    s3_client: Any,
    dynamodb_table: Any,
) -> dict[str, Any]:
    bucket = record["s3"]["bucket"]["name"]
    raw_key = record["s3"]["object"]["key"]
    key = unquote_plus(raw_key)

    parsed = parse_s3_key(key)
    if not parsed:
        logger.info("Skipping non-note S3 object key: %s", key)
        return {"key": key, "skipped": True}

    user_id, note_id = parsed
    now = datetime.now(timezone.utc).isoformat()
    logger.info("Processing PDF s3://%s/%s for user=%s note=%s", bucket, key, user_id, note_id)

    try:
        obj = s3_client.get_object(Bucket=bucket, Key=key)
        raw_bytes = obj["Body"].read()
        meta = inspect_pdf_bytes(raw_bytes)

        update_expr = (
            "SET #status = :status, "
            "page_count = :page_count, "
            "file_size_bytes = :file_size_bytes, "
            "sha256 = :sha256, "
            "processed_at = :processed_at, "
            "updated_at = :updated_at"
        )
        expr_values: dict[str, Any] = {
            ":status": "ready",
            ":page_count": meta["page_count"],
            ":file_size_bytes": meta["file_size_bytes"],
            ":sha256": meta["sha256"],
            ":processed_at": now,
            ":updated_at": now,
        }
        if meta["pdf_title"]:
            update_expr += ", pdf_title = :pdf_title"
            expr_values[":pdf_title"] = meta["pdf_title"]

        update_expr += " REMOVE error_message"

        dynamodb_table.update_item(
            Key={"user_id": user_id, "note_id": note_id},
            UpdateExpression=update_expr,
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues=expr_values,
        )
        logger.info(
            "Updated note=%s: status=ready, pages=%s, bytes=%s",
            note_id,
            meta["page_count"],
            meta["file_size_bytes"],
        )
        return {"key": key, "status": "ready", **meta}
    except Exception as exc:
        error_text = str(exc)[:300] or "Failed to inspect PDF."
        logger.exception("Error processing PDF s3://%s/%s: %s", bucket, key, error_text)
        dynamodb_table.update_item(
            Key={"user_id": user_id, "note_id": note_id},
            UpdateExpression=(
                "SET #status = :status, error_message = :err, "
                "processed_at = :processed_at, updated_at = :updated_at"
            ),
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":status": "error",
                ":err": error_text,
                ":processed_at": now,
                ":updated_at": now,
            },
        )
        return {"key": key, "status": "error", "error": error_text}


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    table_name = os.environ["DYNAMODB_TABLE_NAME"]
    region = os.environ.get("AWS_REGION", "eu-central-1")
    endpoint_url = os.environ.get("AWS_ENDPOINT_URL") or None

    kwargs: dict[str, Any] = {"region_name": region}
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url

    s3_client = boto3.client("s3", **kwargs)
    dynamodb_table = boto3.resource("dynamodb", **kwargs).Table(table_name)

    results = []
    for record in event.get("Records", []):
        results.append(process_record(record, s3_client=s3_client, dynamodb_table=dynamodb_table))

    return {"processed": len(results), "results": results}
