from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, BadRequestError, NotFoundError
from app.db.session import get_db
from app.modules.identity.dependencies import require_permissions, require_roles
from app.modules.identity.models import Role, User, Workspace, WorkspaceMember
from app.modules.identity.schemas import (
    AuthContext,
    WorkspaceDeleteResponse,
    WorkspaceMemberRemoveResponse,
    WorkspaceMemberRoleUpdateRequest,
    WorkspaceMemberSummary,
    WorkspaceSummary,
    WorkspaceUpdateRequest,
)
from app.modules.identity.security import seed_default_roles
from app.modules.identity.service import build_workspace_summary, generate_workspace_slug

workspaces_router = APIRouter(prefix="/api/v1/identity/workspaces", tags=["workspaces"])


def _get_active_workspace_or_404(db: Session, workspace_id: uuid.UUID) -> Workspace:
    workspace = db.scalar(
        select(Workspace).where(
            Workspace.id == workspace_id,
            Workspace.deleted_at.is_(None),
            Workspace.is_active.is_(True),
        )
    )
    if workspace is None:
        raise NotFoundError("Workspace not found")
    return workspace


def _count_active_owners(db: Session, workspace_id: uuid.UUID, owner_role_id: uuid.UUID) -> int:
    owners = db.scalars(
        select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.role_id == owner_role_id,
            WorkspaceMember.deleted_at.is_(None),
            WorkspaceMember.status == "active",
        )
    ).all()
    return len(owners)


@workspaces_router.patch("/{workspace_id}", response_model=WorkspaceSummary)
def update_workspace(
    workspace_id: uuid.UUID,
    payload: WorkspaceUpdateRequest,
    context: Annotated[AuthContext, Depends(require_permissions("workspace:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceSummary:
    """Update workspace name and/or slug."""
    workspace = _get_active_workspace_or_404(db, context.workspace_id)
    if payload.name is not None:
        workspace.name = payload.name
    if payload.slug is not None:
        candidate_slug = generate_workspace_slug(db, workspace.name, payload.slug)
        if payload.slug.strip().lower() != workspace.slug:
            existing = db.scalar(
                select(Workspace.id).where(
                    Workspace.slug == payload.slug.strip().lower(),
                    Workspace.id != workspace.id,
                )
            )
            if existing is not None:
                raise AppError(
                    "Workspace slug is already in use",
                    code="WORKSPACE_SLUG_CONFLICT",
                    status_code=409,
                )
            workspace.slug = candidate_slug

    db.commit()
    db.refresh(workspace)
    return build_workspace_summary(workspace, context.role_name or "member")


@workspaces_router.delete("/{workspace_id}", response_model=WorkspaceDeleteResponse)
def delete_workspace(
    workspace_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_roles("owner"))],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceDeleteResponse:
    """Soft-delete a workspace and its active memberships (owner only)."""
    workspace = _get_active_workspace_or_404(db, context.workspace_id)
    now = datetime.now(UTC)
    workspace.deleted_at = now
    workspace.is_active = False

    memberships = db.scalars(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace.id,
            WorkspaceMember.deleted_at.is_(None),
        )
    ).all()
    for member in memberships:
        member.deleted_at = now
        member.status = "removed"

    db.commit()
    return WorkspaceDeleteResponse(deleted=True, workspace_id=workspace.id)


@workspaces_router.patch(
    "/{workspace_id}/members/{member_id}",
    response_model=WorkspaceMemberSummary,
)
def update_workspace_member_role(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: WorkspaceMemberRoleUpdateRequest,
    context: Annotated[AuthContext, Depends(require_permissions("members:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceMemberSummary:
    """Assign or update an active workspace member's role."""
    _get_active_workspace_or_404(db, context.workspace_id)
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.id == member_id,
            WorkspaceMember.workspace_id == context.workspace_id,
            WorkspaceMember.deleted_at.is_(None),
            WorkspaceMember.status == "active",
        )
    )
    if member is None:
        raise NotFoundError("Workspace member not found")

    roles = seed_default_roles(db)
    target_role = roles.get(payload.role)
    if target_role is None:
        raise BadRequestError(f"Unsupported role '{payload.role}'")

    owner_role = roles["owner"]
    if member.role_id == owner_role.id and target_role.id != owner_role.id:
        if _count_active_owners(db, context.workspace_id, owner_role.id) <= 1:
            raise BadRequestError("Cannot demote the last active owner of a workspace")

    member.role_id = target_role.id
    db.commit()
    db.refresh(member)

    user = db.scalar(select(User).where(User.id == member.user_id, User.deleted_at.is_(None)))
    if user is None:
        raise NotFoundError("User account not found")

    return WorkspaceMemberSummary(
        id=member.id,
        workspace_id=member.workspace_id,
        user_id=member.user_id,
        email=user.email,
        full_name=user.full_name,
        role=target_role.name,
        status=member.status,
    )


@workspaces_router.delete(
    "/{workspace_id}/members/{member_id}",
    response_model=WorkspaceMemberRemoveResponse,
)
def remove_workspace_member(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_permissions("members:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceMemberRemoveResponse:
    """Remove a member from the workspace (soft-delete)."""
    _get_active_workspace_or_404(db, context.workspace_id)
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.id == member_id,
            WorkspaceMember.workspace_id == context.workspace_id,
            WorkspaceMember.deleted_at.is_(None),
            WorkspaceMember.status == "active",
        )
    )
    if member is None:
        raise NotFoundError("Workspace member not found")

    owner_role = db.scalar(select(Role).where(Role.name == "owner"))
    if owner_role is not None and member.role_id == owner_role.id:
        if _count_active_owners(db, context.workspace_id, owner_role.id) <= 1:
            raise BadRequestError("Cannot remove the last active owner from a workspace")

    member.deleted_at = datetime.now(UTC)
    member.status = "removed"
    db.commit()
    return WorkspaceMemberRemoveResponse(
        removed=True,
        workspace_id=context.workspace_id,
        member_id=member.id,
        user_id=member.user_id,
    )
