from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class NotificationResponse(BaseModel):
    """Serialized in-app notification record."""

    id: uuid.UUID
    workspace_id: uuid.UUID | None = None
    user_id: uuid.UUID
    event_type: str
    channel: str
    title: str
    message: str
    action_url: str | None = None
    is_read: bool
    read_at: datetime | None = None
    email_dispatched: bool
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class NotificationListResponse(BaseModel):
    """Paginated/filtered list of notifications and unread count."""

    items: list[NotificationResponse] = Field(default_factory=list)
    unread_count: int
    total: int


class NotificationMarkAllReadResponse(BaseModel):
    """Result of marking all notifications as read."""

    updated_count: int


class NotificationChannelRuleResponse(BaseModel):
    """Channel delivery policy for a notification event type."""

    event_type: str
    channel: str
    description: str


class ScheduledReminderCheckResponse(BaseModel):
    """Result of checking and dispatching due scheduled-post reminders."""

    reminders_sent: int
