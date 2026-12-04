from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "notarsiv-api"
    environment: str = "production"

    # Authentication (Microsoft Entra ID)
    auth_mode: Literal["entra", "dev"] = "entra"
    entra_tenant_id: str = "common"
    entra_client_id: str = ""

    # AWS Cross-Cloud Storage & Database
    aws_region: str = "eu-central-1"
    s3_bucket_name: str = ""
    dynamodb_table_name: str = "notarsiv-notes"
    # Optional custom endpoints for local Docker/LocalStack development
    aws_endpoint_url: str | None = None
    aws_public_s3_endpoint_url: str | None = None

    # Upload & URL constraints
    max_file_size_bytes: int = 20 * 1024 * 1024  # 20 MB
    presign_expiry_seconds: int = 300

    # CORS (comma-separated origins)
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
