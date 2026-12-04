import logging
import re
from functools import lru_cache
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.config import Settings, get_settings
from app.models import UserProfile

logger = logging.getLogger(__name__)
bearer_scheme = HTTPBearer(auto_error=False)

TENANT_ID_PATTERN = re.compile(r"^[0-9a-fA-F-]{36}$")


@lru_cache(maxsize=4)
def _get_jwks_client(tenant_id: str) -> PyJWKClient:
    jwks_url = f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys"
    return PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)


def _validate_issuer(claims: dict[str, Any], configured_tenant: str) -> None:
    issuer = str(claims.get("iss") or "")
    token_tid = str(claims.get("tid") or "")

    if configured_tenant in {"common", "organizations", "consumers"}:
        if not token_tid or not TENANT_ID_PATTERN.match(token_tid):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token is missing a valid tenant identifier (tid).",
            )
        expected_v2 = f"https://login.microsoftonline.com/{token_tid}/v2.0"
        expected_v1 = f"https://sts.windows.net/{token_tid}/"
        if issuer not in {expected_v2, expected_v1}:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token issuer does not match token tenant.",
            )
    else:
        expected_v2 = f"https://login.microsoftonline.com/{configured_tenant}/v2.0"
        expected_v1 = f"https://sts.windows.net/{configured_tenant}/"
        if issuer not in {expected_v2, expected_v1}:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token issuer is not allowed for this tenant.",
            )


def verify_entra_token(token: str, settings: Settings) -> UserProfile:
    if not settings.entra_client_id:
        logger.error("ENTRA_CLIENT_ID is not configured while AUTH_MODE=entra")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication is not configured on the server.",
        )

    try:
        jwks_client = _get_jwks_client(settings.entra_tenant_id)
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        allowed_audiences = [
            settings.entra_client_id,
            f"api://{settings.entra_client_id}",
        ]
        claims: dict[str, Any] = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=allowed_audiences,
            options={"require": ["exp", "iss", "sub"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired. Please sign in again.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        logger.warning("JWT validation failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc
    except Exception as exc:
        logger.exception("Failed to fetch Entra ID signing keys or validate token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not verify authentication token.",
        ) from exc

    _validate_issuer(claims, settings.entra_tenant_id)

    user_id = str(claims.get("oid") or claims.get("sub") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token is missing user identifier.",
        )

    email = str(
        claims.get("preferred_username")
        or claims.get("upn")
        or claims.get("email")
        or ""
    ).strip()
    name = str(claims.get("name") or email or "Microsoft User").strip()

    return UserProfile(user_id=user_id, name=name, email=email)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> UserProfile:
    if settings.auth_mode == "dev":
        return UserProfile(
            user_id="dev-user-001",
            name="Local Dev User",
            email="dev@notarsiv.local",
        )

    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer authorization token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return verify_entra_token(credentials.credentials, settings)
