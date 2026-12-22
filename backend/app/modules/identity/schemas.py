from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_email_format(value: str) -> str:
    cleaned = value.strip().lower()
    if not _EMAIL_RE.match(cleaned) or len(cleaned) > 320:
        raise ValueError("Invalid email address format")
    return cleaned


class TokenPayload(BaseModel):
    """Validated JWT claims payload."""

    sub: uuid.UUID
    workspace_id: uuid.UUID | None = None
    sid: uuid.UUID | None = None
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
    is_verified: bool = False
    bio: str = ""
    timezone: str = "UTC"
    preferences: dict[str, Any] = Field(default_factory=dict)
    session_id: uuid.UUID | None = None
    workspace_id: uuid.UUID | None = None
    role: str | None = None
    permissions: list[str] = Field(default_factory=list)
    subscription_plan: str | None = None
    subscription_status: str | None = None
    entitled_features: list[str] = Field(default_factory=list)


class RegisterRequest(BaseModel):
    """Visitor registration request payload."""

    email: str
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=255)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _validate_email_format(value)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name must not be empty")
        return cleaned


class RegisterResponse(BaseModel):
    """Visitor registration response payload."""

    user_id: uuid.UUID
    email: str
    full_name: str
    is_verified: bool
    message: str
    verification_token: str | None = None


class VerifyEmailRequest(BaseModel):
    """Email verification confirmation request."""

    token: str = Field(min_length=8, max_length=256)


class VerifyEmailResponse(BaseModel):
    """Email verification confirmation response."""

    verified: bool
    user_id: uuid.UUID
    email: str
    default_workspace_id: uuid.UUID
    default_workspace_name: str


class LoginRequest(BaseModel):
    """User login request payload."""

    email: str
    password: str = Field(min_length=1, max_length=128)
    workspace_id: uuid.UUID | None = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _validate_email_format(value)


class WorkspaceSummary(BaseModel):
    """Serialized workspace record with caller role."""

    id: uuid.UUID
    name: str
    slug: str
    owner_id: uuid.UUID
    role: str
    is_active: bool
    subscription_plan: str = "free"
    subscription_status: str = "active"
    entitled_features: list[str] = Field(default_factory=list)


class LoginResponse(BaseModel):
    """User login response with JWT access token and workspace context."""

    access_token: str
    token_type: str = "bearer"
    session_id: uuid.UUID
    workspace_id: uuid.UUID | None = None
    user: IdentityMeResponse
    workspaces: list[WorkspaceSummary] = Field(default_factory=list)


class LogoutResponse(BaseModel):
    """Logout response payload."""

    logged_out: bool


class PasswordResetRequest(BaseModel):
    """Password reset request payload."""

    email: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _validate_email_format(value)


class PasswordResetRequestResponse(BaseModel):
    """Password reset request response payload."""

    message: str
    reset_token: str | None = None


class PasswordResetConfirmRequest(BaseModel):
    """Password reset confirmation payload."""

    token: str = Field(min_length=8, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class PasswordResetConfirmResponse(BaseModel):
    """Password reset confirmation response."""

    message: str


class ProfileUpdateRequest(BaseModel):
    """Profile update request validated at the API edge."""

    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    bio: str | None = Field(default=None, max_length=500)
    timezone: str | None = Field(default=None, min_length=2, max_length=64)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name must not be empty")
        return cleaned

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Timezone must not be empty")
        return cleaned


class PreferencesUpdateRequest(BaseModel):
    """User preferences update request validated at the API edge."""

    theme: Literal["light", "dark", "system"] | None = None
    email_notifications: bool | None = None
    digest_frequency: Literal["daily", "weekly", "never"] | None = None
    default_workspace_id: uuid.UUID | None = None


class UserPreferencesResponse(BaseModel):
    """Serialized user preferences payload."""

    theme: Literal["light", "dark", "system"] = "system"
    email_notifications: bool = True
    digest_frequency: Literal["daily", "weekly", "never"] = "weekly"
    default_workspace_id: uuid.UUID | None = None
    preferences: dict[str, Any] = Field(default_factory=dict)


class UserSessionSummary(BaseModel):
    """Serialized active user session."""

    id: uuid.UUID
    user_agent: str
    ip_address: str
    last_active_at: datetime
    expires_at: datetime
    created_at: datetime
    is_current: bool


class RevokeSessionResponse(BaseModel):
    """Response after revoking a session."""

    revoked: bool
    session_id: uuid.UUID


class WorkspaceCreateRequest(BaseModel):
    """Create workspace request payload."""

    name: str = Field(min_length=2, max_length=255)
    slug: str | None = Field(default=None, min_length=2, max_length=120)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Workspace name must be at least 2 characters")
        return cleaned


class WorkspaceUpdateRequest(BaseModel):
    """Update workspace details request payload."""

    name: str | None = Field(default=None, min_length=2, max_length=255)
    slug: str | None = Field(default=None, min_length=2, max_length=120)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Workspace name must be at least 2 characters")
        return cleaned


class WorkspaceDeleteResponse(BaseModel):
    """Response after soft-deleting a workspace."""

    deleted: bool
    workspace_id: uuid.UUID


class WorkspaceMemberRoleUpdateRequest(BaseModel):
    """Assign or update a workspace member's RBAC role."""

    role: Literal["owner", "member", "admin", "editor", "viewer"]


class WorkspaceMemberRemoveResponse(BaseModel):
    """Response after removing a member from a workspace."""

    removed: bool
    workspace_id: uuid.UUID
    member_id: uuid.UUID
    user_id: uuid.UUID


class WorkspaceInviteRequest(BaseModel):
    """Invite member to workspace request payload."""

    email: str
    role: Literal["owner", "member", "admin", "editor", "viewer"] = "member"

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _validate_email_format(value)


class WorkspaceInvitationSummary(BaseModel):
    """Serialized workspace invitation."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    email: str
    role: str
    status: str
    expires_at: datetime
    invitation_token: str | None = None


class AcceptInvitationRequest(BaseModel):
    """Accept workspace invitation request payload."""

    token: str = Field(min_length=8, max_length=256)


class WorkspaceSubscriptionResponse(BaseModel):
    """Workspace subscription state and resolved feature entitlements."""

    workspace_id: uuid.UUID
    plan: Literal["free", "pro", "enterprise"]
    status: Literal["active", "trialing", "past_due", "canceled"]
    max_members: int
    entitled_features: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class WorkspaceSubscriptionUpdateRequest(BaseModel):
    """Update workspace subscription plan or status."""

    plan: Literal["free", "pro", "enterprise"] | None = None
    status: Literal["active", "trialing", "past_due", "canceled"] | None = None


class FeatureAccessResponse(BaseModel):
    """Result of checking subscription-aware feature access for a workspace."""

    workspace_id: uuid.UUID
    feature: str
    allowed: bool
    plan: str
    status: str


class AccountDataExport(BaseModel):
    """Portable JSON export of a user's account, workspaces, sessions, and invitations."""

    exported_at: datetime
    user: dict[str, Any]
    workspaces: list[dict[str, Any]] = Field(default_factory=list)
    sessions: list[dict[str, Any]] = Field(default_factory=list)
    invitations_sent: list[dict[str, Any]] = Field(default_factory=list)


class AccountDeletionRequestResponse(BaseModel):
    """Response when requesting account deletion, including data export offer."""

    message: str
    export_url: str
    confirmation_token: str | None = None


class AccountDeletionConfirmRequest(BaseModel):
    """Confirmation payload to permanently delete the authenticated user's account."""

    confirmation_token: str = Field(min_length=8, max_length=256)
    confirmation_phrase: str = Field(min_length=1, max_length=32)

    @field_validator("confirmation_phrase")
    @classmethod
    def validate_phrase(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if cleaned != "DELETE":
            raise ValueError("Confirmation phrase must be 'DELETE'")
        return cleaned


class AccountDeletionConfirmResponse(BaseModel):
    """Response after confirming account deletion, offering the final data export."""

    deleted: bool
    user_id: uuid.UUID
    removed_workspaces_count: int
    revoked_sessions_count: int
    data_export: AccountDataExport
