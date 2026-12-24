from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.events.dispatcher import event_dispatcher, publish_event
from app.events.types import ALL_NOTIFICATION_EVENT_TYPES, DomainEvent, DomainEventType
from app.modules.notifications.models import Notification
from app.modules.notifications.service import emit_notification


def _handle_notification_event(db: Session, event: DomainEvent) -> list[Notification]:
    """Translate a DomainEvent into in-app and/or email notifications."""
    return emit_notification(
        db,
        event_type=event.event_type,
        title=event.title,
        message=event.message,
        user_id=event.user_id,
        workspace_id=event.workspace_id,
        action_url=event.action_url,
        metadata=event.metadata,
        email_subject=event.email_subject,
        commit=event.commit,
    )


def register_notification_handlers() -> None:
    """Register notification handlers for all supported domain event types."""
    for event_type in ALL_NOTIFICATION_EVENT_TYPES:
        event_dispatcher.register(event_type, _handle_notification_event)


register_notification_handlers()


def _emit(
    db: Session,
    *,
    event_type: DomainEventType,
    title: str,
    message: str,
    user_id: uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
    action_url: str | None = None,
    metadata: dict[str, Any] | None = None,
    email_subject: str | None = None,
    commit: bool = False,
) -> list[Notification]:
    results = publish_event(
        db,
        DomainEvent(
            event_type=event_type,
            title=title,
            message=message,
            user_id=user_id,
            workspace_id=workspace_id,
            action_url=action_url,
            metadata=dict(metadata or {}),
            email_subject=email_subject,
            commit=commit,
        ),
    )
    return results[0] if results and isinstance(results[0], list) else []


def trigger_email_verification(
    db: Session,
    *,
    user_id: uuid.UUID,
    verification_token: str,
    commit: bool = False,
) -> list[Notification]:
    """Trigger email verification notification."""
    return _emit(
        db,
        event_type="email_verification",
        title="Verify your email address",
        message="Confirm your email address to activate your DiscoverX AI account.",
        user_id=user_id,
        action_url=f"/verify?token={verification_token}",
        metadata={"verification_token": verification_token},
        commit=commit,
    )


def trigger_welcome(
    db: Session,
    *,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID | None = None,
    full_name: str | None = None,
    commit: bool = False,
) -> list[Notification]:
    """Trigger welcome notification after account verification."""
    greeting = f"Welcome to DiscoverX AI, {full_name}!" if full_name else "Welcome to DiscoverX AI!"
    return _emit(
        db,
        event_type="welcome",
        title=greeting,
        message=(
            "Your account is verified. Explore Discover, Research, Script Studio, and Video Studio."
        ),
        user_id=user_id,
        workspace_id=workspace_id,
        action_url="/overview",
        commit=commit,
    )


def trigger_important_discovery(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    discovery_id: uuid.UUID,
    title: str,
    importance_score: float,
    commit: bool = False,
) -> list[Notification]:
    """Trigger important discovery alert for workspace members."""
    return _emit(
        db,
        event_type="important_discovery",
        title=f"Important discovery: {title}",
        message=f"High-signal discovery scored {importance_score:.1f} and needs your review.",
        workspace_id=workspace_id,
        action_url="/discover",
        metadata={"discovery_id": str(discovery_id), "importance_score": importance_score},
        commit=commit,
    )


def trigger_research_completed(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    report_id: uuid.UUID,
    topic: str,
    commit: bool = False,
) -> list[Notification]:
    """Trigger notification when deep research completes."""
    return _emit(
        db,
        event_type="research_completed",
        title=f"Research completed: {topic}",
        message=f"Your deep research report for '{topic}' is ready with citations.",
        user_id=user_id,
        workspace_id=workspace_id,
        action_url="/research",
        metadata={"report_id": str(report_id), "topic": topic},
        commit=commit,
    )


def trigger_script_completed(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    script_id: uuid.UUID,
    title: str,
    commit: bool = False,
) -> list[Notification]:
    """Trigger notification when script generation completes."""
    return _emit(
        db,
        event_type="script_completed",
        title=f"Script ready: {title}",
        message=f"Script '{title}' has been generated in Script Studio.",
        user_id=user_id,
        workspace_id=workspace_id,
        action_url="/scripts",
        metadata={"script_id": str(script_id)},
        commit=commit,
    )


def trigger_video_completed(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    video_job_id: uuid.UUID,
    title: str,
    commit: bool = False,
) -> list[Notification]:
    """Trigger notification when video rendering completes."""
    return _emit(
        db,
        event_type="video_completed",
        title=f"Video ready: {title}",
        message=f"Video '{title}' finished rendering and passed validation.",
        user_id=user_id,
        workspace_id=workspace_id,
        action_url="/video-studio",
        metadata={"video_job_id": str(video_job_id)},
        commit=commit,
    )


def trigger_publish_succeeded(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    post_id: uuid.UUID,
    platform: str,
    commit: bool = False,
) -> list[Notification]:
    """Trigger notification when social post publishing succeeds."""
    return _emit(
        db,
        event_type="publish_succeeded",
        title=f"Published to {platform}",
        message=f"Your scheduled {platform} post has been published.",
        user_id=user_id,
        workspace_id=workspace_id,
        action_url="/calendar",
        metadata={"post_id": str(post_id), "platform": platform},
        commit=commit,
    )


def trigger_publish_failed(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    post_id: uuid.UUID,
    platform: str,
    error: str,
    commit: bool = False,
) -> list[Notification]:
    """Trigger notification when social post publishing fails."""
    return _emit(
        db,
        event_type="publish_failed",
        title=f"Publishing failed on {platform}",
        message=f"Publishing to {platform} failed: {error}",
        user_id=user_id,
        workspace_id=workspace_id,
        action_url="/calendar",
        metadata={"post_id": str(post_id), "platform": platform, "error": error},
        commit=commit,
    )


def trigger_scheduled_post_reminder(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    post_id: uuid.UUID,
    platform: str,
    scheduled_for_iso: str,
    caption_preview: str,
    commit: bool = False,
) -> list[Notification]:
    """Trigger scheduled post reminder notification."""
    return _emit(
        db,
        event_type="scheduled_post_reminder",
        title=f"Upcoming scheduled {platform} post",
        message=(
            f"Your {platform} post '{caption_preview[:80]}' is scheduled for {scheduled_for_iso}."
        ),
        user_id=user_id,
        workspace_id=workspace_id,
        action_url="/calendar",
        metadata={"post_id": str(post_id), "platform": platform},
        commit=commit,
    )


def trigger_credit_warning(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    credits_used: int,
    credits_limit: int,
    commit: bool = False,
) -> list[Notification]:
    """Trigger credit warning notification when usage crosses threshold."""
    pct = round((credits_used / credits_limit) * 100, 1) if credits_limit > 0 else 100.0
    return _emit(
        db,
        event_type="credit_warning",
        title="AI credit usage warning",
        message=f"Workspace has used {credits_used} of {credits_limit} credits ({pct}%).",
        workspace_id=workspace_id,
        action_url="/billing",
        metadata={"credits_used": credits_used, "credits_limit": credits_limit, "usage_pct": pct},
        commit=commit,
    )


def trigger_subscription_changed(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    plan_id: str,
    status: str,
    commit: bool = False,
) -> list[Notification]:
    """Trigger subscription change notification."""
    return _emit(
        db,
        event_type="subscription_changed",
        title=f"Subscription updated: {plan_id}",
        message=f"Your workspace subscription is now {plan_id} ({status}).",
        workspace_id=workspace_id,
        action_url="/billing",
        metadata={"plan_id": plan_id, "status": status},
        commit=commit,
    )
