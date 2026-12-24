from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.modules.analytics import api as analytics_api
from app.modules.content.models import ContentProject, Script
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.videos.models import VideoJob
from sqlalchemy.orm import Session, sessionmaker


def _seed_published_posts(
    session_factory: sessionmaker[Session],
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> dict[str, uuid.UUID]:
    now = datetime.now(UTC)
    with session_factory() as db:
        yt_project = ContentProject(
            workspace_id=workspace_id,
            created_by_user_id=user_id,
            title="AI Agents Deep Dive",
            topic="AI Agents",
            audience="developers",
            language="en",
            tone="analytical",
            video_format="explainer",
            duration_seconds=90,
            platform="youtube",
            content_category="tech",
            status="draft",
        )
        ig_project = ContentProject(
            workspace_id=workspace_id,
            created_by_user_id=user_id,
            title="Quick Hooks Guide",
            topic="Short-form Hooks",
            audience="creators",
            language="en",
            tone="engaging",
            video_format="short",
            duration_seconds=30,
            platform="instagram",
            content_category="creator_tips",
            status="draft",
        )
        db.add_all([yt_project, ig_project])
        db.flush()

        yt_script = Script(
            workspace_id=workspace_id,
            content_project_id=yt_project.id,
            created_by_user_id=user_id,
            title="AI Agents Script",
            language="en",
            hook="Hook",
            introduction="Intro",
            visual_instructions="Demo",
            subtitle_text="Subs",
            conclusion="Outro",
            call_to_action="CTA",
            duration_seconds=90,
            approval_status="approved",
            scenes=[],
        )
        ig_script = Script(
            workspace_id=workspace_id,
            content_project_id=ig_project.id,
            created_by_user_id=user_id,
            title="Hooks Script",
            language="en",
            hook="Hook",
            introduction="Intro",
            visual_instructions="Demo",
            subtitle_text="Subs",
            conclusion="Outro",
            call_to_action="CTA",
            duration_seconds=30,
            approval_status="approved",
            scenes=[],
        )
        db.add_all([yt_script, ig_script])
        db.flush()

        yt_video = VideoJob(
            workspace_id=workspace_id,
            script_id=yt_script.id,
            created_by_user_id=user_id,
            title="AI Agents Video",
            status="completed",
            validation_status="passed",
            aspect_ratios=["16:9"],
            total_duration_seconds=90,
            scene_plan=[],
            render_outputs=[],
        )
        ig_video = VideoJob(
            workspace_id=workspace_id,
            script_id=ig_script.id,
            created_by_user_id=user_id,
            title="Hooks Video",
            status="completed",
            validation_status="passed",
            aspect_ratios=["9:16"],
            total_duration_seconds=30,
            scene_plan=[],
            render_outputs=[],
        )
        db.add_all([yt_video, ig_video])
        db.flush()

        yt_acc = SocialAccount(
            workspace_id=workspace_id,
            connected_by_user_id=user_id,
            platform="youtube",
            external_account_id="yt:@real",
            account_handle="@real_yt",
            display_name="Real YouTube",
            status="connected",
            granted_scopes=["https://www.googleapis.com/auth/youtube.readonly"],
            official_api_name="YouTube Data API v3",
            supported_capabilities=["video_upload", "analytics"],
        )
        ig_acc = SocialAccount(
            workspace_id=workspace_id,
            connected_by_user_id=user_id,
            platform="instagram",
            external_account_id="ig:@real",
            account_handle="@real_ig",
            display_name="Real Instagram",
            status="connected",
            granted_scopes=["instagram_basic"],
            official_api_name="Instagram Graph API",
            supported_capabilities=["reels_upload"],
        )
        db.add_all([yt_acc, ig_acc])
        db.flush()

        yt_post = SocialPost(
            workspace_id=workspace_id,
            video_job_id=yt_video.id,
            social_account_id=yt_acc.id,
            platform="youtube",
            status="published",
            approval_status="approved",
            published_at=now - timedelta(days=12),
            prepared_caption="AI Agents post",
            prepared_hashtags=["#ai"],
            prepared_thumbnail={},
            compatibility_report={"compatible": True, "failed_checks": []},
            capabilities_used=["video_upload"],
            attempt_count=1,
            platform_post_id="yt-real-1",
        )
        ig_post = SocialPost(
            workspace_id=workspace_id,
            video_job_id=ig_video.id,
            social_account_id=ig_acc.id,
            platform="instagram",
            status="published",
            approval_status="approved",
            published_at=now - timedelta(days=1),
            prepared_caption="Hooks post",
            prepared_hashtags=["#hooks"],
            prepared_thumbnail={},
            compatibility_report={"compatible": True, "failed_checks": []},
            capabilities_used=["reels_upload"],
            attempt_count=1,
            platform_post_id="ig-real-1",
        )
        db.add_all([yt_post, ig_post])
        db.commit()
        return {"yt_post_id": yt_post.id, "ig_post_id": ig_post.id}


@pytest.mark.anyio
async def test_analytics_api_module_exports_endpoints() -> None:
    assert analytics_api.router.prefix == "/api/v1/analytics"
    route_paths = {route.path for route in analytics_api.router.routes}
    assert "/api/v1/analytics/overview" in route_paths
    assert "/api/v1/analytics/platforms" in route_paths
    assert "/api/v1/analytics/content" in route_paths
    assert "/api/v1/analytics/trends" in route_paths


@pytest.mark.anyio
async def test_analytics_endpoints_real_data_time_ranges_and_zero_vs_unavailable(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    # Empty state returns no fake metrics
    empty_ov = await async_client.get(
        "/api/v1/analytics/overview?time_range=30d",
        headers=owner_auth_headers,
    )
    assert empty_ov.status_code == 200
    empty_body = empty_ov.json()
    assert empty_body["has_data"] is False
    assert empty_body["totals"]["views"] is None
    assert "views" in empty_body["totals"]["unavailable_metrics"]

    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))
    posts = _seed_published_posts(session_factory, workspace_id=ws_id, user_id=user_id)

    now = datetime.now(UTC)
    ten_days_ago = (now - timedelta(days=10)).isoformat()
    one_day_ago = (now - timedelta(days=1)).isoformat()

    collect_res = await async_client.post(
        "/api/v1/analytics/collect",
        headers=owner_auth_headers,
        json={
            "entries": [
                {
                    "social_post_id": str(posts["yt_post_id"]),
                    "collected_at": ten_days_ago,
                    "views": 400,
                    "likes": 20,
                    "comments": 4,
                    "shares": 2,
                    "watch_time_seconds": 1200,
                },
                {
                    "social_post_id": str(posts["yt_post_id"]),
                    "collected_at": one_day_ago,
                    "views": 1000,
                    "likes": 80,
                    "comments": 15,
                    "shares": 5,
                    "watch_time_seconds": 3600,
                },
                {
                    "social_post_id": str(posts["ig_post_id"]),
                    "collected_at": one_day_ago,
                    "views": 0,
                    "likes": 0,
                    "comments": 0,
                    "shares": 0,
                    "watch_time_seconds": None,
                },
            ]
        },
    )
    assert collect_res.status_code == 200, collect_res.text
    assert collect_res.json()["collected_count"] == 3

    # 7d overview compares against previous 7d window (400 views -> 1000 views = +600 / +150%)
    ov_7d = await async_client.get(
        "/api/v1/analytics/overview?time_range=7d",
        headers=owner_auth_headers,
    )
    assert ov_7d.status_code == 200
    ov_7d_body = ov_7d.json()
    assert ov_7d_body["has_data"] is True
    assert ov_7d_body["totals"]["views"] == 1000
    assert ov_7d_body["comparison"]["views_delta"] == 600
    assert ov_7d_body["comparison"]["views_delta_pct"] == 150.0
    assert len(ov_7d_body["top_topics"]) >= 1
    assert len(ov_7d_body["best_videos"]) >= 1

    # all-time overview has no previous period comparison
    ov_all = await async_client.get(
        "/api/v1/analytics/overview?time_range=all",
        headers=owner_auth_headers,
    )
    assert ov_all.status_code == 200
    assert ov_all.json()["comparison"] is None

    # platforms endpoint distinguishes 0 from unavailable (watch_time_seconds=None on Instagram)
    plat_res = await async_client.get(
        "/api/v1/analytics/platforms?time_range=30d",
        headers=owner_auth_headers,
    )
    assert plat_res.status_code == 200
    platforms = {p["platform"]: p for p in plat_res.json()["platforms"]}
    assert platforms["youtube"]["views"] == 1000
    assert platforms["youtube"]["watch_time_seconds"] == 3600
    assert platforms["instagram"]["views"] == 0
    assert platforms["instagram"]["watch_time_seconds"] is None
    assert "watch_time_seconds" in platforms["instagram"]["unavailable_metrics"]

    # content endpoint ranks best performers
    content_res = await async_client.get(
        "/api/v1/analytics/content?time_range=30d&limit=10",
        headers=owner_auth_headers,
    )
    assert content_res.status_code == 200
    items = content_res.json()["items"]
    assert len(items) == 2
    assert items[0]["views"] >= items[1]["views"]

    # trends endpoint returns time-series points, topics, and real-data recommendations
    trends_res = await async_client.get(
        "/api/v1/analytics/trends?time_range=90d",
        headers=owner_auth_headers,
    )
    assert trends_res.status_code == 200
    trends_body = trends_res.json()
    assert trends_body["has_data"] is True
    assert len(trends_body["points"]) >= 2
    assert len(trends_body["topics"]) >= 2
