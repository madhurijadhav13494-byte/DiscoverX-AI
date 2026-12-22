from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.modules.billing.service import record_ai_usage
from app.modules.content.models import ContentProject
from app.modules.content.schemas import ScriptGenerateRequest
from app.modules.content.service import generate_script_for_project
from app.modules.identity.email import clear_email_outbox, get_email_outbox
from app.modules.identity.models import User, WorkspaceMember
from app.modules.notifications.models import Notification
from app.modules.notifications.service import (
    dispatch_due_scheduled_post_reminders,
    emit_notification,
)
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.videos.models import VideoJob
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker


@pytest.mark.anyio
async def test_notification_channels_and_list_read_lifecycle(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    db_session_factory, _ = seeded_db
    clear_email_outbox()

    # Channel rules endpoint lists all expected event types
    channels_res = await async_client.get(
        "/api/v1/notifications/channels",
        headers=owner_auth_headers,
    )
    assert channels_res.status_code == 200
    rules = {r["event_type"]: r["channel"] for r in channels_res.json()}
    for expected_event in (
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
    ):
        assert expected_event in rules

    # Trigger subscription_changed + credit_warning via real API & billing service
    checkout_res = await async_client.post(
        "/api/v1/billing/checkout",
        headers=owner_auth_headers,
        json={"plan_id": "creator", "billing_interval": "monthly", "payment_method_last4": "4242"},
    )
    assert checkout_res.status_code == 201

    ws_id = uuid.UUID(owner_auth_headers["X-Workspace-ID"])
    with db_session_factory() as db:
        owner_member = db.scalar(
            select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws_id)
        )
        assert owner_member is not None
        record_ai_usage(
            db,
            workspace_id=ws_id,
            user_id=owner_member.user_id,
            operation_type="video_generation_template",
            resource_id="vid-1",
            model_name="template-v1",
            input_tokens=0,
            output_tokens=0,
            credits_charged=850,
            estimated_cost_usd=1.25,
        )

    list_res = await async_client.get("/api/v1/notifications", headers=owner_auth_headers)
    assert list_res.status_code == 200
    body = list_res.json()
    assert body["unread_count"] >= 2
    event_types = {item["event_type"] for item in body["items"]}
    assert "subscription_changed" in event_types
    assert "credit_warning" in event_types

    outbox_templates = {email.template for email in get_email_outbox()}
    assert "subscription_changed" in outbox_templates
    assert "credit_warning" in outbox_templates

    # Mark single notification read
    first_id = body["items"][0]["id"]
    read_res = await async_client.post(
        f"/api/v1/notifications/{first_id}/read",
        headers=owner_auth_headers,
    )
    assert read_res.status_code == 200
    assert read_res.json()["is_read"] is True

    # Mark all remaining notifications read
    read_all_res = await async_client.post(
        "/api/v1/notifications/read-all",
        headers=owner_auth_headers,
    )
    assert read_all_res.status_code == 200
    assert read_all_res.json()["updated_count"] >= 1

    unread_res = await async_client.get(
        "/api/v1/notifications?unread_only=true",
        headers=owner_auth_headers,
    )
    assert unread_res.status_code == 200
    assert unread_res.json()["unread_count"] == 0
    assert unread_res.json()["items"] == []


@pytest.mark.anyio
async def test_domain_events_and_scheduled_post_reminders(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    db_session_factory, _ = seeded_db
    clear_email_outbox()
    ws_id = uuid.UUID(owner_auth_headers["X-Workspace-ID"])

    with db_session_factory() as db:
        member = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws_id))
        assert member is not None
        user_id = member.user_id

        # 1. Script completed (in_app only)
        project = ContentProject(
            workspace_id=ws_id,
            created_by_user_id=user_id,
            title="AI Agent Launch",
            topic="AI Agents in Production",
            platform="youtube",
            status="draft",
        )
        db.add(project)
        db.commit()
        db.refresh(project)

        script_res = generate_script_for_project(
            db,
            workspace_id=ws_id,
            user_id=user_id,
            project_id=project.id,
            payload=ScriptGenerateRequest(
                tone="engaging",
                language="en",
                target_duration_seconds=60,
            ),
        )

        # 2. Scheduled post reminder via worker/API helper
        account = SocialAccount(
            workspace_id=ws_id,
            connected_by_user_id=user_id,
            platform="linkedin",
            external_account_id="li-acc-1",
            account_handle="discoverx-li",
            display_name="DiscoverX LinkedIn",
            official_api_name="LinkedIn Marketing API",
            access_token_encrypted="tok",
            status="connected",
        )
        db.add(account)
        db.flush()

        video_job = VideoJob(
            workspace_id=ws_id,
            script_id=script_res.id,
            content_project_id=project.id,
            created_by_user_id=user_id,
            title="Launch Video",
            status="completed",
            render_provider="template",
        )
        db.add(video_job)
        db.flush()

        post = SocialPost(
            workspace_id=ws_id,
            video_job_id=video_job.id,
            social_account_id=account.id,
            created_by_user_id=user_id,
            platform="linkedin",
            prepared_caption="Launching our new AI workflow engine today!",
            status="scheduled",
            approval_status="approved",
            scheduled_for=datetime.now(UTC) + timedelta(minutes=25),
        )
        db.add(post)
        db.commit()

        sent_count = dispatch_due_scheduled_post_reminders(db, workspace_id=ws_id)
        assert sent_count == 1
        # Idempotent: calling again does not duplicate reminder
        assert dispatch_due_scheduled_post_reminders(db, workspace_id=ws_id) == 0

        # 3. Important discovery & publish/research/video events respect email_notifications=False
        user = db.scalar(select(User).where(User.id == user_id))
        assert user is not None
        user.preferences = {"email_notifications": False}
        db.commit()

        clear_email_outbox()
        emit_notification(
            db,
            event_type="important_discovery",
            title="Breakthrough model release",
            message="High-importance AI discovery",
            workspace_id=ws_id,
            action_url="/discover",
            commit=True,
        )
        assert len(get_email_outbox()) == 0
        notif = db.scalar(
            select(Notification).where(
                Notification.user_id == user_id,
                Notification.event_type == "important_discovery",
            )
        )
        assert notif is not None
        assert notif.email_dispatched is False

    # Verify via API endpoint
    reminders_res = await async_client.post(
        "/api/v1/notifications/reminders/check",
        headers=owner_auth_headers,
    )
    assert reminders_res.status_code == 200
    assert reminders_res.json()["reminders_sent"] == 0

    list_res = await async_client.get("/api/v1/notifications", headers=owner_auth_headers)
    assert list_res.status_code == 200
    event_types = {item["event_type"] for item in list_res.json()["items"]}
    assert "script_completed" in event_types
    assert "scheduled_post_reminder" in event_types
    assert "important_discovery" in event_types
