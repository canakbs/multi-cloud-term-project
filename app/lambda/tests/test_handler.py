import io
from unittest.mock import MagicMock

from pypdf import PdfWriter

from handler import inspect_pdf_bytes, parse_s3_key, process_record


def _make_sample_pdf(num_pages: int = 3, title: str = "Cloud Computing Notes") -> bytes:
    writer = PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=595, height=842)
    writer.add_metadata({"/Title": title})
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_parse_s3_key() -> None:
    assert parse_s3_key("notes/user-1/note-2.pdf") == ("user-1", "note-2")
    assert parse_s3_key("other/file.pdf") is None
    assert parse_s3_key("notes/user-1/image.png") is None


def test_inspect_pdf_bytes_valid() -> None:
    pdf_bytes = _make_sample_pdf(num_pages=4, title="Lecture 04")
    meta = inspect_pdf_bytes(pdf_bytes)
    assert meta["page_count"] == 4
    assert meta["file_size_bytes"] == len(pdf_bytes)
    assert meta["pdf_title"] == "Lecture 04"
    assert len(meta["sha256"]) == 64


def test_process_record_updates_dynamodb_ready() -> None:
    pdf_bytes = _make_sample_pdf(num_pages=2)
    s3_client = MagicMock()
    s3_client.get_object.return_value = {"Body": io.BytesIO(pdf_bytes)}
    table = MagicMock()

    record = {
        "s3": {
            "bucket": {"name": "notarsiv-pdfs-test"},
            "object": {"key": "notes/user-42/note-99.pdf"},
        }
    }

    res = process_record(record, s3_client=s3_client, dynamodb_table=table)
    assert res["status"] == "ready"
    assert res["page_count"] == 2
    table.update_item.assert_called_once()
    call_kwargs = table.update_item.call_args.kwargs
    assert call_kwargs["Key"] == {"user_id": "user-42", "note_id": "note-99"}
    assert call_kwargs["ExpressionAttributeValues"][":status"] == "ready"
    assert call_kwargs["ExpressionAttributeValues"][":page_count"] == 2


def test_process_record_marks_corrupt_file_error() -> None:
    s3_client = MagicMock()
    s3_client.get_object.return_value = {"Body": io.BytesIO(b"not a real pdf")}
    table = MagicMock()

    record = {
        "s3": {
            "bucket": {"name": "notarsiv-pdfs-test"},
            "object": {"key": "notes/user-42/bad-note.pdf"},
        }
    }

    res = process_record(record, s3_client=s3_client, dynamodb_table=table)
    assert res["status"] == "error"
    call_kwargs = table.update_item.call_args.kwargs
    assert call_kwargs["ExpressionAttributeValues"][":status"] == "error"
    assert "not a valid PDF" in call_kwargs["ExpressionAttributeValues"][":err"]
