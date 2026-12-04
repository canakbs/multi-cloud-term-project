from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


NoteStatus = Literal["processing", "ready", "error"]


class UserProfile(BaseModel):
    user_id: str
    name: str
    email: str


class CreateUploadRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    title: str | None = Field(default=None, max_length=200)
    course: str = Field(default="General", min_length=1, max_length=80)
    file_size_bytes: int = Field(..., gt=0)

    @field_validator("filename")
    @classmethod
    def must_be_pdf(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.lower().endswith(".pdf"):
            raise ValueError("Only PDF files (.pdf) are supported.")
        return cleaned

    @field_validator("course")
    @classmethod
    def clean_course(cls, value: str) -> str:
        cleaned = value.strip()
        return cleaned or "General"


class UpdateNoteRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    course: str | None = Field(default=None, min_length=1, max_length=80)


class NoteItem(BaseModel):
    user_id: str
    note_id: str
    title: str
    course: str
    filename: str
    s3_key: str
    status: NoteStatus = "processing"
    page_count: int | None = None
    file_size_bytes: int | None = None
    sha256: str | None = None
    pdf_title: str | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str
    processed_at: str | None = None


class CreateUploadResponse(BaseModel):
    note: NoteItem
    upload_url: str
    expires_in: int


class DownloadUrlResponse(BaseModel):
    note_id: str
    download_url: str
    expires_in: int


class HealthResponse(BaseModel):
    status: str
    service: str
    compute_cloud: str
    storage_cloud: str
    auth_mode: str
    timestamp: datetime
