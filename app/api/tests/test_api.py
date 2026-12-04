from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.auth import get_current_user, verify_entra_token
from app.aws_clients import get_aws_storage
from app.config import Settings
from app.main import create_app
from app.models import UserProfile


class FakeStorage:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}
        self.deleted_keys: list[str] = []

    def list_notes(self, user_id: str) -> list[dict[str, Any]]:
        result = [v for (uid, _), v in self.items.items() if uid == user_id]
        result.sort(key=lambda x: x["created_at"], reverse=True)
        return result

    def get_note(self, user_id: str, note_id: str) -> dict[str, Any] | None:
        return self.items.get((user_id, note_id))

    def put_note(self, item: dict[str, Any]) -> None:
        self.items[(item["user_id"], item["note_id"])] = dict(item)

    def update_note(
        self,
        user_id: str,
        note_id: str,
        *,
        title: str | None = None,
        course: str | None = None,
        updated_at: str,
    ) -> dict[str, Any] | None:
        item = self.items.get((user_id, note_id))
        if not item:
            return None
        if title is not None:
            item["title"] = title
        if course is not None:
            item["course"] = course
        item["updated_at"] = updated_at
        return dict(item)

    def delete_note(self, user_id: str, note_id: str, s3_key: str) -> None:
        self.deleted_keys.append(s3_key)
        self.items.pop((user_id, note_id), None)

    def generate_upload_url(self, s3_key: str) -> str:
        return f"https://s3.eu-central-1.amazonaws.com/test-bucket/{s3_key}?signature=put"

    def generate_download_url(self, s3_key: str, filename: str) -> str:
        return f"https://s3.eu-central-1.amazonaws.com/test-bucket/{s3_key}?filename={filename}"


@pytest.fixture
def client_and_storage() -> tuple[TestClient, FakeStorage]:
    app = create_app()
    fake_storage = FakeStorage()
    fake_user = UserProfile(user_id="user-123", name="Ada Lovelace", email="ada@example.edu")

    app.dependency_overrides[get_aws_storage] = lambda: fake_storage
    app.dependency_overrides[get_current_user] = lambda: fake_user

    return TestClient(app), fake_storage


def test_health_endpoint(client_and_storage: tuple[TestClient, FakeStorage]) -> None:
    client, _ = client_and_storage
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["compute_cloud"] == "azure"
    assert body["storage_cloud"] == "aws"


def test_me_endpoint(client_and_storage: tuple[TestClient, FakeStorage]) -> None:
    client, _ = client_and_storage
    res = client.get("/api/me")
    assert res.status_code == 200
    assert res.json() == {
        "user_id": "user-123",
        "name": "Ada Lovelace",
        "email": "ada@example.edu",
    }


def test_notes_crud_lifecycle(client_and_storage: tuple[TestClient, FakeStorage]) -> None:
    client, fake_storage = client_and_storage

    # 1. Create upload URL
    create_res = client.post(
        "/api/notes/upload-url",
        json={
            "filename": "week04-cloud.pdf",
            "title": "Week 4: Multi-Cloud",
            "course": "CSE-442",
            "file_size_bytes": 102400,
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    note_id = created["note"]["note_id"]
    assert created["note"]["status"] == "processing"
    assert created["note"]["s3_key"] == f"notes/user-123/{note_id}.pdf"
    assert "signature=put" in created["upload_url"]

    # 2. List notes
    list_res = client.get("/api/notes")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1
    assert list_res.json()[0]["note_id"] == note_id

    # 3. Update note
    patch_res = client.patch(
        f"/api/notes/{note_id}",
        json={"title": "Week 4: Multi-Cloud Revised", "course": "CSE-442"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["title"] == "Week 4: Multi-Cloud Revised"

    # 4. Download URL
    dl_res = client.get(f"/api/notes/{note_id}/download-url")
    assert dl_res.status_code == 200
    assert "week04-cloud.pdf" in dl_res.json()["download_url"]

    # 5. Delete note
    del_res = client.delete(f"/api/notes/{note_id}")
    assert del_res.status_code == 204
    assert fake_storage.deleted_keys == [f"notes/user-123/{note_id}.pdf"]
    assert client.get("/api/notes").json() == []


def test_rejects_non_pdf_upload(client_and_storage: tuple[TestClient, FakeStorage]) -> None:
    client, _ = client_and_storage
    res = client.post(
        "/api/notes/upload-url",
        json={"filename": "slides.pptx", "course": "CSE-101", "file_size_bytes": 5000},
    )
    assert res.status_code == 422


def test_rejects_oversized_pdf(client_and_storage: tuple[TestClient, FakeStorage]) -> None:
    client, _ = client_and_storage
    res = client.post(
        "/api/notes/upload-url",
        json={
            "filename": "huge.pdf",
            "course": "CSE-101",
            "file_size_bytes": 50 * 1024 * 1024,
        },
    )
    assert res.status_code == 413


def test_entra_jwt_verification_valid_and_invalid() -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    tenant_id = "11111111-2222-3333-4444-555555555555"
    client_id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    settings = Settings(
        auth_mode="entra",
        entra_tenant_id="common",
        entra_client_id=client_id,
    )

    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "aud": f"api://{client_id}",
            "iss": f"https://login.microsoftonline.com/{tenant_id}/v2.0",
            "tid": tenant_id,
            "oid": "oid-user-999",
            "sub": "sub-user-999",
            "name": "Muhammed Can",
            "preferred_username": "can@example.edu",
            "exp": now + timedelta(minutes=15),
            "iat": now,
        },
        private_key,
        algorithm="RS256",
    )

    fake_signing_key = MagicMock()
    fake_signing_key.key = public_key
    fake_jwks = MagicMock()
    fake_jwks.get_signing_key_from_jwt.return_value = fake_signing_key

    with patch("app.auth._get_jwks_client", return_value=fake_jwks):
        user = verify_entra_token(token, settings)
        assert user.user_id == "oid-user-999"
        assert user.name == "Muhammed Can"
        assert user.email == "can@example.edu"

    # Expired token must be rejected
    expired_token = jwt.encode(
        {
            "aud": f"api://{client_id}",
            "iss": f"https://login.microsoftonline.com/{tenant_id}/v2.0",
            "tid": tenant_id,
            "oid": "oid-user-999",
            "sub": "sub-user-999",
            "exp": now - timedelta(minutes=5),
        },
        private_key,
        algorithm="RS256",
    )
    with patch("app.auth._get_jwks_client", return_value=fake_jwks):
        with pytest.raises(Exception) as exc_info:
            verify_entra_token(expired_token, settings)
        assert getattr(exc_info.value, "status_code", None) == 401
