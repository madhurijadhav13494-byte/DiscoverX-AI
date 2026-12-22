from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AuthorizationError
from app.modules.identity.models import (
    AuthToken,
    Role,
    User,
    UserSession,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
)
from app.modules.identity.schemas import (
    AccountDataExport,
    IdentityMeResponse,
    PreferencesUpdateRequest,
    ProfileUpdateRequest,
    UserPreferencesResponse,
    WorkspaceSummary,
)
from app.modules.identity.security import seed_default_roles
from app.modules.identity.subscriptions import resolve_subscription_entitlements

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC-aware (handles SQLite naive datetimes)."""
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def generate_workspace_slug(db: Session, name: str, requested_slug: str | None = None) -> str:
    """Generate a unique URL-safe workspace slug."""
    base = (requested_slug or name).strip().lower()
    cleaned = _SLUG_CLEAN_RE.sub("-", base).strip("-") or "workspace"
    candidate = cleaned[:100]
    existing = db.scalar(select(Workspace.id).where(Workspace.slug == candidate))
    if existing is None:
        return candidate
    suffix = secrets.token_hex(3)
    return f"{candidate[:90]}-{suffix}"


def create_workspace_with_owner(
    db: Session,
    *,
    owner: User,
    name: str,
    slug: str | None = None,
) -> Workspace:
    """Create a workspace, seed default RBAC roles, and add owner membership."""
    roles = seed_default_roles(db)
    ws_slug = generate_workspace_slug(db, name, slug)
    workspace: Workspace | None = None
    for attempt in range(5):
        candidate_slug = ws_slug if attempt == 0 else f"{ws_slug[:90]}-{secrets.token_hex(3)}"
        candidate = Workspace(name=name, slug=candidate_slug, owner_id=owner.id, is_active=True)
        try:
            with db.begin_nested():
                db.add(candidate)
                db.flush()
            workspace = candidate
            break
        except IntegrityError:
            if slug is not None or attempt == 4:
                raise
    assert workspace is not None

    membership = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=owner.id,
        role_id=roles["owner"].id,
        status="active",
    )
    db.add(membership)
    db.flush()
    return workspace


def build_workspace_summary(workspace: Workspace, role_name: str) -> WorkspaceSummary:
    """Serialize a Workspace with its caller role and resolved subscription entitlements."""
    entitlements = resolve_subscription_entitlements(
        workspace.subscription_plan,
        workspace.subscription_status,
    )
    return WorkspaceSummary(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        owner_id=workspace.owner_id,
        role=role_name,
        is_active=workspace.is_active,
        subscription_plan=entitlements.plan,
        subscription_status=entitlements.status,
        entitled_features=list(entitlements.features),
    )


def list_user_workspaces(db: Session, user_id: uuid.UUID) -> list[WorkspaceSummary]:
    """Return all active workspaces where the user has an active membership."""
    rows = db.execute(
        select(Workspace, Role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .join(Role, Role.id == WorkspaceMember.role_id)
        .where(
            WorkspaceMember.user_id == user_id,
            WorkspaceMember.deleted_at.is_(None),
            WorkspaceMember.status == "active",
            Workspace.deleted_at.is_(None),
            Workspace.is_active.is_(True),
        )
        .order_by(Workspace.created_at.asc())
    ).all()
    return [build_workspace_summary(ws, role.name) for ws, role in rows]


def build_identity_me_response(
    db: Session,
    user: User,
    *,
    workspace_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
) -> IdentityMeResponse:
    """Build the serialized IdentityMeResponse including active workspace RBAC and subscription."""
    role_name: str | None = None
    permissions: list[str] = []
    subscription_plan: str | None = None
    subscription_status: str | None = None
    entitled_features: list[str] = []

    if workspace_id is not None:
        row = db.execute(
            select(WorkspaceMember, Role, Workspace)
            .join(Role, Role.id == WorkspaceMember.role_id)
            .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user.id,
                WorkspaceMember.deleted_at.is_(None),
                WorkspaceMember.status == "active",
                Workspace.deleted_at.is_(None),
            )
        ).first()
        if row is not None:
            _member, role, workspace = row
            role_name = role.name
            permissions = list(role.permissions or [])
            entitlements = resolve_subscription_entitlements(
                workspace.subscription_plan,
                workspace.subscription_status,
            )
            subscription_plan = entitlements.plan
            subscription_status = entitlements.status
            entitled_features = list(entitlements.features)

    prefs: dict[str, Any] = dict(user.preferences) if isinstance(user.preferences, dict) else {}
    return IdentityMeResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_superuser=user.is_superuser,
        is_verified=user.is_verified,
        bio=user.bio or "",
        timezone=user.timezone or "UTC",
        preferences=prefs,
        session_id=session_id,
        workspace_id=workspace_id,
        role=role_name,
        permissions=permissions,
        subscription_plan=subscription_plan,
        subscription_status=subscription_status,
        entitled_features=entitled_features,
    )


def apply_profile_update(db: Session, user: User, payload: ProfileUpdateRequest) -> User:
    """Apply validated profile updates to the user record and commit."""
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.bio is not None:
        user.bio = payload.bio.strip()
    if payload.timezone is not None:
        user.timezone = payload.timezone

    db.commit()
    db.refresh(user)
    return user


def apply_preferences_update(db: Session, user: User, payload: PreferencesUpdateRequest) -> User:
    """Validate and persist user preferences updates and commit."""
    current_prefs = dict(user.preferences) if isinstance(user.preferences, dict) else {}
    if payload.theme is not None:
        current_prefs["theme"] = payload.theme
    if payload.email_notifications is not None:
        current_prefs["email_notifications"] = payload.email_notifications
    if payload.digest_frequency is not None:
        current_prefs["digest_frequency"] = payload.digest_frequency
    if payload.default_workspace_id is not None:
        membership = db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == payload.default_workspace_id,
                WorkspaceMember.user_id == user.id,
                WorkspaceMember.deleted_at.is_(None),
                WorkspaceMember.status == "active",
            )
        )
        if membership is None:
            raise AuthorizationError("Default workspace must be an active membership")
        current_prefs["default_workspace_id"] = str(payload.default_workspace_id)

    user.preferences = current_prefs
    db.commit()
    db.refresh(user)
    return user


def build_user_preferences_response(user: User) -> UserPreferencesResponse:
    """Serialize the user's preferences with defaults."""
    prefs: dict[str, Any] = dict(user.preferences) if isinstance(user.preferences, dict) else {}
    raw_ws = prefs.get("default_workspace_id")
    default_ws_id: uuid.UUID | None = None
    if raw_ws:
        try:
            default_ws_id = uuid.UUID(str(raw_ws))
        except ValueError:
            default_ws_id = None
    theme = prefs.get("theme")
    if theme not in ("light", "dark", "system"):
        theme = "system"
    digest = prefs.get("digest_frequency")
    if digest not in ("daily", "weekly", "never"):
        digest = "weekly"
    email_notifications = prefs.get("email_notifications")
    if not isinstance(email_notifications, bool):
        email_notifications = True

    return UserPreferencesResponse(
        theme=theme,
        email_notifications=email_notifications,
        digest_frequency=digest,
        default_workspace_id=default_ws_id,
        preferences=prefs,
    )


def build_account_data_export(db: Session, user: User) -> AccountDataExport:
    """Build a portable JSON export of the user's account, workspaces, sessions, and invitations."""
    now = datetime.now(UTC)
    workspaces = list_user_workspaces(db, user.id)
    sessions = db.scalars(
        select(UserSession)
        .where(UserSession.user_id == user.id)
        .order_by(UserSession.created_at.desc())
    ).all()
    invitations = db.scalars(
        select(WorkspaceInvitation)
        .where(
            WorkspaceInvitation.invited_by_user_id == user.id,
            WorkspaceInvitation.deleted_at.is_(None),
        )
        .order_by(WorkspaceInvitation.created_at.desc())
    ).all()

    return AccountDataExport(
        exported_at=now,
        user={
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "bio": user.bio or "",
            "timezone": user.timezone or "UTC",
            "preferences": dict(user.preferences) if isinstance(user.preferences, dict) else {},
            "is_verified": user.is_verified,
            "created_at": ensure_utc(user.created_at).isoformat(),
        },
        workspaces=[
            {
                "id": str(ws.id),
                "name": ws.name,
                "slug": ws.slug,
                "role": ws.role,
                "owned_by_user": ws.owner_id == user.id,
                "subscription_plan": ws.subscription_plan,
                "subscription_status": ws.subscription_status,
            }
            for ws in workspaces
        ],
        sessions=[
            {
                "id": str(sess.id),
                "user_agent": sess.user_agent,
                "ip_address": sess.ip_address,
                "created_at": ensure_utc(sess.created_at).isoformat(),
                "last_active_at": ensure_utc(sess.last_active_at).isoformat(),
                "revoked_at": ensure_utc(sess.revoked_at).isoformat() if sess.revoked_at else None,
            }
            for sess in sessions
        ],
        invitations_sent=[
            {
                "id": str(inv.id),
                "workspace_id": str(inv.workspace_id),
                "email": inv.email,
                "status": inv.status,
                "created_at": ensure_utc(inv.created_at).isoformat(),
            }
            for inv in invitations
        ],
    )


def delete_user_account_and_content(db: Session, user: User) -> tuple[int, int]:
    """Remove user-owned workspaces/content, revoke sessions/tokens, and scrub/soft-delete user."""
    now = datetime.now(UTC)

    owned_workspaces = db.scalars(
        select(Workspace).where(
            Workspace.owner_id == user.id,
            Workspace.deleted_at.is_(None),
        )
    ).all()
    for ws in owned_workspaces:
        ws.deleted_at = now
        ws.is_active = False
        ws_members = db.scalars(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.deleted_at.is_(None),
            )
        ).all()
        for member in ws_members:
            member.deleted_at = now
            member.status = "removed"
        ws_invites = db.scalars(
            select(WorkspaceInvitation).where(
                WorkspaceInvitation.workspace_id == ws.id,
                WorkspaceInvitation.deleted_at.is_(None),
            )
        ).all()
        for inv in ws_invites:
            inv.deleted_at = now
            if inv.status == "pending":
                inv.status = "revoked"

    other_memberships = db.scalars(
        select(WorkspaceMember).where(
            WorkspaceMember.user_id == user.id,
            WorkspaceMember.deleted_at.is_(None),
        )
    ).all()
    for membership in other_memberships:
        membership.deleted_at = now
        membership.status = "removed"

    sent_invites = db.scalars(
        select(WorkspaceInvitation).where(
            WorkspaceInvitation.invited_by_user_id == user.id,
            WorkspaceInvitation.deleted_at.is_(None),
        )
    ).all()
    for inv in sent_invites:
        inv.deleted_at = now
        if inv.status == "pending":
            inv.status = "revoked"

    active_sessions = db.scalars(
        select(UserSession).where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
    ).all()
    for sess in active_sessions:
        sess.revoked_at = now

    unused_tokens = db.scalars(
        select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.used_at.is_(None),
        )
    ).all()
    for tok in unused_tokens:
        tok.used_at = now

    user.deleted_at = now
    user.is_active = False
    user.is_verified = False
    user.full_name = "Deleted User"
    user.bio = ""
    user.preferences = {}
    user.hashed_password = None
    user.email = f"deleted-{user.id}@deleted.discoverx.ai"

    return len(owned_workspaces), len(active_sessions)
