from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.agents.publishing import run_publishing_graph
from app.modules.content.models import ContentProject, Script
from app.modules.social.models import SocialAccount
from app.modules.videos.models import VideoJob
from sqlalchemy.orm import Session, sessionmaker


def _make_video_job(
    *,
    workspace_id: uuid.UUID,
    script_id: uuid.UUID,
    user_id: uuid.UUID,
    aspect_ratios: list[str] | None = None,
    duration: int = 45,
) -> VideoJob:
    ratios = aspect_ratios or ["16:9", "9:16"]
    return VideoJob(
        workspace_id=workspace_id,
        script_id=script_id,
        created_by_user_id=user_id,
        title="AI Agent Architecture Briefing",
        status="completed",
        validation_status="passed",
        aspect_ratios=ratios,
        total_duration_seconds=duration,
        scene_plan=[
            {
                "scene_number": 1,
                "title": "Hook",
                "narration": "How autonomous agents validate and publish content safely.",
                "duration_seconds": duration,
            }
        ],
        render_outputs=[
            {
                "aspect_ratio": ratio,
                "storage_key": f"renders/{workspace_id}/briefing-{ratio.replace(':', 'x')}.mp4",
                "format": "mp4",
            }
            for ratio in ratios
        ],
    )


def test_publishing_agent_graph_validates_and_prepares_with_approval_gate() -> None:
    ws_id = uuid.uuid4()
    user_id = uuid.uuid4()
    script_id = uuid.uuid4()
    video_job = _make_video_job(workspace_id=ws_id, script_id=script_id, user_id=user_id)

    for platform, scopes in (
        ("youtube", ["https://www.googleapis.com/auth/youtube.upload"]),
        ("instagram", ["instagram_basic", "instagram_content_publish"]),
        ("linkedin", ["r_liteprofile", "w_member_social"]),
    ):
        account = SocialAccount(
            workspace_id=ws_id,
            connected_by_user_id=user_id,
            platform=platform,
            external_account_id=f"{platform}:@discoverx",
            account_handle="@discoverx",
            display_name=f"DiscoverX {platform.title()}",
            status="connected",
            granted_scopes=scopes,
            official_api_name=f"{platform} API",
            supported_capabilities=[
                "video_upload",
                "thumbnail_upload",
                "captions_metadata",
                "scheduled_publish",
                "reels_publish",
                "cover_image",
                "captions_hashtags",
                "video_post",
                "article_caption",
            ],
        )
        state = run_publishing_graph(
            video_job=video_job,
            account=account,
            scheduled_for=datetime.now(UTC) + timedelta(hours=2),
            thumbnail_title="Agentic Publishing",
        )
        assert state["compatible"] is True
        assert state["failed_checks"] == []
        assert state["approval_status"] == "pending_approval"
        assert state["status"] == "pending_approval"
        assert state["requires_approval"] is True
        assert "AI Agent Architecture Briefing" in state["prepared_caption"]
        assert len(state["prepared_hashtags"]) >= 3
        assert state["prepared_thumbnail"]["title_overlay"] == "Agentic Publishing"

    # Incompatible aspect ratio and missing publish scope
    bad_video = _make_video_job(
        workspace_id=ws_id,
        script_id=script_id,
        user_id=user_id,
        aspect_ratios=["4:3"],
        duration=1200,
    )
    bad_account = SocialAccount(
        workspace_id=ws_id,
        connected_by_user_id=user_id,
        platform="linkedin",
        external_account_id="linkedin:@discoverx",
        account_handle="@discoverx",
        display_name="DiscoverX LinkedIn",
        status="connected",
        granted_scopes=["r_liteprofile"],
        official_api_name="LinkedIn Posts & Videos API",
        supported_capabilities=["video_post"],
    )
    bad_state = run_publishing_graph(video_job=bad_video, account=bad_account)
    assert bad_state["compatible"] is False
    assert "aspect_ratio_compatibility" in bad_state["failed_checks"]
    assert "duration_limit" in bad_state["failed_checks"]
    assert "account_permissions" in bad_state["failed_checks"]


@pytest.mark.anyio
async def test_publishing_api_schedule_approval_gate_publish_retry_status_and_history(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))

    with session_factory() as db:
        project = ContentProject(
            workspace_id=ws_id,
            created_by_user_id=user_id,
            title="Publishing API Project",
            topic="Publishing Agent E2E",
            audience="engineers",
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
            workspace_id=ws_id,
            content_project_id=project.id,
            created_by_user_id=user_id,
            title="Publishing API Script",
            language="en",
            hook="Hook line.",
            introduction="Intro line.",
            visual_instructions="Terminal demo",
            subtitle_text="Subtitles",
            conclusion="Conclusion line.",
            call_to_action="Subscribe now.",
            duration_seconds=45,
            approval_status="approved",
            scenes=[
                {
                    "scene_number": 1,
                    "title": "Hook",
                    "narration": "Hook line.",
                    "visual_instructions": "Terminal demo",
                    "duration_seconds": 45,
                }
            ],
        )
        db.add(script)
        db.flush()

        video_job = _make_video_job(
            workspace_id=ws_id,
            script_id=script.id,
            user_id=user_id,
        )
        db.add(video_job)
        db.commit()
        video_job_id = str(video_job.id)

    # Connect YouTube account via OAuth endpoint
    connect_resp = await async_client.post(
        "/api/v1/publishing/oauth/connect",
        headers=owner_auth_headers,
        json={
            "platform": "youtube",
            "account_handle": "@pub_api_yt",
            "display_name": "Pub API YouTube",
            "access_token": "pub-api-access-token-12345",
            "refresh_token": "pub-api-refresh-token-67890",
        },
    )
    assert connect_resp.status_code == 201
    account_id = connect_resp.json()["id"]

    # 1. Schedule post -> requires explicit approval
    schedule_resp = await async_client.post(
        "/api/v1/publishing/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": video_job_id,
            "social_account_id": account_id,
            "thumbnail_title": "Rejected Draft",
        },
    )
    assert schedule_resp.status_code == 201
    draft_post = schedule_resp.json()
    assert draft_post["status"] == "pending_approval"
    assert draft_post["approval_status"] == "pending_approval"
    assert draft_post["requires_approval"] is True

    # 2. Reject during approval gate -> cancelled
    reject_resp = await async_client.post(
        f"/api/v1/publishing/{draft_post['id']}/publish",
        headers=owner_auth_headers,
        json={"approved": False},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["approval_status"] == "rejected"
    assert reject_resp.json()["status"] == "cancelled"

    # 3. Schedule post with simulated publish failure, approve -> failed, then retry -> published
    fail_schedule_resp = await async_client.post(
        "/api/v1/publishing/schedule",
        headers=owner_auth_headers,
        json={
            "video_job_id": video_job_id,
            "social_account_id": account_id,
            "thumbnail_title": "Retryable Launch",
            "simulate_publish_failure": True,
        },
    )
    assert fail_schedule_resp.status_code == 201
    post_id = fail_schedule_resp.json()["id"]

    approve_fail_resp = await async_client.post(
        f"/api/v1/publishing/{post_id}/publish",
        headers=owner_auth_headers,
        json={"approved": True, "publish_immediately": True},
    )
    assert approve_fail_resp.status_code == 200
    failed_data = approve_fail_resp.json()
    assert failed_data["status"] == "failed"
    assert failed_data["retry_available"] is True
    assert failed_data["attempt_count"] == 1

    # 4. Check status endpoint
    status_resp = await async_client.get(
        f"/api/v1/publishing/{post_id}/status",
        headers=owner_auth_headers,
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "failed"
    assert status_resp.json()["retry_available"] is True

    # 5. Retry failed post -> succeeds
    retry_resp = await async_client.post(
        f"/api/v1/publishing/{post_id}/retry",
        headers=owner_auth_headers,
        json={"simulate_publish_failure": False},
    )
    assert retry_resp.status_code == 200
    retried_data = retry_resp.json()
    assert retried_data["status"] == "published"
    assert retried_data["attempt_count"] == 2
    assert retried_data["platform_post_id"] is not None
    assert retried_data["platform_post_url"] is not None

    # 6. Check history endpoint
    history_resp = await async_client.get(
        "/api/v1/publishing/history",
        headers=owner_auth_headers,
    )
    assert history_resp.status_code == 200
    history_ids = {item["id"] for item in history_resp.json()}
    assert post_id in history_ids
    assert draft_post["id"] in history_ids
