from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.core.config import Settings
from app.modules.content.models import ContentProject, Script
from app.modules.social.crypto import encrypt_token
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.videos.models import VideoJob
from sqlalchemy.orm import Session, sessionmaker


def _seed_calendar_fixtures(
    session_factory: sessionmaker[Session],
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    settings: Settings,
) -> dict[str, uuid.UUID]:
    now = datetime.now(UTC)
    with session_factory() as db:
        project = ContentProject(
            workspace_id=workspace_id,
            created_by_user_id=user_id,
            title="Calendar Test Project",
            topic="Calendar Scheduling & Rescheduling",
            audience="creators",
            language="en",
            tone="educational",
            video_format="short",
            duration_seconds=45,
            platform="youtube",
            content_category="tech",
            status="draft",
        )
        db.add(project)
        db.flush()

        script = Script(
            workspace_id=workspace_id,
            content_project_id=project.id,
            created_by_user_id=user_id,
            title="Calendar Script",
            language="en",
            hook="Hook line.",
            introduction="Intro line.",
            visual_instructions="Demo",
            subtitle_text="Subtitles",
            conclusion="Outro line.",
            call_to_action="Subscribe.",
            duration_seconds=45,
            approval_status="approved",
            scenes=[
                {
                    "scene_number": 1,
                    "title": "Hook",
                    "narration": "Hook line.",
                    "visual_instructions": "Demo",
                    "duration_seconds": 45,
                }
            ],
        )
        db.add(script)
        db.flush()

        video_job = VideoJob(
            workspace_id=workspace_id,
            script_id=script.id,
            created_by_user_id=user_id,
            title="Calendar Video Asset",
            status="completed",
            validation_status="passed",
            aspect_ratios=["16:9", "9:16"],
            total_duration_seconds=45,
            scene_plan=[
                {
                    "scene_number": 1,
                    "title": "Hook",
                    "narration": "Hook line.",
                    "duration_seconds": 45,
                }
            ],
            render_outputs=[
                {
                    "aspect_ratio": "16:9",
                    "storage_key": f"renders/{workspace_id}/cal-16x9.mp4",
                    "format": "mp4",
                },
                {
                    "aspect_ratio": "9:16",
                    "storage_key": f"renders/{workspace_id}/cal-9x16.mp4",
                    "format": "mp4",
                },
            ],
        )
        db.add(video_job)
        db.flush()

        yt_account = SocialAccount(
            workspace_id=workspace_id,
            connected_by_user_id=user_id,
            platform="youtube",
            external_account_id="youtube:@caltest",
            account_handle="@caltest",
            display_name="Calendar YouTube",
            status="connected",
            granted_scopes=["https://www.googleapis.com/auth/youtube.upload"],
            official_api_name="YouTube Data API v3",
            supported_capabilities=["video_upload", "scheduled_publish"],
            access_token_encrypted=encrypt_token("yt-token-cal", settings),
        )
        li_account = SocialAccount(
            workspace_id=workspace_id,
            connected_by_user_id=user_id,
            platform="linkedin",
            external_account_id="linkedin:@caltest",
            account_handle="@caltest",
            display_name="Calendar LinkedIn",
            status="connected",
            granted_scopes=["r_liteprofile", "w_member_social"],
            official_api_name="LinkedIn Posts & Videos API",
            supported_capabilities=["video_post", "article_caption"],
            access_token_encrypted=encrypt_token("li-token-cal", settings),
        )
        db.add_all([yt_account, li_account])
        db.flush()

        failed_post = SocialPost(
            workspace_id=workspace_id,
            video_job_id=video_job.id,
            social_account_id=li_account.id,
            platform="linkedin",
            status="failed",
            approval_status="approved",
            scheduled_for=now + timedelta(hours=3),
            prepared_caption="LinkedIn failed publish test",
            prepared_hashtags=["#ai", "#automation"],
            prepared_thumbnail={"title_overlay": "Calendar Video"},
            compatibility_report={"compatible": True, "failed_checks": []},
            capabilities_used=["video_post"],
            attempt_count=1,
            error_message="Upstream rate limit exceeded",
            platform_response={"http_status": 429, "retry_after_seconds": 60},
        )
        published_post = SocialPost(
            workspace_id=workspace_id,
            video_job_id=video_job.id,
            social_account_id=yt_account.id,
            platform="youtube",
            status="published",
            approval_status="approved",
            scheduled_for=now - timedelta(days=2),
            published_at=now - timedelta(days=2),
            prepared_caption="Already published video",
            prepared_hashtags=["#ai"],
            prepared_thumbnail={},
            compatibility_report={"compatible": True, "failed_checks": []},
            capabilities_used=["video_upload"],
            attempt_count=1,
            platform_post_id="yt-pub-123",
        )
        db.add_all([failed_post, published_post])
        db.commit()

        return {
            "video_job_id": video_job.id,
            "yt_account_id": yt_account.id,
            "li_account_id": li_account.id,
            "failed_post_id": failed_post.id,
            "published_post_id": published_post.id,
        }


@pytest.mark.anyio
async def test_calendar_schedule_filter_reschedule_failure_details_and_retry(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))
    fixtures = _seed_calendar_fixtures(
        session_factory,
        workspace_id=ws_id,
        user_id=user_id,
        settings=test_settings,
    )

    initial_schedule = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
    sched_res = await async_client.post(
        "/api/v1/publishing/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": str(fixtures["video_job_id"]),
            "social_account_id": str(fixtures["yt_account_id"]),
            "scheduled_for": initial_schedule.isoformat(),
            "thumbnail_title": "Scheduled Launch",
        },
    )
    assert sched_res.status_code == 201, sched_res.text
    scheduled_post_id = sched_res.json()["id"]
    assert sched_res.json()["status"] == "pending_approval"

    # Filter calendar by platform & status ("draft" maps to pending_approval)
    yt_drafts = await async_client.get(
        "/api/v1/publishing/calendar",
        params={"platform": "youtube", "status": "draft"},
        headers=owner_auth_headers,
    )
    assert yt_drafts.status_code == 200
    assert any(item["id"] == scheduled_post_id for item in yt_drafts.json())
    assert all(item["platform"] == "youtube" for item in yt_drafts.json())

    # Summary endpoint reports counts by status and platform
    summary_res = await async_client.get(
        "/api/v1/publishing/calendar/summary",
        headers=owner_auth_headers,
    )
    assert summary_res.status_code == 200
    summary = summary_res.json()
    assert summary["total"] >= 3
    assert summary["failed_count"] >= 1
    assert summary["by_platform"]["youtube"] >= 2
    assert summary["by_platform"]["linkedin"] >= 1

    # Reschedule the pending post via calendar endpoint
    new_schedule = (datetime.now(UTC) + timedelta(days=4)).replace(microsecond=0)
    resched_res = await async_client.patch(
        f"/api/v1/publishing/calendar/{scheduled_post_id}/reschedule",
        headers=owner_auth_headers,
        json={"scheduled_for": new_schedule.isoformat()},
    )
    assert resched_res.status_code == 200, resched_res.text
    assert resched_res.json()["scheduled_for"].startswith(new_schedule.date().isoformat())

    # Date range filter includes rescheduled post
    window_res = await async_client.get(
        "/api/v1/publishing/calendar",
        params={
            "start_at": (new_schedule - timedelta(hours=1)).isoformat(),
            "end_at": (new_schedule + timedelta(hours=1)).isoformat(),
        },
        headers=owner_auth_headers,
    )
    assert window_res.status_code == 200
    assert any(item["id"] == scheduled_post_id for item in window_res.json())

    # Cannot reschedule an already published post
    bad_resched = await async_client.patch(
        f"/api/v1/publishing/calendar/{fixtures['published_post_id']}/reschedule",
        headers=owner_auth_headers,
        json={"scheduled_for": new_schedule.isoformat()},
    )
    assert bad_resched.status_code == 409

    # Failed-job details endpoint exposes error_message, attempt_count, retry_available
    fail_details = await async_client.get(
        f"/api/v1/publishing/calendar/{fixtures['failed_post_id']}/failure",
        headers=owner_auth_headers,
    )
    assert fail_details.status_code == 200
    detail_body = fail_details.json()
    assert detail_body["status"] == "failed"
    assert detail_body["error_message"] == "Upstream rate limit exceeded"
    assert detail_body["attempt_count"] == 1
    assert detail_body["retry_available"] is True
    assert detail_body["platform_response"]["http_status"] == 429

    # Retry failed post via calendar endpoint
    retry_res = await async_client.post(
        f"/api/v1/publishing/calendar/{fixtures['failed_post_id']}/retry",
        headers=owner_auth_headers,
        json={},
    )
    assert retry_res.status_code == 200, retry_res.text
    assert retry_res.json()["status"] == "published"
    assert retry_res.json()["attempt_count"] == 2
