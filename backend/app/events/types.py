from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

DomainEventType = Literal[
    "email_verification",
    "welcome",
    "important_discovery",
    "research_completed",
    "script_completed",
    "video_completed",
    "publish_succeeded",
    "publish_failed",
    "scheduled_post_reminder",
    "credit_warning",
    "subscription_changed",
]

ALL_NOTIFICATION_EVENT_TYPES: tuple[DomainEventType, ...] = (
    "email_verification",
    "welcome",
    "important_discovery",
    "research_completed",
    "script_completed",
    "video_completed",
    "publish_succeeded",
    "publish_failed",
    "scheduled_post_reminder",
    "credit_warning",
    "subscription_changed",
)


@dataclass(frozen=True)
class DomainEvent:
    """Typed domain event emitted by backend workflows to trigger notifications."""

    event_type: DomainEventType
    title: str
    message: str
    user_id: uuid.UUID | None = None
    workspace_id: uuid.UUID | None = None
    action_url: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    email_subject: str | None = None
    commit: bool = False
