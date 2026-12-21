from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthorizationError, BadRequestError, NotFoundError
from app.db.session import get_db
from app.modules.identity.dependencies import get_current_user, require_permissions
from app.modules.identity.email import dispatch_transactional_email
from app.modules.identity.models import (
    Role,
    User,
    UserSession,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
)
from app.modules.identity.schemas import (
    AcceptInvitationRequest,
    AuthContext,
    IdentityMeResponse,
    PreferencesUpdateRequest,
    ProfileUpdateRequest,
    RevokeSessionResponse,
    UserSessionSummary,
    WorkspaceCreateRequest,
    WorkspaceInvitationSummary,
    WorkspaceInviteRequest,
    WorkspaceMemberSummary,
    WorkspaceSummary,
)
from app.modules.identity.security import (
    generate_opaque_token,
    hash_opaque_token,
    seed_default_roles,
)
from app.modules.identity.service import (
    build_identity_me_response,
    create_workspace_with_owner,
    ensure_utc,
    list_user_workspaces,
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
    session_id = getattr(request.state, "session_id", None)
    return build_identity_me_response(
        db,
        user,
        workspace_id=workspace_id,
        session_id=session_id,
    )


@router.patch("/me/profile", response_model=IdentityMeResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IdentityMeResponse:
    """Update the authenticated user's profile fields."""
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.bio is not None:
        user.bio = payload.bio.strip()
    if payload.timezone is not None:
        user.timezone = payload.timezone

    db.commit()
    db.refresh(user)

    workspace_id = getattr(request.state, "workspace_id", None) or getattr(
        request.state, "token_workspace_id", None
    )
    session_id = getattr(request.state, "session_id", None)
    return build_identity_me_response(
        db,
        user,
        workspace_id=workspace_id,
        session_id=session_id,
    )


@router.patch("/me/preferences", response_model=IdentityMeResponse)
def update_preferences(
    payload: PreferencesUpdateRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IdentityMeResponse:
    """Update and persist validated user preferences."""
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

    workspace_id = getattr(request.state, "workspace_id", None) or getattr(
        request.state, "token_workspace_id", None
    )
    session_id = getattr(request.state, "session_id", None)
    return build_identity_me_response(
        db,
        user,
        workspace_id=workspace_id,
        session_id=session_id,
    )


@router.get("/sessions", response_model=list[UserSessionSummary])
def list_sessions(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[UserSessionSummary]:
    """List active, non-revoked authentication sessions for the current user."""
    now = datetime.now(UTC)
    current_session_id = getattr(request.state, "session_id", None)
    sessions = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
        .order_by(UserSession.created_at.desc())
    ).all()

    results: list[UserSessionSummary] = []
    for sess in sessions:
        if ensure_utc(sess.expires_at) <= now:
            continue
        results.append(
            UserSessionSummary(
                id=sess.id,
                user_agent=sess.user_agent,
                ip_address=sess.ip_address,
                last_active_at=ensure_utc(sess.last_active_at),
                expires_at=ensure_utc(sess.expires_at),
                created_at=ensure_utc(sess.created_at),
                is_current=(current_session_id is not None and sess.id == current_session_id),
            )
        )
    return results


@router.delete("/sessions/{session_id}", response_model=RevokeSessionResponse)
def revoke_session(
    session_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RevokeSessionResponse:
    """Revoke a specific active session owned by the current user."""
    session = db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user.id,
        )
    )
    if session is None:
        raise NotFoundError("Session not found")

    if session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        db.commit()

    return RevokeSessionResponse(revoked=True, session_id=session.id)


@router.get("/workspaces", response_model=list[WorkspaceSummary])
def list_workspaces(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[WorkspaceSummary]:
    """List all active workspaces the authenticated user belongs to."""
    return list_user_workspaces(db, user.id)


@router.post(
    "/workspaces",
    response_model=WorkspaceSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_workspace(
    payload: WorkspaceCreateRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceSummary:
    """Create a new workspace owned by the authenticated user."""
    workspace = create_workspace_with_owner(
        db,
        owner=user,
        name=payload.name,
        slug=payload.slug,
    )
    db.commit()
    db.refresh(workspace)
    return WorkspaceSummary(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        owner_id=workspace.owner_id,
        role="owner",
        is_active=workspace.is_active,
    )


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceSummary)
def get_workspace(
    workspace_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_permissions("workspace:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceSummary:
    """Return workspace details if the caller is an active member."""
    workspace = db.scalar(
        select(Workspace).where(
            Workspace.id == context.workspace_id,
            Workspace.deleted_at.is_(None),
            Workspace.is_active.is_(True),
        )
    )
    if workspace is None:
        raise NotFoundError("Workspace not found")
    return WorkspaceSummary(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        owner_id=workspace.owner_id,
        role=context.role_name or "member",
        is_active=workspace.is_active,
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


@router.get(
    "/workspaces/{workspace_id}/invitations",
    response_model=list[WorkspaceInvitationSummary],
)
def list_workspace_invitations(
    workspace_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_permissions("members:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[WorkspaceInvitationSummary]:
    """List invitations scoped to the active workspace."""
    stmt = scope_query_to_workspace(
        select(WorkspaceInvitation),
        WorkspaceInvitation,
        context.workspace_id,
    ).order_by(WorkspaceInvitation.created_at.desc())
    invitations = db.scalars(stmt).all()

    results: list[WorkspaceInvitationSummary] = []
    for inv in invitations:
        role = db.scalar(select(Role).where(Role.id == inv.role_id))
        results.append(
            WorkspaceInvitationSummary(
                id=inv.id,
                workspace_id=inv.workspace_id,
                email=inv.email,
                role=role.name if role else "member",
                status=inv.status,
                expires_at=ensure_utc(inv.expires_at),
            )
        )
    return results


@router.post(
    "/workspaces/{workspace_id}/invitations",
    response_model=WorkspaceInvitationSummary,
    status_code=status.HTTP_201_CREATED,
)
def invite_workspace_member(
    workspace_id: uuid.UUID,
    payload: WorkspaceInviteRequest,
    context: Annotated[AuthContext, Depends(require_permissions("members:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> WorkspaceInvitationSummary:
    """Invite a user by email to join the workspace with an assigned role."""
    roles = seed_default_roles(db)
    target_role = roles.get(payload.role)
    if target_role is None:
        raise BadRequestError(f"Unsupported role '{payload.role}'")

    raw_token = generate_opaque_token()
    invitation = WorkspaceInvitation(
        workspace_id=context.workspace_id,
        email=payload.email,
        role_id=target_role.id,
        invited_by_user_id=context.user_id,
        token_hash=hash_opaque_token(raw_token),
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)

    dispatch_transactional_email(
        to_email=payload.email,
        subject="You have been invited to a DiscoverX AI workspace",
        template="workspace_invitation",
        context={
            "workspace_id": str(context.workspace_id),
            "role": target_role.name,
            "token": raw_token,
        },
        settings=settings,
    )

    return WorkspaceInvitationSummary(
        id=invitation.id,
        workspace_id=invitation.workspace_id,
        email=invitation.email,
        role=target_role.name,
        status=invitation.status,
        expires_at=ensure_utc(invitation.expires_at),
        invitation_token=raw_token if settings.environment != "production" else None,
    )


@router.post("/invitations/accept", response_model=WorkspaceSummary)
def accept_workspace_invitation(
    payload: AcceptInvitationRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceSummary:
    """Accept a workspace invitation token and add/activate workspace membership."""
    token_hash = hash_opaque_token(payload.token)
    invitation = db.scalar(
        select(WorkspaceInvitation).where(
            WorkspaceInvitation.token_hash == token_hash,
            WorkspaceInvitation.deleted_at.is_(None),
        )
    )
    now = datetime.now(UTC)
    if (
        invitation is None
        or invitation.status != "pending"
        or ensure_utc(invitation.expires_at) <= now
    ):
        raise BadRequestError("Invitation token is invalid or expired")

    if invitation.email.lower() != user.email.lower():
        raise AuthorizationError("Invitation was issued for a different email address")

    workspace = db.scalar(
        select(Workspace).where(
            Workspace.id == invitation.workspace_id,
            Workspace.deleted_at.is_(None),
            Workspace.is_active.is_(True),
        )
    )
    if workspace is None:
        raise NotFoundError("Invited workspace no longer exists")

    role = db.scalar(select(Role).where(Role.id == invitation.role_id))
    if role is None:
        raise NotFoundError("Assigned role not found")

    existing_member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace.id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if existing_member is None:
        db.add(
            WorkspaceMember(
                workspace_id=workspace.id,
                user_id=user.id,
                role_id=role.id,
                status="active",
            )
        )
    else:
        existing_member.role_id = role.id
        existing_member.status = "active"
        existing_member.deleted_at = None

    invitation.status = "accepted"
    invitation.accepted_at = now
    db.commit()

    return WorkspaceSummary(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        owner_id=workspace.owner_id,
        role=role.name,
        is_active=workspace.is_active,
    )
