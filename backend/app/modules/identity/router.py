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
from app.modules.identity.dependencies import (
    get_current_user,
    require_permissions,
    require_roles,
)
from app.modules.identity.email import dispatch_transactional_email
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
    AcceptInvitationRequest,
    AccountDataExport,
    AccountDeletionConfirmRequest,
    AccountDeletionConfirmResponse,
    AccountDeletionRequestResponse,
    AuthContext,
    FeatureAccessResponse,
    IdentityMeResponse,
    PreferencesUpdateRequest,
    ProfileUpdateRequest,
    RevokeSessionResponse,
    UserSessionSummary,
    WorkspaceCreateRequest,
    WorkspaceInvitationSummary,
    WorkspaceInviteRequest,
    WorkspaceMemberSummary,
    WorkspaceSubscriptionResponse,
    WorkspaceSubscriptionUpdateRequest,
    WorkspaceSummary,
)
from app.modules.identity.security import (
    generate_opaque_token,
    hash_opaque_token,
    seed_default_roles,
)
from app.modules.identity.service import (
    build_account_data_export,
    build_identity_me_response,
    build_workspace_summary,
    create_workspace_with_owner,
    delete_user_account_and_content,
    ensure_utc,
    list_user_workspaces,
)
from app.modules.identity.subscriptions import (
    ACTIVE_SUBSCRIPTION_STATUSES,
    is_feature_entitled,
    resolve_subscription_entitlements,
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
    return build_workspace_summary(workspace, "owner")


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
    return build_workspace_summary(workspace, context.role_name or "member")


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
    workspace = db.scalar(
        select(Workspace).where(
            Workspace.id == context.workspace_id,
            Workspace.deleted_at.is_(None),
            Workspace.is_active.is_(True),
        )
    )
    if workspace is None:
        raise NotFoundError("Workspace not found")

    entitlements = resolve_subscription_entitlements(
        workspace.subscription_plan,
        workspace.subscription_status,
    )
    if entitlements.status not in ACTIVE_SUBSCRIPTION_STATUSES:
        raise AuthorizationError(
            "Active workspace subscription is required to invite members",
            details={
                "subscription_plan": entitlements.plan,
                "subscription_status": entitlements.status,
            },
        )
    active_member_count = len(
        db.scalars(
            select(WorkspaceMember.id).where(
                WorkspaceMember.workspace_id == context.workspace_id,
                WorkspaceMember.deleted_at.is_(None),
                WorkspaceMember.status == "active",
            )
        ).all()
    )
    if active_member_count >= entitlements.max_members:
        raise AuthorizationError(
            f"Workspace member limit ({entitlements.max_members}) reached "
            f"for plan '{entitlements.plan}'",
            details={
                "subscription_plan": entitlements.plan,
                "max_members": entitlements.max_members,
            },
        )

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

    return build_workspace_summary(workspace, role.name)


@router.get("/workspaces/{workspace_id}/subscription", response_model=WorkspaceSubscriptionResponse)
def get_workspace_subscription(
    workspace_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_permissions("workspace:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceSubscriptionResponse:
    """Return the workspace's subscription plan, status, and entitled features."""
    workspace = db.scalar(
        select(Workspace).where(
            Workspace.id == context.workspace_id,
            Workspace.deleted_at.is_(None),
            Workspace.is_active.is_(True),
        )
    )
    if workspace is None:
        raise NotFoundError("Workspace not found")
    entitlements = resolve_subscription_entitlements(
        workspace.subscription_plan,
        workspace.subscription_status,
    )
    return WorkspaceSubscriptionResponse(
        workspace_id=workspace.id,
        plan=entitlements.plan,  # type: ignore[arg-type]
        status=entitlements.status,  # type: ignore[arg-type]
        max_members=entitlements.max_members,
        entitled_features=list(entitlements.features),
        updated_at=(
            ensure_utc(workspace.subscription_updated_at)
            if workspace.subscription_updated_at
            else None
        ),
    )


@router.patch(
    "/workspaces/{workspace_id}/subscription",
    response_model=WorkspaceSubscriptionResponse,
)
def update_workspace_subscription(
    workspace_id: uuid.UUID,
    payload: WorkspaceSubscriptionUpdateRequest,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceSubscriptionResponse:
    """Update the workspace's subscription plan or status (owner/admin only)."""
    workspace = db.scalar(
        select(Workspace).where(
            Workspace.id == context.workspace_id,
            Workspace.deleted_at.is_(None),
            Workspace.is_active.is_(True),
        )
    )
    if workspace is None:
        raise NotFoundError("Workspace not found")

    if payload.plan is not None:
        workspace.subscription_plan = payload.plan
    if payload.status is not None:
        workspace.subscription_status = payload.status
    workspace.subscription_updated_at = datetime.now(UTC)

    db.commit()
    db.refresh(workspace)

    entitlements = resolve_subscription_entitlements(
        workspace.subscription_plan,
        workspace.subscription_status,
    )
    return WorkspaceSubscriptionResponse(
        workspace_id=workspace.id,
        plan=entitlements.plan,  # type: ignore[arg-type]
        status=entitlements.status,  # type: ignore[arg-type]
        max_members=entitlements.max_members,
        entitled_features=list(entitlements.features),
        updated_at=(
            ensure_utc(workspace.subscription_updated_at)
            if workspace.subscription_updated_at
            else None
        ),
    )


@router.get(
    "/workspaces/{workspace_id}/features/{feature_key}",
    response_model=FeatureAccessResponse,
)
def check_workspace_feature_access(
    workspace_id: uuid.UUID,
    feature_key: str,
    context: Annotated[AuthContext, Depends(require_permissions("workspace:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> FeatureAccessResponse:
    """Verify whether the workspace's subscription grants access to a specific feature."""
    workspace = db.scalar(
        select(Workspace).where(
            Workspace.id == context.workspace_id,
            Workspace.deleted_at.is_(None),
            Workspace.is_active.is_(True),
        )
    )
    if workspace is None:
        raise NotFoundError("Workspace not found")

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
            f"Feature '{feature_key}' requires an active subscription plan that includes it",
            details={
                "feature": feature_key,
                "plan": entitlements.plan,
                "status": entitlements.status,
            },
        )

    return FeatureAccessResponse(
        workspace_id=workspace.id,
        feature=feature_key,
        allowed=True,
        plan=entitlements.plan,
        status=entitlements.status,
    )


@router.get("/me/export", response_model=AccountDataExport)
def export_account_data(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountDataExport:
    """Export the authenticated user's account, workspaces, sessions, and invitations."""
    return build_account_data_export(db, user)


@router.post("/me/delete-request", response_model=AccountDeletionRequestResponse)
def request_account_deletion(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AccountDeletionRequestResponse:
    """Issue a single-use account deletion confirmation token and offer data export."""
    raw_token = generate_opaque_token()
    auth_token = AuthToken(
        user_id=user.id,
        token_type="account_deletion",
        token_hash=hash_opaque_token(raw_token),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    db.add(auth_token)
    db.commit()

    dispatch_transactional_email(
        to_email=user.email,
        subject="Confirm your DiscoverX AI account deletion",
        template="account_deletion_confirmation",
        context={"user_id": str(user.id), "token": raw_token, "full_name": user.full_name},
        settings=settings,
    )

    return AccountDeletionRequestResponse(
        message="Account deletion requested. Download your data export before confirming.",
        export_url="/api/v1/identity/me/export",
        confirmation_token=raw_token if settings.environment != "production" else None,
    )


@router.post("/me/delete-confirm", response_model=AccountDeletionConfirmResponse)
def confirm_account_deletion(
    payload: AccountDeletionConfirmRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountDeletionConfirmResponse:
    """Confirm account deletion, remove account/content, revoke sessions, and return data export."""
    token_hash = hash_opaque_token(payload.confirmation_token)
    auth_token = db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == token_hash,
            AuthToken.user_id == user.id,
            AuthToken.token_type == "account_deletion",
        )
    )
    now = datetime.now(UTC)
    if (
        auth_token is None
        or auth_token.used_at is not None
        or ensure_utc(auth_token.expires_at) <= now
    ):
        raise BadRequestError("Account deletion confirmation token is invalid or expired")

    export_snapshot = build_account_data_export(db, user)
    auth_token.used_at = now
    removed_workspaces_count, revoked_sessions_count = delete_user_account_and_content(db, user)
    db.commit()

    return AccountDeletionConfirmResponse(
        deleted=True,
        user_id=user.id,
        removed_workspaces_count=removed_workspaces_count,
        revoked_sessions_count=revoked_sessions_count,
        data_export=export_snapshot,
    )
