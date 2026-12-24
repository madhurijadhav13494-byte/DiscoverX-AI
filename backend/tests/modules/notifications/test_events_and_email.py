from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.events import (
    ALL_NOTIFICATION_EVENT_TYPES,
    event_dispatcher,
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
from app.modules.identity.email import clear_email_outbox, get_email_outbox
from app.modules.identity.models import User, WorkspaceMember
from app.modules.notifications.email import render_notification_email, send_notification_email
from app.modules.notifications.models import Notification
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker


def test_notification_email_rendering_and_dispatch() -> None:
    clear_email_outbox()
    subject, body = render_notification_email(
        "research_completed",
        title="Research completed: AI Agents",
        message="Report is ready.",
        action_url="/research",
        metadata={"report_id": "rep-123"},
    )
    assert "Research completed: AI Agents" in subject
    assert "/research" in body
    assert "report_id=rep-123" in body

    send_notification_email(
        to_email="creator@discoverx.ai",
        event_type="research_completed",
        title="Research completed: AI Agents",
        message="Report is ready.",
        action_url="/research",
        metadata={"report_id": "rep-123"},
    )
    outbox = get_email_outbox()
    assert len(outbox) == 1
    assert outbox[0].to_email == "creator@discoverx.ai"
    assert outbox[0].template == "research_completed"


def test_event_dispatcher_triggers_all_11_notification_events(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed = seeded_db
    clear_email_outbox()
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))

    for event_type in ALL_NOTIFICATION_EVENT_TYPES:
        assert len(event_dispatcher.handlers_for(event_type)) >= 1

    with session_factory() as db:
        user = db.scalar(select(User).where(User.id == user_id))
        assert user is not None
        assert db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws_id))

        # email_verification -> email only
        res_ver = trigger_email_verification(db, user_id=user_id, verification_token="tok-123")
        assert res_ver == []

        # script_completed -> in_app only
        res_script = trigger_script_completed(
            db, workspace_id=ws_id, user_id=user_id, script_id=uuid.uuid4(), title="Hook Script"
        )
        assert len(res_script) == 1

        # Remaining 9 -> both in_app and email
        trigger_welcome(db, user_id=user_id, workspace_id=ws_id, full_name=user.full_name)
        trigger_important_discovery(
            db,
            workspace_id=ws_id,
            discovery_id=uuid.uuid4(),
            title="New Model",
            importance_score=9.5,
        )
        trigger_research_completed(
            db, workspace_id=ws_id, user_id=user_id, report_id=uuid.uuid4(), topic="AI Agents"
        )
        trigger_video_completed(
            db, workspace_id=ws_id, user_id=user_id, video_job_id=uuid.uuid4(), title="Agent Demo"
        )
        trigger_publish_succeeded(
            db, workspace_id=ws_id, user_id=user_id, post_id=uuid.uuid4(), platform="youtube"
        )
        trigger_publish_failed(
            db,
            workspace_id=ws_id,
            user_id=user_id,
            post_id=uuid.uuid4(),
            platform="instagram",
            error="token expired",
        )
        trigger_scheduled_post_reminder(
            db,
            workspace_id=ws_id,
            user_id=user_id,
            post_id=uuid.uuid4(),
            platform="youtube",
            scheduled_for_iso=datetime.now(UTC).isoformat(),
            caption_preview="Scheduled post",
        )
        trigger_credit_warning(db, workspace_id=ws_id, credits_used=900, credits_limit=1000)
        trigger_subscription_changed(db, workspace_id=ws_id, plan_id="pro", status="active")
        db.commit()

        in_app_events = {
            row.event_type
            for row in db.scalars(select(Notification).where(Notification.user_id == user_id)).all()
        }
        for expected in (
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
        ):
            assert expected in in_app_events

        email_templates = {mail.template for mail in get_email_outbox()}
        assert "email_verification" in email_templates
        assert "script_completed" not in email_templates
        assert "welcome" in email_templates
        assert "publish_failed" in email_templates
        assert "credit_warning" in email_templates
