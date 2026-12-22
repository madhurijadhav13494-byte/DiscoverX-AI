from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import (
    AppError,
    AuthenticationError,
    AuthorizationError,
    BadRequestError,
    NotFoundError,
)
from app.db.session import get_db
from app.modules.identity.dependencies import get_current_user
from app.modules.identity.email import dispatch_transactional_email
from app.modules.identity.models import AuthToken, User, UserSession
from app.modules.identity.schemas import (
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    PasswordResetConfirmRequest,
    PasswordResetConfirmResponse,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    RegisterRequest,
    RegisterResponse,
    VerifyEmailRequest,
    VerifyEmailResponse,
)
from app.modules.identity.security import (
    create_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    verify_password,
)
from app.modules.identity.service import (
    build_identity_me_response,
    create_workspace_with_owner,
    ensure_utc,
    list_user_workspaces,
)

auth_router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@auth_router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RegisterResponse:
    """Register a new unverified user account and dispatch a verification email."""
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise AppError(
            "An account with this email already exists",
            code="EMAIL_ALREADY_REGISTERED",
            status_code=status.HTTP_409_CONFLICT,
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    db.flush()

    raw_token = generate_opaque_token()
    auth_token = AuthToken(
        user_id=user.id,
        token_type="email_verification",
        token_hash=hash_opaque_token(raw_token),
        expires_at=datetime.now(UTC) + timedelta(hours=24),
    )
    db.add(auth_token)
    db.commit()
    db.refresh(user)

    dispatch_transactional_email(
        to_email=user.email,
        subject="Verify your DiscoverX AI email address",
        template="email_verification",
        context={"user_id": str(user.id), "token": raw_token, "full_name": user.full_name},
        settings=settings,
    )

    return RegisterResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_verified=user.is_verified,
        message="Account created. Please check your email to verify your address.",
        verification_token=raw_token if settings.environment != "production" else None,
    )


@auth_router.post("/verify-email", response_model=VerifyEmailResponse)
def verify_email(
    payload: VerifyEmailRequest,
    db: Annotated[Session, Depends(get_db)],
) -> VerifyEmailResponse:
    """Confirm email verification token, activate verification, and create default workspace."""
    token_hash = hash_opaque_token(payload.token)
    auth_token = db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == token_hash,
            AuthToken.token_type == "email_verification",
        )
    )
    now = datetime.now(UTC)
    if (
        auth_token is None
        or auth_token.used_at is not None
        or ensure_utc(auth_token.expires_at) <= now
    ):
        raise BadRequestError("Verification token is invalid or expired")

    user = db.scalar(select(User).where(User.id == auth_token.user_id, User.deleted_at.is_(None)))
    if user is None:
        raise NotFoundError("User account not found")

    user.is_verified = True
    user.verified_at = now
    auth_token.used_at = now

    existing_workspaces = list_user_workspaces(db, user.id)
    if existing_workspaces:
        default_ws_id = existing_workspaces[0].id
        default_ws_name = existing_workspaces[0].name
    else:
        workspace_prefix = user.full_name or user.email.split("@")[0]
        workspace = create_workspace_with_owner(
            db,
            owner=user,
            name=f"{workspace_prefix}'s Workspace",
        )
        default_ws_id = workspace.id
        default_ws_name = workspace.name

    db.commit()

    from app.modules.notifications.service import emit_notification

    emit_notification(
        db,
        event_type="welcome",
        title="Welcome to DiscoverX AI",
        message=f"Your email is verified and '{default_ws_name}' is ready to use.",
        user_id=user.id,
        workspace_id=default_ws_id,
        action_url="/overview",
        metadata={"workspace_name": default_ws_name},
        commit=True,
    )

    return VerifyEmailResponse(
        verified=True,
        user_id=user.id,
        email=user.email,
        default_workspace_id=default_ws_id,
        default_workspace_name=default_ws_name,
    )


@auth_router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LoginResponse:
    """Authenticate with email/password, create a tracked session, and return a JWT."""
    user = db.scalar(select(User).where(User.email == payload.email, User.deleted_at.is_(None)))
    if (
        user is None
        or not user.is_active
        or not user.hashed_password
        or not verify_password(payload.password, user.hashed_password)
    ):
        raise AuthenticationError("Invalid email or password")

    if not user.is_verified:
        raise AuthorizationError(
            "Email address is not verified. Please verify your email before logging in."
        )

    workspaces = list_user_workspaces(db, user.id)
    active_workspace_id: uuid.UUID | None = None
    if payload.workspace_id is not None:
        if not any(ws.id == payload.workspace_id for ws in workspaces):
            raise AuthorizationError("User is not an active member of the requested workspace")
        active_workspace_id = payload.workspace_id
    elif workspaces:
        preferred_ws = (
            user.preferences.get("default_workspace_id")
            if isinstance(user.preferences, dict)
            else None
        )
        if preferred_ws and any(str(ws.id) == str(preferred_ws) for ws in workspaces):
            active_workspace_id = uuid.UUID(str(preferred_ws))
        else:
            active_workspace_id = workspaces[0].id

    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.jwt_access_token_expire_minutes)
    user_agent = (request.headers.get("User-Agent") or "unknown")[:255]
    client_ip = (request.client.host if request.client else "unknown")[:64]

    session = UserSession(
        user_id=user.id,
        user_agent=user_agent,
        ip_address=client_ip,
        last_active_at=now,
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    token = create_access_token(
        user.id,
        workspace_id=active_workspace_id,
        extra_claims={"sid": str(session.id)},
        settings=settings,
    )
    me = build_identity_me_response(
        db,
        user,
        workspace_id=active_workspace_id,
        session_id=session.id,
    )
    return LoginResponse(
        access_token=token,
        session_id=session.id,
        workspace_id=active_workspace_id,
        user=me,
        workspaces=workspaces,
    )


@auth_router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> LogoutResponse:
    """Revoke the caller's active authentication session."""
    session_id = getattr(request.state, "session_id", None)
    if session_id is not None:
        session = db.scalar(
            select(UserSession).where(
                UserSession.id == session_id,
                UserSession.user_id == user.id,
            )
        )
        if session is not None and session.revoked_at is None:
            session.revoked_at = datetime.now(UTC)
            db.commit()
    return LogoutResponse(logged_out=True)


@auth_router.post("/password-reset/request", response_model=PasswordResetRequestResponse)
def request_password_reset(
    payload: PasswordResetRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PasswordResetRequestResponse:
    """Generate a single-use password reset token and dispatch reset email."""
    user = db.scalar(
        select(User).where(
            User.email == payload.email,
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
    )
    raw_token: str | None = None
    if user is not None:
        raw_token = generate_opaque_token()
        auth_token = AuthToken(
            user_id=user.id,
            token_type="password_reset",
            token_hash=hash_opaque_token(raw_token),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        db.add(auth_token)
        db.commit()

        dispatch_transactional_email(
            to_email=user.email,
            subject="Reset your DiscoverX AI password",
            template="password_reset",
            context={"user_id": str(user.id), "token": raw_token},
            settings=settings,
        )

    return PasswordResetRequestResponse(
        message="If an account exists for that email, a password reset link has been sent.",
        reset_token=raw_token if settings.environment != "production" else None,
    )


@auth_router.post("/password-reset/confirm", response_model=PasswordResetConfirmResponse)
def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    db: Annotated[Session, Depends(get_db)],
) -> PasswordResetConfirmResponse:
    """Verify a password reset token, update the password, and revoke active sessions."""
    token_hash = hash_opaque_token(payload.token)
    auth_token = db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == token_hash,
            AuthToken.token_type == "password_reset",
        )
    )
    now = datetime.now(UTC)
    if (
        auth_token is None
        or auth_token.used_at is not None
        or ensure_utc(auth_token.expires_at) <= now
    ):
        raise BadRequestError("Password reset token is invalid or expired")

    user = db.scalar(select(User).where(User.id == auth_token.user_id, User.deleted_at.is_(None)))
    if user is None:
        raise NotFoundError("User account not found")

    user.hashed_password = hash_password(payload.new_password)
    auth_token.used_at = now

    active_sessions = db.scalars(
        select(UserSession).where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
    ).all()
    for sess in active_sessions:
        sess.revoked_at = now

    db.commit()
    return PasswordResetConfirmResponse(message="Password has been reset successfully.")
