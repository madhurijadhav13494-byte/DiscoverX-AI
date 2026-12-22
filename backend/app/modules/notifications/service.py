from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.identity.email import dispatch_transactional_email
from app.modules.identity.models import User, WorkspaceMember
from app.modules.notifications.models import Notification
from app.modules.notifications.schemas import (
    NotificationChannelRuleResponse,
    NotificationListResponse,
    NotificationResponse,
)

logger = logging.getLogger(__name__)

DeliveryChannel = Literal["email", "in_app", "both"]

EVENT_CHANNEL_MAP: dict[str, dict[str, str]] = {
    "email_verification": {
        "channel": "email",
        "description": "Email verification link sent on registration",
    },
    "welcome": {
        "channel": "both",
        "description": "Welcome notification and email after account verification",
    },
    "important_discovery": {
        "channel": "both",
        "description": "High-importance discovery event detected by ingestion",
    },
    "research_completed": {
        "channel": "both",
        "description": "AI deep research report completed",
    },
    "script_completed": {
        "channel": "in_app",
        "description": "Script generation completed in Script Studio",
    },
    "video_completed": {
        "channel": "both",
        "description": "Video rendering and validation completed",
    },
    "publish_succeeded": {
        "channel": "both",
        "description": "Social post published successfully",
    },
    "publish_failed": {
        "channel": "both",
        "description": "Social post publishing failed",
    },
    "scheduled_post_reminder": {
        "channel": "both",
        "description": "Upcoming scheduled post reminder",
    },
    "credit_warning": {
        "channel": "both",
        "description": "AI credit usage threshold warning or exhaustion",
    },
    "subscription_changed": {
        "channel": "both",
        "description": "Subscription plan, billing status, or recovery update",
    },
}


def get_channel_rules() -> list[NotificationChannelRuleResponse]:
    """Return the configured delivery channel per notification event type."""
    return [
        NotificationChannelRuleResponse(
            event_type=event_type,
            channel=info["channel"],
            description=info["description"],
        )
        for event_type, info in EVENT_CHANNEL_MAP.items()
    ]


def serialize_notification(notif: Notification) -> NotificationResponse:
    """Convert a Notification ORM model into a response schema."""
    return NotificationResponse(
        id=notif.id,
        workspace_id=notif.workspace_id,
        user_id=notif.user_id,
        event_type=notif.event_type,
        channel=notif.channel,
        title=notif.title,
        message=notif.message,
        action_url=notif.action_url,
        is_read=notif.is_read,
        read_at=notif.read_at,
        email_dispatched=notif.email_dispatched,
        metadata_json=notif.metadata_json or {},
        created_at=notif.created_at,
    )


def _resolve_target_users(
    db: Session,
    *,
    user_id: uuid.UUID | None,
    workspace_id: uuid.UUID | None,
) -> list[User]:
    """Resolve active recipient users from explicit user_id or workspace membership."""
    if user_id is not None:
        user = db.scalar(
            select(User).where(
                User.id == user_id,
                User.deleted_at.is_(None),
                User.is_active.is_(True),
            )
        )
        return [user] if user is not None else []

    if workspace_id is not None:
        return list(
            db.scalars(
                select(User)
                .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
                .where(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.deleted_at.is_(None),
                    WorkspaceMember.status == "active",
                    User.deleted_at.is_(None),
                    User.is_active.is_(True),
                )
            ).all()
        )
    return []


def _user_allows_email(user: User, event_type: str) -> bool:
    if event_type in ("email_verification", "welcome"):
        return True
    prefs = user.preferences if isinstance(user.preferences, dict) else {}
    return bool(prefs.get("email_notifications", True))


def emit_notification(
    db: Session,
    *,
    event_type: str,
    title: str,
    message: str,
    user_id: uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
    action_url: str | None = None,
    metadata: dict[str, Any] | None = None,
    email_subject: str | None = None,
    commit: bool = False,
) -> list[Notification]:
    """Create in-app notification(s) and/or dispatch email according to EVENT_CHANNEL_MAP."""
    rule = EVENT_CHANNEL_MAP.get(event_type, {"channel": "in_app"})
    channel = rule["channel"]
    recipients = _resolve_target_users(db, user_id=user_id, workspace_id=workspace_id)
    if not recipients:
        return []

    created: list[Notification] = []
    meta = dict(metadata or {})

    for user in recipients:
        email_sent = False
        if channel in ("email", "both") and _user_allows_email(user, event_type):
            try:
                dispatch_transactional_email(
                    to_email=user.email,
                    subject=email_subject or f"[DiscoverX AI] {title}",
                    template=event_type,
                    context={
                        "user_id": str(user.id),
                        "workspace_id": str(workspace_id) if workspace_id else None,
                        "title": title,
                        "message": message,
                        "action_url": action_url,
                        **meta,
                    },
                )
                email_sent = True
            except Exception:
                logger.warning(
                    "notification_email_dispatch_failed",
                    extra={"event_type": event_type, "user_id": str(user.id)},
                )

        if channel in ("in_app", "both"):
            notif = Notification(
                workspace_id=workspace_id,
                user_id=user.id,
                event_type=event_type,
                channel=channel,
                title=title[:255],
                message=message,
                action_url=action_url,
                is_read=False,
                email_dispatched=email_sent,
                metadata_json=meta,
            )
            db.add(notif)
            created.append(notif)

    if created:
        if commit:
            db.commit()
            for notif in created:
                db.refresh(notif)
        else:
            db.flush()

    return created


def list_notifications(
    db: Session,
    *,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID | None = None,
    unread_only: bool = False,
    limit: int = 50,
) -> NotificationListResponse:
    """List in-app notifications for a user, optionally filtered by workspace and read state."""
    base_filters = [
        Notification.user_id == user_id,
        Notification.deleted_at.is_(None),
    ]
    if workspace_id is not None:
        base_filters.append(
            (Notification.workspace_id == workspace_id) | (Notification.workspace_id.is_(None))
        )

    unread_count = db.scalar(
        select(func.count(Notification.id)).where(*base_filters, Notification.is_read.is_(False))
    )
    total_count = db.scalar(select(func.count(Notification.id)).where(*base_filters))

    query_filters = list(base_filters)
    if unread_only:
        query_filters.append(Notification.is_read.is_(False))

    rows = db.scalars(
        select(Notification)
        .where(*query_filters)
        .order_by(Notification.created_at.desc())
        .limit(max(1, min(limit, 200)))
    ).all()

    return NotificationListResponse(
        items=[serialize_notification(row) for row in rows],
        unread_count=int(unread_count or 0),
        total=int(total_count or 0),
    )


def mark_notification_read(
    db: Session,
    *,
    notification_id: uuid.UUID,
    user_id: uuid.UUID,
) -> NotificationResponse:
    """Mark a single notification as read for the owning user."""
    notif = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
            Notification.deleted_at.is_(None),
        )
    )
    if notif is None:
        raise NotFoundError("Notification not found")

    if not notif.is_read:
        notif.is_read = True
        notif.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(notif)

    return serialize_notification(notif)


def mark_all_notifications_read(
    db: Session,
    *,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID | None = None,
) -> int:
    """Mark all unread notifications for the user (and optional workspace) as read."""
    filters = [
        Notification.user_id == user_id,
        Notification.deleted_at.is_(None),
        Notification.is_read.is_(False),
    ]
    if workspace_id is not None:
        filters.append(
            (Notification.workspace_id == workspace_id) | (Notification.workspace_id.is_(None))
        )

    unread = list(db.scalars(select(Notification).where(*filters)).all())
    now = datetime.now(UTC)
    for notif in unread:
        notif.is_read = True
        notif.read_at = now
    if unread:
        db.commit()
    return len(unread)


def dispatch_due_scheduled_post_reminders(
    db: Session,
    *,
    workspace_id: uuid.UUID | None = None,
    now: datetime | None = None,
    window_minutes: int = 60,
) -> int:
    """Emit scheduled_post_reminder notifications for upcoming scheduled social posts."""
    from app.modules.social.models import SocialPost

    current = now or datetime.now(UTC)
    horizon = current + timedelta(minutes=max(1, window_minutes))

    filters = [
        SocialPost.status == "scheduled",
        SocialPost.scheduled_for.is_not(None),
        SocialPost.scheduled_for >= current,
        SocialPost.scheduled_for <= horizon,
    ]
    if workspace_id is not None:
        filters.append(SocialPost.workspace_id == workspace_id)

    due_posts = list(db.scalars(select(SocialPost).where(*filters)).all())
    if not due_posts:
        return 0

    existing_post_ids: set[str] = set()
    existing_reminders = db.scalars(
        select(Notification).where(
            Notification.event_type == "scheduled_post_reminder",
            Notification.deleted_at.is_(None),
        )
    ).all()
    for notif in existing_reminders:
        post_id = (notif.metadata_json or {}).get("post_id")
        if post_id:
            existing_post_ids.add(str(post_id))

    sent = 0
    for post in due_posts:
        if str(post.id) in existing_post_ids:
            continue
        created = emit_notification(
            db,
            event_type="scheduled_post_reminder",
            title=f"Upcoming scheduled {post.platform} post",
            message=(
                f"Your {post.platform} post '{post.prepared_caption[:80]}' is scheduled for "
                f"{post.scheduled_for.isoformat() if post.scheduled_for else 'soon'}."
            ),
            user_id=post.created_by_user_id,
            workspace_id=post.workspace_id,
            action_url="/calendar",
            metadata={"post_id": str(post.id), "platform": post.platform},
            commit=False,
        )
        if created:
            sent += 1

    if sent:
        db.commit()
    return sent
