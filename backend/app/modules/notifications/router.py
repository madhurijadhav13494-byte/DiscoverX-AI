from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.identity.dependencies import get_current_user, get_workspace_context
from app.modules.identity.models import User
from app.modules.identity.schemas import AuthContext
from app.modules.notifications.schemas import (
    NotificationChannelRuleResponse,
    NotificationListResponse,
    NotificationMarkAllReadResponse,
    NotificationResponse,
    ScheduledReminderCheckResponse,
)
from app.modules.notifications.service import (
    dispatch_due_scheduled_post_reminders,
    get_channel_rules,
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListResponse)
def get_notifications_endpoint(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    workspace_id: Annotated[uuid.UUID | None, Query()] = None,
    unread_only: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> NotificationListResponse:
    """List in-app notifications for the authenticated user."""
    return list_notifications(
        db,
        user_id=user.id,
        workspace_id=workspace_id,
        unread_only=unread_only,
        limit=limit,
    )


@router.get("/channels", response_model=list[NotificationChannelRuleResponse])
def get_notification_channels_endpoint(
    _user: Annotated[User, Depends(get_current_user)],
) -> list[NotificationChannelRuleResponse]:
    """Return the configured delivery channel per notification event type."""
    return get_channel_rules()


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read_endpoint(
    notification_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationResponse:
    """Mark a single notification as read."""
    return mark_notification_read(db, notification_id=notification_id, user_id=user.id)


@router.post("/read-all", response_model=NotificationMarkAllReadResponse)
def mark_all_notifications_read_endpoint(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    workspace_id: Annotated[uuid.UUID | None, Query()] = None,
) -> NotificationMarkAllReadResponse:
    """Mark all unread notifications as read for the authenticated user."""
    updated = mark_all_notifications_read(db, user_id=user.id, workspace_id=workspace_id)
    return NotificationMarkAllReadResponse(updated_count=updated)


@router.post("/reminders/check", response_model=ScheduledReminderCheckResponse)
def check_scheduled_post_reminders_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    window_minutes: Annotated[int, Query(ge=1, le=1440)] = 60,
) -> ScheduledReminderCheckResponse:
    """Trigger scheduled-post reminder notifications for upcoming posts in the workspace."""
    sent = dispatch_due_scheduled_post_reminders(
        db,
        workspace_id=context.workspace_id,
        window_minutes=window_minutes,
    )
    return ScheduledReminderCheckResponse(reminders_sent=sent)
