from __future__ import annotations

import uuid
from datetime import UTC, datetime

import httpx
import pytest
from app.modules.analytics.ingest import ingest_platform_metrics
from app.modules.analytics.models import PlatformMetric
from app.modules.content.models import ContentProject, Script
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.videos.models import VideoJob
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker


def _seed_analytics_posts(
    session_factory: sessionmaker[Session],
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> dict[str, uuid.UUID]:
    now = datetime.now(UTC)
    with session_factory() as db:
        project = ContentProject(
            workspace_id=workspace_id,
            created_by_user_id=user_id,
            title="Analytics Ingest Project",
            topic="Platform Metrics Ingestion",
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
            workspace_id=workspace_id,
            content_project_id=project.id,
            created_by_user_id=user_id,
            title="Ingest Script",
            language="en",
            hook="Hook",
            introduction="Intro",
            visual_instructions="Demo",
            subtitle_text="Subs",
            conclusion="Outro",
            call_to_action="CTA",
            duration_seconds=45,
            approval_status="approved",
            scenes=[
                {
                    "scene_number": 1,
                    "title": "Hook",
                    "narration": "Hook",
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
            title="Ingest Video",
            status="completed",
            validation_status="passed",
            aspect_ratios=["16:9"],
            total_duration_seconds=45,
            scene_plan=[],
            render_outputs=[],
        )
        db.add(video_job)
        db.flush()

        yt_connected = SocialAccount(
            workspace_id=workspace_id,
            connected_by_user_id=user_id,
            platform="youtube",
            external_account_id="yt:@ingest",
            account_handle="@ingest",
            display_name="Ingest YouTube",
            status="connected",
            granted_scopes=["https://www.googleapis.com/auth/youtube.upload"],
            official_api_name="YouTube Data API v3",
            supported_capabilities=["video_upload"],
        )
        ig_disconnected = SocialAccount(
            workspace_id=workspace_id,
            connected_by_user_id=user_id,
            platform="instagram",
            external_account_id="ig:@disconnected",
            account_handle="@disconnected",
            display_name="Disconnected IG",
            status="disconnected",
            granted_scopes=[],
            official_api_name="Instagram Graph API",
            supported_capabilities=[],
        )
        db.add_all([yt_connected, ig_disconnected])
        db.flush()

        yt_published = SocialPost(
            workspace_id=workspace_id,
            video_job_id=video_job.id,
            social_account_id=yt_connected.id,
            platform="youtube",
            status="published",
            approval_status="approved",
            published_at=now,
            prepared_caption="YouTube published post",
            prepared_hashtags=["#ai"],
            prepared_thumbnail={},
            compatibility_report={"compatible": True, "failed_checks": []},
            capabilities_used=["video_upload"],
            attempt_count=1,
            platform_post_id="yt-vid-999",
            platform_response={
                "metrics": {
                    "views": 1200,
                    "likes": 90,
                    "comments": 18,
                    "shares": 12,
                    "impressions": 4500,
                    "watch_time_seconds": 36000,
                }
            },
        )
        ig_published_disconnected = SocialPost(
            workspace_id=workspace_id,
            video_job_id=video_job.id,
            social_account_id=ig_disconnected.id,
            platform="instagram",
            status="published",
            approval_status="approved",
            published_at=now,
            prepared_caption="Disconnected IG post",
            prepared_hashtags=["#ai"],
            prepared_thumbnail={},
            compatibility_report={"compatible": True, "failed_checks": []},
            capabilities_used=[],
            attempt_count=1,
            platform_post_id="ig-post-111",
        )
        db.add_all([yt_published, ig_published_disconnected])
        db.commit()
        return {
            "yt_post_id": yt_published.id,
            "ig_post_id": ig_published_disconnected.id,
        }


@pytest.mark.anyio
async def test_ingest_platform_metrics_api_and_db_persistence(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))
    posts = _seed_analytics_posts(session_factory, workspace_id=ws_id, user_id=user_id)

    res = await async_client.post(
        "/api/v1/analytics/ingest",
        headers=owner_auth_headers,
        json={},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ingested_count"] == 1
    assert body["skipped_count"] == 1
    rec = body["records"][0]
    assert rec["social_post_id"] == str(posts["yt_post_id"])
    assert rec["platform"] == "youtube"
    assert rec["views"] == 1200
    assert rec["impressions"] == 4500
    assert rec["watch_time_seconds"] == 36000
    assert rec["engagement_rate"] == 10.0

    with session_factory() as db:
        rows = db.scalars(select(PlatformMetric).where(PlatformMetric.workspace_id == ws_id)).all()
        assert len(rows) == 1
        assert rows[0].external_post_id == "yt-vid-999"

        # Custom platform API fetcher override
        custom = ingest_platform_metrics(
            db,
            workspace_id=ws_id,
            post_id=posts["yt_post_id"],
            fetcher=lambda _post, _acc: {
                "views": 2000,
                "likes": 200,
                "comments": 30,
                "shares": 20,
                "impressions": 6000,
                "watch_time_seconds": 54000,
                "api_source": "YouTube Analytics API",
                "raw_payload": {"source": "custom_fetcher"},
            },
        )
        assert custom.ingested_count == 1
        assert custom.records[0].views == 2000
        assert custom.records[0].api_source == "YouTube Analytics API"
