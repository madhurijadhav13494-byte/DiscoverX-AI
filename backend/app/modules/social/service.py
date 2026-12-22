from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.session import get_session_factory
from app.modules.social.crypto import decrypt_token, encrypt_token
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.social.platform_adapters import (
    build_compatibility_report,
    execute_official_platform_publish,
    generate_platform_caption_and_hashtags,
    get_platform_spec,
    prepare_platform_thumbnail,
)
from app.modules.social.schemas import (
    PostApprovePublishRequest,
    PostRescheduleRequest,
    PostResponse,
    PostRetryRequest,
    PostScheduleRequest,
    SocialAccountConnectRequest,
    SocialAccountDisconnectResponse,
    SocialAccountResponse,
)
from app.modules.videos.models import VideoJob

logger = logging.getLogger(__name__)


def _to_account_response(account: SocialAccount) -> SocialAccountResponse:
    return SocialAccountResponse(
        id=account.id,
        workspace_id=account.workspace_id,
        platform=account.platform,  # type: ignore[arg-type]
        external_account_id=account.external_account_id,
        account_handle=account.account_handle,
        display_name=account.display_name,
        status=account.status,  # type: ignore[arg-type]
        granted_scopes=list(account.granted_scopes or []),
        official_api_name=account.official_api_name,
        supported_capabilities=list(account.supported_capabilities or []),
        has_access_token=bool(account.access_token_encrypted),
        has_refresh_token=bool(account.refresh_token_encrypted),
        token_expires_at=account.token_expires_at,
        last_refreshed_at=account.last_refreshed_at,
        disconnected_at=account.disconnected_at,
        created_at=account.created_at,
        updated_at=account.updated_at,
    )


def _to_post_response(post: SocialPost) -> PostResponse:
    account = post.social_account
    account_connected = account is not None and account.status == "connected"
    return PostResponse(
        id=post.id,
        workspace_id=post.workspace_id,
        video_job_id=post.video_job_id,
        social_account_id=post.social_account_id,
        account_handle=account.account_handle if account else None,
        account_display_name=account.display_name if account else None,
        platform=post.platform,  # type: ignore[arg-type]
        status=post.status,  # type: ignore[arg-type]
        approval_status=post.approval_status,  # type: ignore[arg-type]
        requires_approval=post.approval_status == "pending_approval",
        retry_available=post.status == "failed" and account_connected,
        scheduled_for=post.scheduled_for,
        approved_at=post.approved_at,
        published_at=post.published_at,
        prepared_caption=post.prepared_caption,
        prepared_hashtags=list(post.prepared_hashtags or []),
        prepared_thumbnail=dict(post.prepared_thumbnail or {}),
        compatibility_report=dict(post.compatibility_report or {}),
        capabilities_used=list(post.capabilities_used or []),
        attempt_count=post.attempt_count,
        last_attempt_at=post.last_attempt_at,
        platform_post_id=post.platform_post_id,
        platform_post_url=post.platform_post_url,
        platform_response=dict(post.platform_response or {}),
        error_message=post.error_message,
        created_at=post.created_at,
        updated_at=post.updated_at,
    )


def connect_social_account(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: SocialAccountConnectRequest,
    settings: Settings,
) -> SocialAccountResponse:
    """Connect or reconnect an OAuth social account with encrypted token storage."""
    spec = get_platform_spec(payload.platform)
    now = datetime.now(UTC)
    scopes = list(payload.scopes) if payload.scopes else list(spec.default_scopes)
    external_id = (
        payload.external_account_id.strip()
        if payload.external_account_id and payload.external_account_id.strip()
        else f"{payload.platform}:{payload.account_handle.strip().lower()}"
    )

    encrypted_access = encrypt_token(payload.access_token, settings)
    encrypted_refresh = (
        encrypt_token(payload.refresh_token, settings) if payload.refresh_token else None
    )
    expires_at = now + timedelta(seconds=payload.token_expires_in_seconds)

    existing = db.scalar(
        select(SocialAccount).where(
            SocialAccount.workspace_id == workspace_id,
            SocialAccount.platform == payload.platform,
            SocialAccount.external_account_id == external_id,
        )
    )
    if existing is not None:
        existing.connected_by_user_id = user_id
        existing.account_handle = payload.account_handle.strip()
        existing.display_name = payload.display_name.strip()
        existing.status = "connected"
        existing.granted_scopes = scopes
        existing.official_api_name = spec.official_api_name
        existing.supported_capabilities = list(spec.supported_capabilities)
        existing.access_token_encrypted = encrypted_access
        existing.refresh_token_encrypted = encrypted_refresh
        existing.token_expires_at = expires_at
        existing.last_refreshed_at = now
        existing.disconnected_at = None
        db.commit()
        db.refresh(existing)
        return _to_account_response(existing)

    account = SocialAccount(
        workspace_id=workspace_id,
        connected_by_user_id=user_id,
        platform=payload.platform,
        external_account_id=external_id,
        account_handle=payload.account_handle.strip(),
        display_name=payload.display_name.strip(),
        status="connected",
        granted_scopes=scopes,
        official_api_name=spec.official_api_name,
        supported_capabilities=list(spec.supported_capabilities),
        access_token_encrypted=encrypted_access,
        refresh_token_encrypted=encrypted_refresh,
        token_expires_at=expires_at,
        last_refreshed_at=now,
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return _to_account_response(account)


def list_social_accounts(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    include_disconnected: bool = False,
) -> list[SocialAccountResponse]:
    """List social accounts in the active workspace without exposing secrets."""
    query = select(SocialAccount).where(SocialAccount.workspace_id == workspace_id)
    if not include_disconnected:
        query = query.where(SocialAccount.status == "connected")
    accounts = db.scalars(query.order_by(SocialAccount.created_at.desc())).all()
    return [_to_account_response(acc) for acc in accounts]


def refresh_social_account_token(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    settings: Settings,
) -> SocialAccountResponse:
    """Refresh an OAuth access token using the encrypted refresh token."""
    account = db.scalar(
        select(SocialAccount).where(
            SocialAccount.id == account_id,
            SocialAccount.workspace_id == workspace_id,
        )
    )
    if account is None:
        raise NotFoundError("Social account not found")
    if account.status != "connected":
        raise ConflictError("Cannot refresh token for a disconnected social account")
    if not account.refresh_token_encrypted:
        raise ConflictError("No refresh token stored for this social account")

    refresh_token = decrypt_token(account.refresh_token_encrypted, settings)
    now = datetime.now(UTC)
    refreshed_access = f"refreshed_{account.platform}_{uuid.uuid4().hex}_{refresh_token[:4]}"
    account.access_token_encrypted = encrypt_token(refreshed_access, settings)
    account.token_expires_at = now + timedelta(hours=1)
    account.last_refreshed_at = now
    db.commit()
    db.refresh(account)
    return _to_account_response(account)


def disconnect_social_account(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
) -> SocialAccountDisconnectResponse:
    """Disconnect a social account, wipe stored tokens, and stop scheduled posts."""
    account = db.scalar(
        select(SocialAccount).where(
            SocialAccount.id == account_id,
            SocialAccount.workspace_id == workspace_id,
        )
    )
    if account is None:
        raise NotFoundError("Social account not found")

    now = datetime.now(UTC)
    account.status = "disconnected"
    account.access_token_encrypted = None
    account.refresh_token_encrypted = None
    account.token_expires_at = None
    account.disconnected_at = now

    pending_posts = db.scalars(
        select(SocialPost).where(
            SocialPost.workspace_id == workspace_id,
            SocialPost.social_account_id == account.id,
            SocialPost.status.in_(["pending_approval", "scheduled", "publishing"]),
        )
    ).all()

    stopped_count = 0
    for post in pending_posts:
        post.status = "cancelled"
        post.error_message = "Social account disconnected; scheduled publish stopped"
        stopped_count += 1

    db.commit()
    db.refresh(account)
    return SocialAccountDisconnectResponse(
        account_id=account.id,
        platform=account.platform,  # type: ignore[arg-type]
        status=account.status,  # type: ignore[arg-type]
        tokens_removed=True,
        stopped_post_count=stopped_count,
        disconnected_at=now,
    )


def schedule_social_post(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: PostScheduleRequest,
) -> PostResponse:
    """Run Publishing Agent preparation and create a post awaiting explicit user approval."""
    video_job = db.scalar(
        select(VideoJob).where(
            VideoJob.id == payload.video_job_id,
            VideoJob.workspace_id == workspace_id,
        )
    )
    if video_job is None:
        raise NotFoundError("Video job not found")
    if video_job.status != "completed" or video_job.validation_status != "passed":
        raise ConflictError("Only completed and validated videos can be prepared for publishing")

    account = db.scalar(
        select(SocialAccount).where(
            SocialAccount.id == payload.social_account_id,
            SocialAccount.workspace_id == workspace_id,
        )
    )
    if account is None:
        raise NotFoundError("Social account not found")
    if account.status != "connected":
        raise ConflictError("Target social account is disconnected")

    compatibility_report, capabilities_used, selected_ratio = build_compatibility_report(
        video_job=video_job,
        account=account,
        scheduled_for=payload.scheduled_for,
    )
    if not compatibility_report["compatible"]:
        failed_checks = [c["check"] for c in compatibility_report["checks"] if not c["passed"]]
        raise AppError(
            f"Video or account is incompatible with {account.platform} official API: "
            f"{', '.join(failed_checks)}",
            status_code=422,
            code="PLATFORM_COMPATIBILITY_FAILED",
            details=compatibility_report,
        )

    prepared_caption, prepared_hashtags = generate_platform_caption_and_hashtags(
        platform=account.platform,
        video_title=video_job.title,
        scene_plan=list(video_job.scene_plan or []),
        caption_override=payload.caption_override,
        hashtags_override=payload.hashtags_override,
    )
    prepared_thumbnail = prepare_platform_thumbnail(
        platform=account.platform,
        video_job=video_job,
        selected_ratio=selected_ratio,
        thumbnail_title=payload.thumbnail_title,
    )

    post = SocialPost(
        workspace_id=workspace_id,
        video_job_id=video_job.id,
        social_account_id=account.id,
        created_by_user_id=user_id,
        platform=account.platform,
        status="pending_approval",
        approval_status="pending_approval",
        scheduled_for=payload.scheduled_for,
        prepared_caption=prepared_caption,
        prepared_hashtags=prepared_hashtags,
        prepared_thumbnail=prepared_thumbnail,
        compatibility_report=compatibility_report,
        capabilities_used=capabilities_used,
        simulate_publish_failure=payload.simulate_publish_failure,
    )
    db.add(post)
    db.commit()

    loaded = db.scalar(
        select(SocialPost)
        .options(selectinload(SocialPost.social_account))
        .where(SocialPost.id == post.id)
    )
    assert loaded is not None
    return _to_post_response(loaded)


def _ensure_valid_access_token(
    db: Session,
    *,
    account: SocialAccount,
    settings: Settings,
) -> str:
    if account.status != "connected" or not account.access_token_encrypted:
        raise ConflictError("Social account is disconnected or missing OAuth token")

    now = datetime.now(UTC)
    expires_at = account.token_expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)

    if expires_at is not None and expires_at <= now + timedelta(seconds=60):
        if account.refresh_token_encrypted:
            refresh_social_account_token(
                db,
                workspace_id=account.workspace_id,
                account_id=account.id,
                settings=settings,
            )
            db.refresh(account)
        else:
            raise ConflictError("OAuth access token expired and no refresh token is available")

    assert account.access_token_encrypted is not None
    return decrypt_token(account.access_token_encrypted, settings)


def _run_publish_execution(
    db: Session,
    *,
    post: SocialPost,
    account: SocialAccount,
    settings: Settings,
) -> SocialPost:
    access_token = _ensure_valid_access_token(db, account=account, settings=settings)
    now = datetime.now(UTC)
    post.attempt_count += 1
    post.last_attempt_at = now

    ok, response_payload, ext_id, post_url, error_msg = execute_official_platform_publish(
        post=post,
        account=account,
        access_token=access_token,
    )
    post.platform_response = response_payload
    if ok:
        post.status = "published"
        post.platform_post_id = ext_id
        post.platform_post_url = post_url
        post.published_at = now
        post.error_message = None
    else:
        post.status = "failed"
        post.error_message = error_msg

    from app.modules.notifications.service import emit_notification

    emit_notification(
        db,
        event_type="publish_succeeded" if ok else "publish_failed",
        title=(f"Published to {post.platform}" if ok else f"Publishing failed on {post.platform}"),
        message=(
            f"Your {post.platform} post was published successfully."
            if ok
            else f"Your {post.platform} post failed to publish: {error_msg or 'unknown error'}."
        ),
        user_id=post.created_by_user_id,
        workspace_id=post.workspace_id,
        action_url="/calendar",
        metadata={
            "post_id": str(post.id),
            "platform": post.platform,
            "status": post.status,
        },
        commit=False,
    )

    db.commit()
    db.refresh(post)
    return post


def approve_and_publish_post(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    post_id: uuid.UUID,
    payload: PostApprovePublishRequest,
    settings: Settings,
) -> PostResponse:
    """Explicit human approval gate before publishing to a connected social account."""
    post = db.scalar(
        select(SocialPost)
        .options(selectinload(SocialPost.social_account))
        .where(SocialPost.id == post_id, SocialPost.workspace_id == workspace_id)
    )
    if post is None:
        raise NotFoundError("Post not found")

    if post.status == "cancelled":
        raise ConflictError("Cancelled post cannot be published")
    if post.status == "published":
        raise ConflictError("Post has already been published")

    if not payload.approved:
        post.approval_status = "rejected"
        post.status = "cancelled"
        post.error_message = "Publishing rejected during human approval review"
        db.commit()
        db.refresh(post)
        return _to_post_response(post)

    account = post.social_account
    if account is None or account.status != "connected":
        raise ConflictError("Connected social account is required to publish")

    if payload.caption is not None and payload.caption.strip():
        post.prepared_caption = payload.caption.strip()
    if payload.hashtags is not None:
        post.prepared_hashtags = [
            tag if tag.startswith("#") else f"#{tag}" for tag in payload.hashtags if tag.strip()
        ]

    now = datetime.now(UTC)
    post.approval_status = "approved"
    post.approved_by_user_id = user_id
    post.approved_at = now
    if not payload.publish_immediately:
        if post.scheduled_for is None:
            post.scheduled_for = now + timedelta(hours=1)
        post.status = "scheduled"
        db.commit()
        db.refresh(post)
        return _to_post_response(post)

    post.status = "publishing"
    db.commit()

    updated = _run_publish_execution(db, post=post, account=account, settings=settings)
    return _to_post_response(updated)


def reschedule_social_post(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    payload: PostRescheduleRequest,
) -> PostResponse:
    """Reschedule a draft, scheduled, or failed post to a new target timestamp."""
    post = db.scalar(
        select(SocialPost)
        .options(selectinload(SocialPost.social_account))
        .where(SocialPost.id == post_id, SocialPost.workspace_id == workspace_id)
    )
    if post is None:
        raise NotFoundError("Post not found")
    if post.status in ("published", "cancelled"):
        raise ConflictError(f"Cannot reschedule a {post.status} post")

    scheduled_for = payload.scheduled_for
    if scheduled_for.tzinfo is None:
        scheduled_for = scheduled_for.replace(tzinfo=UTC)

    post.scheduled_for = scheduled_for
    if post.status == "pending_approval" and post.approval_status == "approved":
        post.status = "scheduled"
    db.commit()
    db.refresh(post)
    return _to_post_response(post)


def retry_failed_post(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    payload: PostRetryRequest,
    settings: Settings,
) -> PostResponse:
    """Retry a failed post publish after checking approval and account status."""
    post = db.scalar(
        select(SocialPost)
        .options(selectinload(SocialPost.social_account))
        .where(SocialPost.id == post_id, SocialPost.workspace_id == workspace_id)
    )
    if post is None:
        raise NotFoundError("Post not found")
    if post.status != "failed":
        raise ConflictError("Only failed posts can be retried")
    if post.approval_status != "approved":
        raise ConflictError("Post must be approved before retrying")

    account = post.social_account
    if account is None or account.status != "connected":
        raise ConflictError("Target social account is disconnected")

    post.simulate_publish_failure = payload.simulate_publish_failure
    post.status = "publishing"
    db.commit()

    updated = _run_publish_execution(db, post=post, account=account, settings=settings)
    return _to_post_response(updated)


def list_posts_history(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    status_filter: str | None = None,
    platform_filter: str | None = None,
    limit: int = 50,
) -> list[PostResponse]:
    """Return publishing history in the workspace, newest first."""
    query = (
        select(SocialPost)
        .options(selectinload(SocialPost.social_account))
        .where(SocialPost.workspace_id == workspace_id)
    )
    if status_filter:
        normalized_status = "pending_approval" if status_filter == "draft" else status_filter
        query = query.where(SocialPost.status == normalized_status)
    if platform_filter:
        query = query.where(SocialPost.platform == platform_filter)

    posts = db.scalars(query.order_by(SocialPost.created_at.desc()).limit(limit)).all()
    return [_to_post_response(post) for post in posts]


def list_calendar_posts(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    status_filter: str | None = None,
    platform_filter: str | None = None,
    limit: int = 100,
) -> list[PostResponse]:
    """Return calendar-ordered posts filtered by date range, status, and platform."""
    effective_time = func.coalesce(
        SocialPost.scheduled_for, SocialPost.published_at, SocialPost.created_at
    )
    query = (
        select(SocialPost)
        .options(selectinload(SocialPost.social_account))
        .where(SocialPost.workspace_id == workspace_id)
    )
    if status_filter:
        normalized_status = "pending_approval" if status_filter == "draft" else status_filter
        query = query.where(SocialPost.status == normalized_status)
    if platform_filter:
        query = query.where(SocialPost.platform == platform_filter)
    if start_at is not None:
        normalized_start = start_at if start_at.tzinfo else start_at.replace(tzinfo=UTC)
        query = query.where(effective_time >= normalized_start)
    if end_at is not None:
        normalized_end = end_at if end_at.tzinfo else end_at.replace(tzinfo=UTC)
        query = query.where(effective_time <= normalized_end)

    posts = db.scalars(
        query.order_by(effective_time.asc(), SocialPost.created_at.desc()).limit(limit)
    ).all()
    return [_to_post_response(post) for post in posts]


def get_post_status(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
) -> PostResponse:
    """Return detailed status, platform response, and retry availability for a post."""
    post = db.scalar(
        select(SocialPost)
        .options(selectinload(SocialPost.social_account))
        .where(SocialPost.id == post_id, SocialPost.workspace_id == workspace_id)
    )
    if post is None:
        raise NotFoundError("Post not found")
    return _to_post_response(post)


def publish_post_worker_job(
    post_id: uuid.UUID,
    *,
    settings: Settings | None = None,
    bind: Engine | Connection | None = None,
) -> dict[str, str]:
    """Execute an approved post publish in a background worker session."""
    cfg = settings or get_settings()
    if bind is not None:
        session_local = sessionmaker(bind=bind, autoflush=False, autocommit=False, future=True)
    else:
        session_local = get_session_factory(cfg.database_url)

    with session_local() as db:
        post = db.scalar(
            select(SocialPost)
            .options(selectinload(SocialPost.social_account))
            .where(SocialPost.id == post_id)
        )
        if post is None:
            return {"status": "missing"}
        if post.approval_status != "approved" or post.social_account is None:
            return {"status": "skipped"}
        updated = _run_publish_execution(db, post=post, account=post.social_account, settings=cfg)
        return {"status": updated.status, "post_id": str(updated.id)}
