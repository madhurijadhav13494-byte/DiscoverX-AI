from __future__ import annotations

import uuid

import httpx
import pytest
from app.core.config import Settings
from app.modules.social.crypto import decrypt_token
from app.modules.social.models import SocialAccount
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker


async def _seed_completed_video(
    async_client: httpx.AsyncClient,
    headers: dict[str, str],
    aspect_ratios: list[str] | None = None,
) -> str:
    proj_resp = await async_client.post(
        "/api/v1/content/projects",
        headers=headers,
        json={
            "title": "Social Launch Video",
            "topic": "AI Publishing Automation",
            "audience": "creators",
            "language": "en",
            "tone": "engaging",
            "video_format": "explainer",
            "duration_seconds": 60,
            "platform": "youtube",
            "content_category": "tech_review",
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    script_resp = await async_client.post(
        f"/api/v1/content/projects/{project_id}/scripts",
        headers=headers,
        json={},
    )
    assert script_resp.status_code == 201
    script_id = str(script_resp.json()["id"])

    gen_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=headers,
        json={
            "script_id": script_id,
            "aspect_ratios": aspect_ratios or ["16:9", "9:16", "1:1"],
            "branding": {
                "brand_name": "DiscoverX Studio",
                "include_subtitles": True,
                "include_background_audio": True,
            },
        },
    )
    assert gen_resp.status_code == 202
    job_id = str(gen_resp.json()["id"])

    status_resp = await async_client.get(
        f"/api/v1/videos/{job_id}/status",
        headers=headers,
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "completed"
    assert status_resp.json()["validation_status"] == "passed"
    return job_id


@pytest.mark.anyio
async def test_social_account_connect_encryption_refresh_and_no_secret_leak(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    test_settings: Settings,
) -> None:
    session_factory, _ = seeded_db
    raw_access = "ya29.super-secret-youtube-access-token"
    raw_refresh = "1//super-secret-youtube-refresh-token"
    raw_client_secret = "GOCSPX-super-secret-client-secret"

    connect_resp = await async_client.post(
        "/api/v1/social/accounts/connect",
        headers=owner_auth_headers,
        json={
            "platform": "youtube",
            "account_handle": "@discoverx_channel",
            "display_name": "DiscoverX Official",
            "access_token": raw_access,
            "refresh_token": raw_refresh,
            "client_secret": raw_client_secret,
            "token_expires_in_seconds": 3600,
        },
    )
    assert connect_resp.status_code == 201
    connect_text = connect_resp.text
    assert raw_access not in connect_text
    assert raw_refresh not in connect_text
    assert raw_client_secret not in connect_text

    data = connect_resp.json()
    account_id = uuid.UUID(data["id"])
    assert data["platform"] == "youtube"
    assert data["official_api_name"] == "YouTube Data API v3"
    assert data["has_access_token"] is True
    assert data["has_refresh_token"] is True
    assert "video_upload" in data["supported_capabilities"]

    # Verify DB stores encrypted tokens, not plaintext
    with session_factory() as db:
        account_row = db.scalar(select(SocialAccount).where(SocialAccount.id == account_id))
        assert account_row is not None
        assert account_row.access_token_encrypted is not None
        assert account_row.access_token_encrypted != raw_access
        assert account_row.refresh_token_encrypted is not None
        assert account_row.refresh_token_encrypted != raw_refresh
        assert decrypt_token(account_row.access_token_encrypted, test_settings) == raw_access

    # List accounts also never returns secrets
    list_resp = await async_client.get("/api/v1/social/accounts", headers=owner_auth_headers)
    assert list_resp.status_code == 200
    assert raw_access not in list_resp.text
    assert raw_refresh not in list_resp.text
    assert len(list_resp.json()) >= 1

    # Refresh token rotates encrypted access token
    refresh_resp = await async_client.post(
        f"/api/v1/social/accounts/{account_id}/refresh",
        headers=owner_auth_headers,
    )
    assert refresh_resp.status_code == 200
    assert raw_access not in refresh_resp.text
    with session_factory() as db:
        refreshed_row = db.scalar(select(SocialAccount).where(SocialAccount.id == account_id))
        assert refreshed_row is not None
        assert refreshed_row.access_token_encrypted is not None
        assert decrypt_token(refreshed_row.access_token_encrypted, test_settings) != raw_access


@pytest.mark.anyio
async def test_disconnect_social_account_wipes_tokens_and_stops_scheduled_posts(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, _ = seeded_db
    video_job_id = await _seed_completed_video(async_client, owner_auth_headers)

    connect_resp = await async_client.post(
        "/api/v1/social/accounts/connect",
        headers=owner_auth_headers,
        json={
            "platform": "instagram",
            "account_handle": "@discoverx.ig",
            "display_name": "DiscoverX Reels",
            "access_token": "ig_access_token_secret_12345",
            "refresh_token": "ig_refresh_token_secret_12345",
        },
    )
    assert connect_resp.status_code == 201
    account_id = connect_resp.json()["id"]

    # Schedule a post awaiting approval
    sched_resp = await async_client.post(
        "/api/v1/posts/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": video_job_id,
            "social_account_id": account_id,
        },
    )
    assert sched_resp.status_code == 201
    post_id = sched_resp.json()["id"]
    assert sched_resp.json()["status"] == "pending_approval"

    # Disconnect account
    del_resp = await async_client.delete(
        f"/api/v1/social/accounts/{account_id}",
        headers=owner_auth_headers,
    )
    assert del_resp.status_code == 200
    del_data = del_resp.json()
    assert del_data["status"] == "disconnected"
    assert del_data["tokens_removed"] is True
    assert del_data["stopped_post_count"] == 1

    # Tokens wiped in DB
    with session_factory() as db:
        account_row = db.scalar(
            select(SocialAccount).where(SocialAccount.id == uuid.UUID(account_id))
        )
        assert account_row is not None
        assert account_row.access_token_encrypted is None
        assert account_row.refresh_token_encrypted is None

    # Scheduled post is cancelled/stopped
    post_status = await async_client.get(
        f"/api/v1/posts/{post_id}/status",
        headers=owner_auth_headers,
    )
    assert post_status.status_code == 200
    assert post_status.json()["status"] == "cancelled"


@pytest.mark.anyio
async def test_publishing_agent_preparation_approval_gate_and_compatibility_checks(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    video_job_id = await _seed_completed_video(
        async_client, owner_auth_headers, aspect_ratios=["16:9"]
    )

    # Connect LinkedIn with valid scopes
    li_resp = await async_client.post(
        "/api/v1/social/accounts/connect",
        headers=owner_auth_headers,
        json={
            "platform": "linkedin",
            "account_handle": "discoverx-company",
            "display_name": "DiscoverX LinkedIn",
            "access_token": "li_access_token_secret_98765",
            "refresh_token": "li_refresh_token_secret_98765",
        },
    )
    assert li_resp.status_code == 201
    li_id = li_resp.json()["id"]

    # Connect Instagram (requires 9:16 or 1:1, so 16:9-only video should fail compatibility)
    ig_resp = await async_client.post(
        "/api/v1/social/accounts/connect",
        headers=owner_auth_headers,
        json={
            "platform": "instagram",
            "account_handle": "@discoverx.reels",
            "display_name": "DiscoverX IG",
            "access_token": "ig_access_token_secret_98765",
        },
    )
    assert ig_resp.status_code == 201
    ig_id = ig_resp.json()["id"]

    incompat_resp = await async_client.post(
        "/api/v1/posts/schedule",
        headers=owner_auth_headers,
        json={"video_job_id": video_job_id, "social_account_id": ig_id},
    )
    assert incompat_resp.status_code == 422

    # Schedule for LinkedIn -> prepared, requires explicit approval
    sched_resp = await async_client.post(
        "/api/v1/posts/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": video_job_id,
            "social_account_id": li_id,
            "thumbnail_title": "AI Automation Launch",
        },
    )
    assert sched_resp.status_code == 201
    post_data = sched_resp.json()
    post_id = post_data["id"]
    assert post_data["status"] == "pending_approval"
    assert post_data["approval_status"] == "pending_approval"
    assert post_data["requires_approval"] is True
    assert post_data["compatibility_report"]["compatible"] is True
    assert post_data["prepared_thumbnail"]["title_overlay"] == "AI Automation Launch"
    assert len(post_data["prepared_hashtags"]) >= 1
    assert "video_post" in post_data["capabilities_used"]

    # Explicit user approval and publish
    pub_resp = await async_client.post(
        f"/api/v1/posts/{post_id}/publish",
        headers=owner_auth_headers,
        json={"approved": True},
    )
    assert pub_resp.status_code == 200
    pub_data = pub_resp.json()
    assert pub_data["status"] == "published"
    assert pub_data["approval_status"] == "approved"
    assert pub_data["platform_post_id"] is not None
    assert "linkedin.com" in (pub_data["platform_post_url"] or "")
    assert pub_data["platform_response"]["http_status"] == 201


@pytest.mark.anyio
async def test_failed_publish_history_status_and_retry_recovery(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    video_job_id = await _seed_completed_video(async_client, owner_auth_headers)

    yt_resp = await async_client.post(
        "/api/v1/social/accounts/connect",
        headers=owner_auth_headers,
        json={
            "platform": "youtube",
            "account_handle": "@discoverx_yt",
            "display_name": "DiscoverX YouTube",
            "access_token": "yt_access_token_secret_55555",
            "refresh_token": "yt_refresh_token_secret_55555",
        },
    )
    assert yt_resp.status_code == 201
    yt_id = yt_resp.json()["id"]

    # Schedule with simulated platform failure
    sched_resp = await async_client.post(
        "/api/v1/posts/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": video_job_id,
            "social_account_id": yt_id,
            "simulate_publish_failure": True,
        },
    )
    assert sched_resp.status_code == 201
    post_id = sched_resp.json()["id"]

    # Approve and attempt publish -> fails with 503 platform response
    pub_resp = await async_client.post(
        f"/api/v1/posts/{post_id}/publish",
        headers=owner_auth_headers,
        json={"approved": True},
    )
    assert pub_resp.status_code == 200
    failed_data = pub_resp.json()
    assert failed_data["status"] == "failed"
    assert failed_data["retry_available"] is True
    assert failed_data["attempt_count"] == 1
    assert failed_data["platform_response"]["http_status"] == 503

    # History and status endpoints show platform response and retry option
    history_resp = await async_client.get("/api/v1/posts/history", headers=owner_auth_headers)
    assert history_resp.status_code == 200
    history_items = history_resp.json()
    assert any(item["id"] == post_id and item["retry_available"] is True for item in history_items)

    status_resp = await async_client.get(
        f"/api/v1/posts/{post_id}/status", headers=owner_auth_headers
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "failed"
    assert status_resp.json()["retry_available"] is True
    assert status_resp.json()["platform_response"]["error_code"] == "UPSTREAM_MEDIA_TIMEOUT"

    # Retry succeeds
    retry_resp = await async_client.post(
        f"/api/v1/posts/{post_id}/retry",
        headers=owner_auth_headers,
        json={"simulate_publish_failure": False},
    )
    assert retry_resp.status_code == 200
    retried_data = retry_resp.json()
    assert retried_data["status"] == "published"
    assert retried_data["attempt_count"] == 2
    assert retried_data["retry_available"] is False
    assert retried_data["platform_response"]["http_status"] == 201


@pytest.mark.anyio
async def test_content_calendar_filters_reschedule_and_failure_retry(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    video_job_id = await _seed_completed_video(async_client, owner_auth_headers)

    yt_resp = await async_client.post(
        "/api/v1/social/accounts/connect",
        headers=owner_auth_headers,
        json={
            "platform": "youtube",
            "account_handle": "@cal_yt",
            "display_name": "Calendar YouTube",
            "access_token": "yt-cal-access-token-123",
        },
    )
    assert yt_resp.status_code == 201
    yt_id = yt_resp.json()["id"]

    li_resp = await async_client.post(
        "/api/v1/social/accounts/connect",
        headers=owner_auth_headers,
        json={
            "platform": "linkedin",
            "account_handle": "cal-linkedin",
            "display_name": "Calendar LinkedIn",
            "access_token": "li-cal-access-token-123",
        },
    )
    assert li_resp.status_code == 201
    li_id = li_resp.json()["id"]

    # 1) Draft post (pending_approval) on YouTube
    draft_resp = await async_client.post(
        "/api/v1/posts/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": video_job_id,
            "social_account_id": yt_id,
            "scheduled_for": "2026-12-22T10:00:00Z",
            "caption_override": "Draft YouTube post",
        },
    )
    assert draft_resp.status_code == 201
    draft_id = draft_resp.json()["id"]

    # 2) Scheduled post (approved, publish_immediately=False) on LinkedIn
    sched_create = await async_client.post(
        "/api/v1/posts/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": video_job_id,
            "social_account_id": li_id,
            "scheduled_for": "2026-12-23T14:00:00Z",
            "caption_override": "Scheduled LinkedIn post",
        },
    )
    assert sched_create.status_code == 201
    sched_id = sched_create.json()["id"]

    sched_approve = await async_client.post(
        f"/api/v1/posts/{sched_id}/publish",
        headers=owner_auth_headers,
        json={"approved": True, "publish_immediately": False},
    )
    assert sched_approve.status_code == 200
    assert sched_approve.json()["status"] == "scheduled"

    # 3) Published post on YouTube
    pub_create = await async_client.post(
        "/api/v1/posts/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": video_job_id,
            "social_account_id": yt_id,
            "scheduled_for": "2026-12-21T09:00:00Z",
            "caption_override": "Published YouTube post",
        },
    )
    assert pub_create.status_code == 201
    pub_id = pub_create.json()["id"]
    pub_exec = await async_client.post(
        f"/api/v1/posts/{pub_id}/publish",
        headers=owner_auth_headers,
        json={"approved": True},
    )
    assert pub_exec.status_code == 200
    assert pub_exec.json()["status"] == "published"

    # 4) Failed post on LinkedIn
    fail_create = await async_client.post(
        "/api/v1/posts/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": video_job_id,
            "social_account_id": li_id,
            "scheduled_for": "2026-12-24T16:00:00Z",
            "caption_override": "Failed LinkedIn post",
            "simulate_publish_failure": True,
        },
    )
    assert fail_create.status_code == 201
    fail_id = fail_create.json()["id"]
    fail_exec = await async_client.post(
        f"/api/v1/posts/{fail_id}/publish",
        headers=owner_auth_headers,
        json={"approved": True},
    )
    assert fail_exec.status_code == 200
    assert fail_exec.json()["status"] == "failed"

    # Calendar endpoint returns all 4 and supports status (including draft alias) & platform filters
    cal_all = await async_client.get("/api/v1/posts/calendar", headers=owner_auth_headers)
    assert cal_all.status_code == 200
    assert len(cal_all.json()) == 4

    cal_draft = await async_client.get(
        "/api/v1/posts/calendar?status=draft", headers=owner_auth_headers
    )
    assert cal_draft.status_code == 200
    assert [item["id"] for item in cal_draft.json()] == [draft_id]

    cal_scheduled_li = await async_client.get(
        "/api/v1/posts/calendar?status=scheduled&platform=linkedin",
        headers=owner_auth_headers,
    )
    assert cal_scheduled_li.status_code == 200
    assert [item["id"] for item in cal_scheduled_li.json()] == [sched_id]

    cal_range = await async_client.get(
        "/api/v1/posts/calendar?start_at=2026-12-22T00:00:00Z&end_at=2026-12-23T23:59:59Z",
        headers=owner_auth_headers,
    )
    assert cal_range.status_code == 200
    assert {item["id"] for item in cal_range.json()} == {draft_id, sched_id}

    # Reschedule the scheduled post
    resched_resp = await async_client.patch(
        f"/api/v1/posts/{sched_id}/reschedule",
        headers=owner_auth_headers,
        json={"scheduled_for": "2026-12-26T18:30:00Z"},
    )
    assert resched_resp.status_code == 200
    assert resched_resp.json()["status"] == "scheduled"
    assert resched_resp.json()["scheduled_for"].startswith("2026-12-26T18:30:00")

    # Rescheduling an already-published post is rejected with 409
    bad_resched = await async_client.patch(
        f"/api/v1/posts/{pub_id}/reschedule",
        headers=owner_auth_headers,
        json={"scheduled_for": "2026-12-27T12:00:00Z"},
    )
    assert bad_resched.status_code == 409

    # Retry failed post from calendar
    retry_resp = await async_client.post(
        f"/api/v1/posts/{fail_id}/retry",
        headers=owner_auth_headers,
        json={"simulate_publish_failure": False},
    )
    assert retry_resp.status_code == 200
    assert retry_resp.json()["status"] == "published"
