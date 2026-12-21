from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.main import create_app
from app.workers.tasks import collect_analytics_metrics
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture
def analytics_app(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> Iterator[FastAPI]:
    session_factory, _ = seeded_db
    cfg = Settings(
        environment="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes",
        rate_limit_enabled=False,
    )
    application = create_app(cfg)

    def _override_get_db() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    application.dependency_overrides[get_db] = _override_get_db
    application.dependency_overrides[get_settings] = lambda: cfg
    try:
        yield application
    finally:
        application.dependency_overrides.clear()


@pytest.fixture
async def analytics_client(analytics_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=analytics_app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        yield client


async def _create_published_post(
    async_client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    platform: str,
    handle: str,
    topic: str,
) -> dict[str, str]:
    proj_resp = await async_client.post(
        "/api/v1/content/projects",
        headers=headers,
        json={
            "title": f"Video: {topic}",
            "topic": topic,
            "audience": "creators",
            "language": "en",
            "tone": "engaging",
            "video_format": "explainer",
            "duration_seconds": 60,
            "platform": platform,
            "content_category": "tech_review",
        },
    )
    assert proj_resp.status_code == 201, proj_resp.text
    project_id = proj_resp.json()["id"]

    script_resp = await async_client.post(
        f"/api/v1/content/projects/{project_id}/scripts",
        headers=headers,
        json={},
    )
    assert script_resp.status_code == 201, script_resp.text
    script_id = str(script_resp.json()["id"])

    video_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=headers,
        json={
            "script_id": script_id,
            "aspect_ratios": ["9:16", "16:9"],
        },
    )
    assert video_resp.status_code == 202, video_resp.text
    video_job_id = str(video_resp.json()["id"])

    status_resp = await async_client.get(
        f"/api/v1/videos/{video_job_id}/status",
        headers=headers,
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "completed"

    acc_resp = await async_client.post(
        "/api/v1/social/accounts/connect",
        headers=headers,
        json={
            "platform": platform,
            "account_handle": handle,
            "display_name": f"{platform.title()} Channel",
            "access_token": f"secret-access-{platform}",
            "refresh_token": f"secret-refresh-{platform}",
        },
    )
    assert acc_resp.status_code == 201, acc_resp.text
    account_id = str(acc_resp.json()["id"])

    sched_resp = await async_client.post(
        "/api/v1/posts/schedule",
        headers=headers,
        json={"video_job_id": video_job_id, "social_account_id": account_id},
    )
    assert sched_resp.status_code == 201, sched_resp.text
    post_id = str(sched_resp.json()["id"])

    pub_resp = await async_client.post(
        f"/api/v1/posts/{post_id}/publish",
        headers=headers,
        json={"approved": True, "publish_immediately": True},
    )
    assert pub_resp.status_code == 200, pub_resp.text
    assert pub_resp.json()["status"] == "published"
    return {"post_id": post_id, "video_job_id": video_job_id, "account_id": account_id}


@pytest.mark.anyio
async def test_analytics_returns_no_fake_data_when_empty(
    analytics_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    async_client = analytics_client
    auth_headers = owner_auth_headers
    overview = await async_client.get(
        "/api/v1/analytics/overview?time_range=30d", headers=auth_headers
    )
    assert overview.status_code == 200
    ov_data = overview.json()
    assert ov_data["has_data"] is False
    assert ov_data["tracked_posts_count"] == 0
    assert ov_data["totals"]["views"] is None
    assert "views" in ov_data["totals"]["unavailable_metrics"]
    assert ov_data["best_videos"] == []
    assert ov_data["recommendations"] == []

    platforms = await async_client.get(
        "/api/v1/analytics/platforms?time_range=30d", headers=auth_headers
    )
    assert platforms.status_code == 200
    assert platforms.json()["has_data"] is False
    assert platforms.json()["platforms"] == []

    content = await async_client.get(
        "/api/v1/analytics/content?time_range=30d", headers=auth_headers
    )
    assert content.status_code == 200
    assert content.json()["has_data"] is False
    assert content.json()["items"] == []

    trends = await async_client.get("/api/v1/analytics/trends?time_range=30d", headers=auth_headers)
    assert trends.status_code == 200
    assert trends.json()["has_data"] is False
    assert trends.json()["points"] == []
    assert trends.json()["recommendations"] == []


@pytest.mark.anyio
async def test_analytics_collect_and_query_endpoints_distinguish_zero_vs_unavailable(
    analytics_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async_client = analytics_client
    auth_headers = owner_auth_headers
    session_factory, _ = seeded_db
    yt_post = await _create_published_post(
        async_client,
        auth_headers,
        platform="youtube",
        handle="@yt_creator",
        topic="AI Coding Workflows",
    )
    ig_post = await _create_published_post(
        async_client,
        auth_headers,
        platform="instagram",
        handle="@ig_creator",
        topic="Short-form Hooks",
    )

    now = datetime.now(UTC)
    prev_period_ts = (now - timedelta(days=10)).isoformat()
    recent_ts = (now - timedelta(days=1)).isoformat()

    # YouTube has 1000 views & 4200s watch time in 7d, 400 views in prior 7d window.
    # Instagram has explicit 0 metrics and unavailable (None) watch_time_seconds.
    collect_res = await async_client.post(
        "/api/v1/analytics/collect",
        headers=auth_headers,
        json={
            "entries": [
                {
                    "social_post_id": yt_post["post_id"],
                    "collected_at": prev_period_ts,
                    "views": 400,
                    "likes": 20,
                    "comments": 4,
                    "shares": 2,
                    "watch_time_seconds": 1500,
                },
                {
                    "social_post_id": yt_post["post_id"],
                    "collected_at": recent_ts,
                    "views": 1000,
                    "likes": 80,
                    "comments": 15,
                    "shares": 5,
                    "watch_time_seconds": 4200,
                },
                {
                    "social_post_id": ig_post["post_id"],
                    "collected_at": recent_ts,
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

    # Overview (7d): compares last 7d (1000 views) vs prior 7d (400 views -> +150%)
    ov_7d = await async_client.get("/api/v1/analytics/overview?time_range=7d", headers=auth_headers)
    assert ov_7d.status_code == 200
    ov7 = ov_7d.json()
    assert ov7["has_data"] is True
    assert ov7["tracked_posts_count"] == 2
    assert ov7["totals"]["views"] == 1000
    assert ov7["totals"]["likes"] == 80
    assert ov7["totals"]["watch_time_seconds"] == 4200
    assert ov7["comparison"]["views_delta"] == 600
    assert ov7["comparison"]["views_delta_pct"] == 150.0
    assert len(ov7["recommendations"]) >= 2

    # Overview (all): no previous_period comparison
    ov_all = await async_client.get(
        "/api/v1/analytics/overview?time_range=all", headers=auth_headers
    )
    assert ov_all.status_code == 200
    assert ov_all.json()["previous_period"] is None
    assert ov_all.json()["comparison"] is None

    # Platforms: Instagram must show 0 views (NOT null) and watch_time_seconds=None
    plat_res = await async_client.get(
        "/api/v1/analytics/platforms?time_range=7d", headers=auth_headers
    )
    assert plat_res.status_code == 200
    platforms = {p["platform"]: p for p in plat_res.json()["platforms"]}
    assert platforms["youtube"]["views"] == 1000
    assert platforms["youtube"]["watch_time_seconds"] == 4200
    assert "watch_time_seconds" not in platforms["youtube"]["unavailable_metrics"]

    assert platforms["instagram"]["views"] == 0
    assert platforms["instagram"]["likes"] == 0
    assert platforms["instagram"]["watch_time_seconds"] is None
    assert "watch_time_seconds" in platforms["instagram"]["unavailable_metrics"]

    # Content ranking: YouTube post (1000 views) ranked before Instagram post (0 views)
    content_res = await async_client.get(
        "/api/v1/analytics/content?time_range=7d", headers=auth_headers
    )
    assert content_res.status_code == 200
    items = content_res.json()["items"]
    assert len(items) == 2
    assert items[0]["social_post_id"] == yt_post["post_id"]
    assert items[0]["views"] == 1000
    assert items[1]["social_post_id"] == ig_post["post_id"]
    assert items[1]["views"] == 0
    assert items[1]["watch_time_seconds"] is None

    # Trends: 30d has 2 day points, 7d has 1 day point
    trends_30d = await async_client.get(
        "/api/v1/analytics/trends?time_range=30d", headers=auth_headers
    )
    assert trends_30d.status_code == 200
    assert len(trends_30d.json()["points"]) == 2
    assert len(trends_30d.json()["topics"]) == 2

    trends_7d = await async_client.get(
        "/api/v1/analytics/trends?time_range=7d", headers=auth_headers
    )
    assert trends_7d.status_code == 200
    assert len(trends_7d.json()["points"]) == 1

    # Auto-collect without entries (and Celery worker task) produces real 0 baselines
    auto_res = await async_client.post("/api/v1/analytics/collect", headers=auth_headers)
    assert auto_res.status_code == 200
    assert auto_res.json()["collected_count"] == 2

    monkeypatch.setattr("app.workers.tasks.get_session_factory", lambda: session_factory)
    worker_result = collect_analytics_metrics()
    assert worker_result["workspaces"] == 1
    assert worker_result["collected"] == 2

    # Invalid post ID returns 404
    missing_res = await async_client.post(
        "/api/v1/analytics/collect",
        headers=auth_headers,
        json={"entries": [{"social_post_id": str(uuid.uuid4()), "views": 10}]},
    )
    assert missing_res.status_code == 404
