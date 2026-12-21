from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class TokenPayload(BaseModel):
    """Validated JWT claims payload."""

    sub: uuid.UUID
    workspace_id: uuid.UUID | None = None
    exp: int
    iat: int


class AuthContext(BaseModel):
    """Authenticated user and active workspace RBAC context."""

    user_id: uuid.UUID
    email: str
    full_name: str
    is_superuser: bool
    workspace_id: uuid.UUID | None = None
    role_name: str | None = None
    permissions: list[str] = Field(default_factory=list)


class WorkspaceMemberSummary(BaseModel):
    """Serialized workspace member record."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    status: str


class IdentityMeResponse(BaseModel):
    """Response payload for GET /api/v1/identity/me."""

    user_id: uuid.UUID
    email: str
    full_name: str
    is_superuser: bool
    workspace_id: uuid.UUID | None = None
    role: str | None = None
    permissions: list[str] = Field(default_factory=list)
