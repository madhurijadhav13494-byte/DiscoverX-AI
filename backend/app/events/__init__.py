from __future__ import annotations

from app.events.dispatcher import EventDispatcher, event_dispatcher, publish_event
from app.events.notifications import (
    register_notification_handlers,
    trigger_credit_warning,
    trigger_email_verification,
    trigger_important_discovery,
    trigger_publish_failed,
    trigger_publish_succeeded,
    trigger_research_completed,
    trigger_scheduled_post_reminder,
    trigger_script_completed,
    trigger_subscription_changed,
    trigger_video_completed,
    trigger_welcome,
)
from app.events.types import ALL_NOTIFICATION_EVENT_TYPES, DomainEvent, DomainEventType

__all__ = [
    "ALL_NOTIFICATION_EVENT_TYPES",
    "DomainEvent",
    "DomainEventType",
    "EventDispatcher",
    "event_dispatcher",
    "publish_event",
    "register_notification_handlers",
    "trigger_credit_warning",
    "trigger_email_verification",
    "trigger_important_discovery",
    "trigger_publish_failed",
    "trigger_publish_succeeded",
    "trigger_research_completed",
    "trigger_scheduled_post_reminder",
    "trigger_script_completed",
    "trigger_subscription_changed",
    "trigger_video_completed",
    "trigger_welcome",
]
