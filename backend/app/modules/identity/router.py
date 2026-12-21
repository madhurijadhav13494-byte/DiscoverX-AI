from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.identity.dependencies import get_current_user, require_permissions
from app.modules.identity.models import Role, User, WorkspaceMember
from app.modules.identity.schemas import (
    AuthContext,
    IdentityMeResponse,
    WorkspaceMemberSummary,
)
from app.modules.identity.tenant import scope_query_to_workspace

router = APIRouter(prefix="/api/v1/identity", tags=["identity"])


@router.get("/me", response_model=IdentityMeResponse)
def read_identity_me(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IdentityMeResponse:
    """Return the authenticated user's profile and active workspace role if scoped."""
    workspace_id = getattr(request.state, "workspace_id", None) or getattr(
        request.state, "token_workspace_id", None
    )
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

    return IdentityMeResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_superuser=user.is_superuser,
        workspace_id=workspace_id,
        role=role_name,
        permissions=permissions,
    )


@router.get("/workspaces/{workspace_id}/members", response_model=list[WorkspaceMemberSummary])
def list_workspace_members(
    workspace_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_permissions("members:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[WorkspaceMemberSummary]:
    """List active members of the specified workspace with strict tenant isolation."""
    base_stmt = select(WorkspaceMember)
    scoped_stmt = scope_query_to_workspace(base_stmt, WorkspaceMember, context.workspace_id)
    members = db.scalars(scoped_stmt).all()

    results: list[WorkspaceMemberSummary] = []
    for member in members:
        user = db.scalar(select(User).where(User.id == member.user_id, User.deleted_at.is_(None)))
        role = db.scalar(select(Role).where(Role.id == member.role_id))
        if user is None or role is None:
            continue
        results.append(
            WorkspaceMemberSummary(
                id=member.id,
                workspace_id=member.workspace_id,
                user_id=member.user_id,
                email=user.email,
                full_name=user.full_name,
                role=role.name,
                status=member.status,
            )
        )
    return results
