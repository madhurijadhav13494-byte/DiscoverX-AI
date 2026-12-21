from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity.models import Role, User, Workspace, WorkspaceMember
from app.modules.identity.schemas import IdentityMeResponse, WorkspaceSummary
from app.modules.identity.security import seed_default_roles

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
    workspace = Workspace(name=name, slug=ws_slug, owner_id=owner.id, is_active=True)
    db.add(workspace)
    db.flush()

    membership = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=owner.id,
        role_id=roles["owner"].id,
        status="active",
    )
    db.add(membership)
    db.flush()
    return workspace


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
    return [
        WorkspaceSummary(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            owner_id=ws.owner_id,
            role=role.name,
            is_active=ws.is_active,
        )
        for ws, role in rows
    ]


def build_identity_me_response(
    db: Session,
    user: User,
    *,
    workspace_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
) -> IdentityMeResponse:
    """Build the serialized IdentityMeResponse including active workspace RBAC info."""
    role_name: str | None = None
    permissions: list[str] = []

    if workspace_id is not None:
        row = db.execute(
            select(WorkspaceMember, Role)
            .join(Role, Role.id == WorkspaceMember.role_id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user.id,
                WorkspaceMember.deleted_at.is_(None),
                WorkspaceMember.status == "active",
            )
        ).first()
        if row is not None:
            _member, role = row
            role_name = role.name
            permissions = list(role.permissions or [])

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
    )
