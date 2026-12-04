from datetime import datetime, timezone
from pathlib import PurePosixPath
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app.auth import get_current_user
from app.aws_clients import AWSStorageService, get_aws_storage
from app.config import Settings, get_settings
from app.models import (
    CreateUploadRequest,
    CreateUploadResponse,
    DownloadUrlResponse,
    HealthResponse,
    NoteItem,
    UpdateNoteRequest,
    UserProfile,
)


def create_app() -> FastAPI:
    settings = get_settings()

    application = FastAPI(
        title="NotArşiv API",
        description="Multi-cloud lecture notes archive backend (Azure Container Apps -> AWS S3 & DynamoDB).",
        version="1.0.0",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health(cfg: Settings = Depends(get_settings)) -> HealthResponse:
        return HealthResponse(
            status="ok",
            service=cfg.app_name,
            compute_cloud="azure",
            storage_cloud="aws",
            auth_mode=cfg.auth_mode,
            timestamp=datetime.now(timezone.utc),
        )

    @application.get("/api/me", response_model=UserProfile, tags=["auth"])
    def get_me(user: UserProfile = Depends(get_current_user)) -> UserProfile:
        return user

    @application.get("/api/notes", response_model=list[NoteItem], tags=["notes"])
    def list_notes(
        user: UserProfile = Depends(get_current_user),
        storage: AWSStorageService = Depends(get_aws_storage),
    ) -> list[NoteItem]:
        items = storage.list_notes(user.user_id)
        return [NoteItem(**item) for item in items]

    @application.post(
        "/api/notes/upload-url",
        response_model=CreateUploadResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["notes"],
    )
    def create_upload_url(
        payload: CreateUploadRequest,
        user: UserProfile = Depends(get_current_user),
        storage: AWSStorageService = Depends(get_aws_storage),
        cfg: Settings = Depends(get_settings),
    ) -> CreateUploadResponse:
        if payload.file_size_bytes > cfg.max_file_size_bytes:
            max_mb = cfg.max_file_size_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of {max_mb} MB.",
            )

        note_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        clean_filename = PurePosixPath(payload.filename.replace("\\", "/")).name
        title = (payload.title or PurePosixPath(clean_filename).stem).strip() or "Untitled Note"
        s3_key = f"notes/{user.user_id}/{note_id}.pdf"

        note_data = {
            "user_id": user.user_id,
            "note_id": note_id,
            "title": title,
            "course": payload.course,
            "filename": clean_filename,
            "s3_key": s3_key,
            "status": "processing",
            "file_size_bytes": payload.file_size_bytes,
            "created_at": now,
            "updated_at": now,
        }
        storage.put_note(note_data)
        upload_url = storage.generate_upload_url(s3_key)

        return CreateUploadResponse(
            note=NoteItem(**note_data),
            upload_url=upload_url,
            expires_in=cfg.presign_expiry_seconds,
        )

    @application.get("/api/notes/{note_id}", response_model=NoteItem, tags=["notes"])
    def get_note(
        note_id: str,
        user: UserProfile = Depends(get_current_user),
        storage: AWSStorageService = Depends(get_aws_storage),
    ) -> NoteItem:
        item = storage.get_note(user.user_id, note_id)
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
        return NoteItem(**item)

    @application.patch("/api/notes/{note_id}", response_model=NoteItem, tags=["notes"])
    def update_note(
        note_id: str,
        payload: UpdateNoteRequest,
        user: UserProfile = Depends(get_current_user),
        storage: AWSStorageService = Depends(get_aws_storage),
    ) -> NoteItem:
        if payload.title is None and payload.course is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one field to update (title or course).",
            )
        now = datetime.now(timezone.utc).isoformat()
        updated = storage.update_note(
            user.user_id,
            note_id,
            title=payload.title.strip() if payload.title else None,
            course=payload.course.strip() if payload.course else None,
            updated_at=now,
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
        return NoteItem(**updated)

    @application.get(
        "/api/notes/{note_id}/download-url",
        response_model=DownloadUrlResponse,
        tags=["notes"],
    )
    def get_download_url(
        note_id: str,
        user: UserProfile = Depends(get_current_user),
        storage: AWSStorageService = Depends(get_aws_storage),
        cfg: Settings = Depends(get_settings),
    ) -> DownloadUrlResponse:
        item = storage.get_note(user.user_id, note_id)
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
        url = storage.generate_download_url(item["s3_key"], item["filename"])
        return DownloadUrlResponse(
            note_id=note_id,
            download_url=url,
            expires_in=cfg.presign_expiry_seconds,
        )

    @application.delete(
        "/api/notes/{note_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["notes"],
    )
    def delete_note(
        note_id: str,
        user: UserProfile = Depends(get_current_user),
        storage: AWSStorageService = Depends(get_aws_storage),
    ) -> Response:
        item = storage.get_note(user.user_id, note_id)
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
        storage.delete_note(user.user_id, note_id, item["s3_key"])
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return application


app = create_app()
