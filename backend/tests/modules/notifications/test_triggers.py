from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.events import (
    ALL_NOTIFICATION_EVENT_TYPES,
    trigger_credit_warning,
    trigger_email_verification,
    trigger_important_discovery,
    trigger_research_completed,
    trigger_script_completed,
    trigger_subscription_changed,
    trigger_welcome,
)
from app.modules.identity.email import clear_email_outbox, get_email_outbox
from app.modules.identity.models import Role, User, WorkspaceMember
from app.modules.identity.security import hash_password
from app.modules.notifications.models import Notification
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.videos.models import VideoJob
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker


def test_notification_api_endpoints_with_seeded_data(
    app_instance: FastAPI,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    owner_id = uuid.UUID(str(seed["owner_id"]))
    editor_id = uuid.UUID(str(seed["editor_id"]))

    with session_factory() as db:
        owner_notifs = trigger_script_completed(
            db,
            workspace_id=ws_id,
            user_id=owner_id,
            script_id=uuid.uuid4(),
            title="Hook Alpha",
        )
        owner_notifs_2 = trigger_research_completed(
            db,
            workspace_id=ws_id,
            user_id=owner_id,
            report_id=uuid.uuid4(),
            topic="Short-form AI",
        )
        editor_notifs = trigger_script_completed(
            db,
            workspace_id=ws_id,
            user_id=editor_id,
            script_id=uuid.uuid4(),
            title="Editor Hook",
        )
        db.commit()
        notif_1_id = str(owner_notifs[0].id)
        notif_2_id = str(owner_notifs_2[0].id)
        editor_notif_id = str(editor_notifs[0].id)

    with TestClient(app_instance) as client:
        # List all notifications
        resp = client.get("/api/v1/notifications?limit=20", headers=owner_auth_headers)
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["total"] == 2
        assert payload["unread_count"] == 2
        assert {item["id"] for item in payload["items"]} == {notif_1_id, notif_2_id}

        # List channel rules
        channels_resp = client.get("/api/v1/notifications/channels", headers=owner_auth_headers)
        assert channels_resp.status_code == 200
        rules = channels_resp.json()
        assert {rule["event_type"] for rule in rules} == set(ALL_NOTIFICATION_EVENT_TYPES)

        # Mark one notification as read
        mark_resp = client.post(
            f"/api/v1/notifications/{notif_1_id}/read",
            headers=owner_auth_headers,
        )
        assert mark_resp.status_code == 200
        assert mark_resp.json()["is_read"] is True
        assert mark_resp.json()["read_at"] is not None

        # Cannot mark another user's notification as read
        forbidden_resp = client.post(
            f"/api/v1/notifications/{editor_notif_id}/read",
            headers=owner_auth_headers,
        )
        assert forbidden_resp.status_code == 404

        # Filter unread_only=true returns only the remaining unread notification
        unread_resp = client.get(
            "/api/v1/notifications?unread_only=true",
            headers=owner_auth_headers,
        )
        assert unread_resp.status_code == 200
        unread_payload = unread_resp.json()
        assert unread_payload["unread_count"] == 1
        assert len(unread_payload["items"]) == 1
        assert unread_payload["items"][0]["id"] == notif_2_id

        # Mark all read clears remaining unread count
        mark_all_resp = client.post(
            "/api/v1/notifications/read-all",
            headers=owner_auth_headers,
        )
        assert mark_all_resp.status_code == 200
        assert mark_all_resp.json()["updated_count"] == 1

        final_resp = client.get("/api/v1/notifications", headers=owner_auth_headers)
        assert final_resp.status_code == 200
        assert final_resp.json()["unread_count"] == 0


def test_workspace_triggers_fan_out_to_active_members_only(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed = seeded_db
    clear_email_outbox()
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))

    with session_factory() as db:
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        assert editor_role is not None

        active_member = User(
            email="active-member@discoverx.ai",
            full_name="Active Member",
            hashed_password=hash_password("secret-123"),
            is_active=True,
        )
        suspended_member = User(
            email="suspended-member@discoverx.ai",
            full_name="Suspended Member",
            hashed_password=hash_password("secret-123"),
            is_active=True,
        )
        db.add_all([active_member, suspended_member])
        db.flush()

        db.add_all(
            [
                WorkspaceMember(
                    workspace_id=ws_id,
                    user_id=active_member.id,
                    role_id=editor_role.id,
                    status="active",
                ),
                WorkspaceMember(
                    workspace_id=ws_id,
                    user_id=suspended_member.id,
                    role_id=editor_role.id,
                    status="suspended",
                ),
            ]
        )
        db.commit()

        trigger_important_discovery(
            db,
            workspace_id=ws_id,
            discovery_id=uuid.uuid4(),
            title="Breakthrough Video Model",
            importance_score=9.8,
        )
        trigger_credit_warning(db, workspace_id=ws_id, credits_used=850, credits_limit=1000)
        trigger_subscription_changed(db, workspace_id=ws_id, plan_id="studio", status="active")
        db.commit()

        active_notifs = db.scalars(
            select(Notification).where(Notification.user_id == active_member.id)
        ).all()
        suspended_notifs = db.scalars(
            select(Notification).where(Notification.user_id == suspended_member.id)
        ).all()

        assert {n.event_type for n in active_notifs} == {
            "important_discovery",
            "credit_warning",
            "subscription_changed",
        }
        assert suspended_notifs == []

        outbox_recipients = {mail.to_email for mail in get_email_outbox()}
        assert "active-member@discoverx.ai" in outbox_recipients
        assert "suspended-member@discoverx.ai" not in outbox_recipients


def test_user_email_opt_out_respects_preferences_except_auth_events(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed = seeded_db
    clear_email_outbox()
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    owner_id = uuid.UUID(str(seed["owner_id"]))

    with session_factory() as db:
        owner = db.scalar(select(User).where(User.id == owner_id))
        assert owner is not None
        owner.preferences = {"email_notifications": False}
        db.commit()

        notifs = trigger_research_completed(
            db,
            workspace_id=ws_id,
            user_id=owner_id,
            report_id=uuid.uuid4(),
            topic="Opt-Out Check",
        )
        assert len(notifs) == 1
        assert notifs[0].email_dispatched is False

        trigger_email_verification(db, user_id=owner_id, verification_token="tok-optout")
        trigger_welcome(db, user_id=owner_id, workspace_id=ws_id, full_name=owner.full_name)
        db.commit()

        templates = [mail.template for mail in get_email_outbox()]
        assert "research_completed" not in templates
        assert "email_verification" in templates
        assert "welcome" in templates


def test_scheduled_post_reminder_trigger_and_endpoint_idempotency(
    app_instance: FastAPI,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    owner_id = uuid.UUID(str(seed["owner_id"]))

    with TestClient(app_instance) as client:
        proj_resp = client.post(
            "/api/v1/content/projects",
            headers=owner_auth_headers,
            json={"title": "Reminder Project", "topic": "Scheduled Posts"},
        )
        assert proj_resp.status_code == 201
        scr_resp = client.post(
            f"/api/v1/content/projects/{proj_resp.json()['id']}/scripts",
            headers=owner_auth_headers,
            json={},
        )
        assert scr_resp.status_code == 201
        vid_resp = client.post(
            "/api/v1/videos/generate",
            headers=owner_auth_headers,
            json={"script_id": scr_resp.json()["id"], "aspect_ratios": ["16:9"]},
        )
        assert vid_resp.status_code == 202
        video_job_id = uuid.UUID(vid_resp.json()["id"])

        with session_factory() as db:
            job = db.scalar(select(VideoJob).where(VideoJob.id == video_job_id))
            assert job is not None
            account = SocialAccount(
                workspace_id=ws_id,
                connected_by_user_id=owner_id,
                platform="youtube",
                external_account_id="yt-reminder-1",
                account_handle="@discoverx",
                display_name="DiscoverX YT",
                status="connected",
                granted_scopes=["youtube.upload"],
                official_api_name="YouTube Data API v3",
                supported_capabilities=["schedule"],
            )
            db.add(account)
            db.flush()

            now = datetime.now(UTC)
            due_post = SocialPost(
                workspace_id=ws_id,
                video_job_id=job.id,
                social_account_id=account.id,
                created_by_user_id=owner_id,
                platform="youtube",
                status="scheduled",
                approval_status="approved",
                scheduled_for=now + timedelta(minutes=25),
                prepared_caption="Upcoming AI launch breakdown",
            )
            later_post = SocialPost(
                workspace_id=ws_id,
                video_job_id=job.id,
                social_account_id=account.id,
                created_by_user_id=owner_id,
                platform="youtube",
                status="scheduled",
                approval_status="approved",
                scheduled_for=now + timedelta(hours=4),
                prepared_caption="Later post outside reminder window",
            )
            db.add_all([due_post, later_post])
            db.commit()

        first_check = client.post(
            "/api/v1/notifications/reminders/check?window_minutes=60",
            headers=owner_auth_headers,
        )
        assert first_check.status_code == 200
        assert first_check.json()["reminders_sent"] == 1

        # Second check should not emit duplicate reminders for the same post
        second_check = client.post(
            "/api/v1/notifications/reminders/check?window_minutes=60",
            headers=owner_auth_headers,
        )
        assert second_check.status_code == 200
        assert second_check.json()["reminders_sent"] == 0

        notifs_resp = client.get("/api/v1/notifications", headers=owner_auth_headers)
        assert notifs_resp.status_code == 200
        items = notifs_resp.json()["items"]
        reminder_items = [item for item in items if item["event_type"] == "scheduled_post_reminder"]
        assert len(reminder_items) == 1
        assert "Upcoming AI launch breakdown" in reminder_items[0]["message"]
