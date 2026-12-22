from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from jwt import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError
from app.modules.identity.models import DEFAULT_ROLE_PERMISSIONS, Role
from app.modules.identity.schemas import TokenPayload


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        algorithm, salt, expected_hex = hashed_password.split("$", 2)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 120_000
    )
    return hmac.compare_digest(digest.hex(), expected_hex)


def create_access_token(
    subject: str | uuid.UUID,
    *,
    workspace_id: str | uuid.UUID | None = None,
    extra_claims: dict[str, Any] | None = None,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token for a user and optional workspace."""
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(minutes=cfg.jwt_access_token_expire_minutes))

    payload: dict[str, Any] = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if workspace_id is not None:
        payload["workspace_id"] = str(workspace_id)
    if extra_claims:
        payload.update(extra_claims)

    return jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)


def decode_access_token(token: str, settings: Settings | None = None) -> TokenPayload:
    """Decode and validate a JWT access token into a TokenPayload."""
    cfg = settings or get_settings()
    try:
        raw_payload = jwt.decode(
            token,
            cfg.jwt_secret_key,
            algorithms=[cfg.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
        return TokenPayload.model_validate(raw_payload)
    except (InvalidTokenError, ValueError) as exc:
        raise AuthenticationError("Invalid or expired authentication token") from exc


def generate_opaque_token() -> str:
    """Generate a cryptographically random URL-safe token."""
    return secrets.token_urlsafe(32)


def hash_opaque_token(token: str) -> str:
    """Return the SHA-256 hex digest of an opaque token for safe DB storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def seed_default_roles(db: Session) -> dict[str, Role]:
    """Ensure default system RBAC roles exist in the database."""
    existing = {
        role.name: role
        for role in db.scalars(
            select(Role).where(Role.name.in_(list(DEFAULT_ROLE_PERMISSIONS.keys())))
        ).all()
    }
    for role_name, permissions in DEFAULT_ROLE_PERMISSIONS.items():
        if role_name not in existing:
            role = Role(
                name=role_name,
                description=f"System {role_name} role",
                permissions=list(permissions),
                is_system=True,
            )
            try:
                with db.begin_nested():
                    db.add(role)
                    db.flush()
                existing[role_name] = role
            except IntegrityError:
                fetched = db.scalar(select(Role).where(Role.name == role_name))
                if fetched is None:
                    raise
                existing[role_name] = fetched
    return existing
