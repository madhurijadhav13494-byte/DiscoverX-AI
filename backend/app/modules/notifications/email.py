from __future__ import annotations

import logging
from typing import Any

from app.core.config import Settings
from app.modules.identity.email import (
    DispatchedEmail,
    clear_email_outbox,
    dispatch_transactional_email,
    get_email_outbox,
)

logger = logging.getLogger(__name__)

EMAIL_SUBJECT_PREFIXES: dict[str, str] = {
    "email_verification": "Verify your DiscoverX AI email",
    "welcome": "Welcome to DiscoverX AI",
    "important_discovery": "High-importance discovery alert",
    "research_completed": "Deep research report ready",
    "script_completed": "Script generation completed",
    "video_completed": "Video render completed",
    "publish_succeeded": "Post published successfully",
    "publish_failed": "Post publishing failed",
    "scheduled_post_reminder": "Upcoming scheduled post reminder",
    "credit_warning": "AI credit usage warning",
    "subscription_changed": "Subscription status updated",
}


def render_notification_email(
    event_type: str,
    *,
    title: str,
    message: str,
    action_url: str | None = None,
    metadata: dict[str, Any] | None = None,
    subject_override: str | None = None,
) -> tuple[str, str]:
    """Render email subject and plain-text body for a notification event."""
    default_title = title or EMAIL_SUBJECT_PREFIXES.get(event_type, "Notification")
    subject = subject_override or f"[DiscoverX AI] {default_title}"
    lines = [title, "", message]
    if action_url:
        lines.extend(["", f"Open in DiscoverX AI: {action_url}"])
    if metadata:
        details = ", ".join(f"{k}={v}" for k, v in metadata.items() if v is not None)
        if details:
            lines.extend(["", f"Details: {details}"])
    return subject, "\n".join(lines)


def send_notification_email(
    *,
    to_email: str,
    event_type: str,
    title: str,
    message: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    action_url: str | None = None,
    metadata: dict[str, Any] | None = None,
    subject_override: str | None = None,
    settings: Settings | None = None,
) -> None:
    """Render and dispatch a notification email via the transactional email pipeline."""
    subject, body_text = render_notification_email(
        event_type,
        title=title,
        message=message,
        action_url=action_url,
        metadata=metadata,
        subject_override=subject_override,
    )
    context: dict[str, Any] = {
        "user_id": user_id,
        "workspace_id": workspace_id,
        "title": title,
        "message": message,
        "body_text": body_text,
        "action_url": action_url,
        **(metadata or {}),
    }
    dispatch_transactional_email(
        to_email=to_email,
        subject=subject,
        template=event_type,
        context=context,
        settings=settings,
    )


__all__ = [
    "DispatchedEmail",
    "EMAIL_SUBJECT_PREFIXES",
    "clear_email_outbox",
    "get_email_outbox",
    "render_notification_email",
    "send_notification_email",
]
