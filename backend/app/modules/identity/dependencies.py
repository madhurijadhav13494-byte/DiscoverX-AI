from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError, AuthorizationError, BadRequestError
from app.db.session import get_db
from app.modules.identity.models import Role, User, UserSession, Workspace, WorkspaceMember
from app.modules.identity.schemas import AuthContext
from app.modules.identity.security import decode_access_token
from app.modules.identity.subscriptions import (
    is_feature_entitled,
    resolve_subscription_entitlements,
)
from app.modules.identity.tenant import WORKSPACE_ID_HEADER, get_current_workspace_id

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    """Authenticate the caller via Bearer JWT and return the active User."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Missing Bearer authentication token")

    payload = decode_access_token(credentials.credentials, settings=settings)
    user = db.scalar(
        select(User).where(
            User.id == payload.sub,
            User.deleted_at.is_(None),
        )
    )
    if user is None or not user.is_active:
        raise AuthenticationError("Authenticated user account is inactive or does not exist")

    if payload.sid is not None:
        session = db.scalar(
            select(UserSession).where(
                UserSession.id == payload.sid,
                UserSession.user_id == user.id,
            )
        )
        now = datetime.now(UTC)
        if session is None or session.revoked_at is not None:
            raise AuthenticationError("Session has been revoked or does not exist")
        expires_at = (
            session.expires_at.replace(tzinfo=UTC)
            if session.expires_at.tzinfo is None
            else session.expires_at
        )
        if expires_at <= now:
            raise AuthenticationError("Session has expired")

    request.state.user_id = user.id
    request.state.session_id = payload.sid
    request.state.token_workspace_id = payload.workspace_id
    return user


def _resolve_target_workspace_id(request: Request) -> uuid.UUID:
    path_workspace_id = request.path_params.get("workspace_id")
    if path_workspace_id is not None:
        try:
            return uuid.UUID(str(path_workspace_id))
        except ValueError as exc:
            raise BadRequestError("Invalid workspace_id path parameter") from exc

    header_workspace_id = (request.headers.get(WORKSPACE_ID_HEADER) or "").strip()
    if header_workspace_id:
        try:
            return uuid.UUID(header_workspace_id)
        except ValueError as exc:
            raise BadRequestError("Invalid X-Workspace-ID header") from exc

    state_ws = getattr(request.state, "workspace_id", None) or getattr(
        request.state, "token_workspace_id", None
    )
    if state_ws is not None:
        return state_ws

    ctx_ws = get_current_workspace_id()
    if ctx_ws is not None:
        return ctx_ws

    raise BadRequestError("Active workspace context is required")


def get_workspace_context(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthContext:
    """Resolve and verify workspace membership and RBAC permissions for the caller."""
    workspace_id = _resolve_target_workspace_id(request)

    workspace = db.scalar(
        select(Workspace).where(
            Workspace.id == workspace_id,
            Workspace.deleted_at.is_(None),
            Workspace.is_active.is_(True),
        )
    )
    if workspace is None:
        raise AuthorizationError("Workspace does not exist or is inactive")

    membership_row = db.execute(
        select(WorkspaceMember, Role)
        .join(Role, Role.id == WorkspaceMember.role_id)
        .where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
            WorkspaceMember.deleted_at.is_(None),
            WorkspaceMember.status == "active",
        )
    ).first()

    if membership_row is None:
        raise AuthorizationError("User is not an active member of this workspace")

    _membership, role = membership_row
    return AuthContext(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_superuser=user.is_superuser,
        workspace_id=workspace_id,
        role_name=role.name,
        permissions=list(role.permissions or []),
    )


def require_permissions(*required_permissions: str) -> Callable[..., AuthContext]:
    """Return a FastAPI dependency enforcing workspace-scoped RBAC permissions."""

    def _dependency(
        context: Annotated[AuthContext, Depends(get_workspace_context)],
    ) -> AuthContext:
        if "*" in context.permissions or context.role_name == "owner":
            return context
        missing = [perm for perm in required_permissions if perm not in context.permissions]
        if missing:
            raise AuthorizationError(
                "Insufficient workspace permissions",
                details={"missing_permissions": missing, "role": context.role_name},
            )
        return context

    return _dependency


def require_roles(*allowed_roles: str) -> Callable[..., AuthContext]:
    """Return a FastAPI dependency enforcing workspace-scoped RBAC role membership."""

    def _dependency(
        context: Annotated[AuthContext, Depends(get_workspace_context)],
    ) -> AuthContext:
        if context.role_name not in allowed_roles:
            raise AuthorizationError(
                "Insufficient workspace role",
                details={"allowed_roles": list(allowed_roles), "role": context.role_name},
            )
        return context

    return _dependency


def require_subscription_feature(feature_key: str) -> Callable[..., AuthContext]:
    """Return a FastAPI dependency enforcing workspace subscription feature entitlement."""

    def _dependency(
        context: Annotated[AuthContext, Depends(get_workspace_context)],
        db: Annotated[Session, Depends(get_db)],
    ) -> AuthContext:
        workspace = db.scalar(
            select(Workspace).where(
                Workspace.id == context.workspace_id,
                Workspace.deleted_at.is_(None),
                Workspace.is_active.is_(True),
            )
        )
        if workspace is None:
            raise AuthorizationError("Workspace does not exist or is inactive")

        entitlements = resolve_subscription_entitlements(
            workspace.subscription_plan,
            workspace.subscription_status,
        )
        if not is_feature_entitled(
            workspace.subscription_plan,
            workspace.subscription_status,
            feature_key,
        ):
            raise AuthorizationError(
                f"Workspace subscription ({entitlements.plan}/{entitlements.status}) "
                f"does not include feature '{feature_key}'",
                details={
                    "feature": feature_key,
                    "subscription_plan": entitlements.plan,
                    "subscription_status": entitlements.status,
                },
            )
        return context

    return _dependency
