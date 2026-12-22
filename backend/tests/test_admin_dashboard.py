from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.core.config import Settings, get_settings
from app.modules.billing.models import BillingSubscription, BillingUsageRecord
from app.modules.content.models import ContentProject, Script
from app.modules.discoveries.models import AgentRun
from app.modules.identity.models import User, Workspace
from app.modules.research.models import ResearchJob
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.sources.models import DiscoveryEvent, IngestionRun, Source
from app.modules.videos.models import VideoJob
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker


@pytest.mark.anyio
async def test_admin_endpoints_require_auth_and_superuser(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    unauth = await async_client.get("/api/v1/admin/overview")
    assert unauth.status_code == 401

    forbidden = await async_client.get("/api/v1/admin/overview", headers=owner_auth_headers)
    assert forbidden.status_code == 403

    boot = await async_client.post("/api/v1/admin/bootstrap", headers=owner_auth_headers)
    assert boot.status_code == 200
    assert boot.json()["is_superuser"] is True

    allowed = await async_client.get("/api/v1/admin/overview", headers=owner_auth_headers)
    assert allowed.status_code == 200


@pytest.mark.anyio
async def test_admin_bootstrap_blocked_in_production(
    app_instance: FastAPI,
    owner_auth_headers: dict[str, str],
) -> None:
    prod_settings = Settings(
        environment="production",
        jwt_secret_key="test-secret-key-at-least-32-bytes",
    )
    app_instance.dependency_overrides[get_settings] = lambda: prod_settings
    transport = httpx.ASGITransport(app=app_instance)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.post("/api/v1/admin/bootstrap", headers=owner_auth_headers)
        assert res.status_code == 403


@pytest.mark.anyio
async def test_admin_dashboard_full_stories_13_1_to_13_3(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed_info = seeded_db
    ws_id = seed_info["workspace_primary_id"]
    owner_id = seed_info["owner_id"]
    other_user_id = seed_info["editor_id"]
    assert isinstance(ws_id, uuid.UUID)
    assert isinstance(owner_id, uuid.UUID)
    assert isinstance(other_user_id, uuid.UUID)

    now = datetime.now(UTC)

    # Populate realistic operational records across all domains
    with session_factory() as db:
        owner = db.get(User, owner_id)
        assert owner is not None
        owner.is_superuser = True

        sub = BillingSubscription(
            workspace_id=ws_id,
            plan_id="creator",
            billing_interval="monthly",
            status="active",
            monthly_credit_limit=1000,
            credits_used=120,
            current_period_start=now - timedelta(days=5),
            current_period_end=now + timedelta(days=25),
        )
        ws = db.get(Workspace, ws_id)
        assert ws is not None
        ws.subscription_plan = "creator"
        db.add(sub)

        src = Source(
            workspace_id=ws_id,
            created_by_id=owner_id,
            name="Admin Monitored RSS",
            connector_type="rss",
            endpoint_url="https://example.com/feed.xml",
            health_status="degraded",
            consecutive_failures=2,
            total_failures=4,
            last_error="Upstream 502 Bad Gateway",
            last_failure_at=now - timedelta(minutes=10),
        )
        db.add(src)
        db.flush()

        run = IngestionRun(
            workspace_id=ws_id,
            source_id=src.id,
            idempotency_key=f"admin-run-{uuid.uuid4()}",
            status="failed",
            outcome="failed",
            fetched_count=0,
            new_count=0,
            duplicate_count=0,
            retry_count=1,
            error_message="Upstream 502 Bad Gateway",
            started_at=now - timedelta(minutes=10),
            completed_at=now - timedelta(minutes=9),
        )
        db.add(run)

        event = DiscoveryEvent(
            workspace_id=ws_id,
            title="AI Video Breakthrough",
            summary="Summary",
            primary_category="ai",
            earliest_published_at=now - timedelta(hours=1),
            latest_published_at=now,
        )
        db.add(event)
        db.flush()

        rj = ResearchJob(
            workspace_id=ws_id,
            discovery_event_id=event.id,
            requested_by_user_id=owner_id,
            status="failed",
            focus_prompt="Deep dive on AI Video",
            model_name="gemini-2.5-pro",
            input_tokens=400,
            output_tokens=100,
            total_tokens=500,
            estimated_cost_usd=0.012,
            error_message="Citation verification timeout",
            started_at=now - timedelta(minutes=8),
            completed_at=now - timedelta(minutes=7),
        )
        db.add(rj)

        proj = ContentProject(
            workspace_id=ws_id,
            created_by_user_id=owner_id,
            title="Video Project",
            topic="AI Video",
        )
        db.add(proj)
        db.flush()

        script = Script(
            workspace_id=ws_id,
            content_project_id=proj.id,
            title="AI Video Script",
            hook="Hook",
            introduction="Intro",
            scenes=[],
            visual_instructions="Visuals",
            subtitle_text="Subtitles",
            conclusion="Conclusion",
            call_to_action="Subscribe",
        )
        db.add(script)
        db.flush()

        vj = VideoJob(
            workspace_id=ws_id,
            script_id=script.id,
            content_project_id=proj.id,
            created_by_user_id=owner_id,
            title="AI Video Render",
            status="failed",
            render_provider="generative_ai",
            model_name="runway-gen3",
            estimated_cost_usd=0.45,
            error_message="FFmpeg muxing error",
            started_at=now - timedelta(minutes=6),
            completed_at=now - timedelta(minutes=5),
        )
        db.add(vj)

        ar = AgentRun(
            workspace_id=ws_id,
            discovery_event_id=event.id,
            agent_name="discovery_scorer",
            status="completed",
            model_name="gemini-2.5-flash",
            input_tokens=200,
            output_tokens=80,
            estimated_cost_usd=0.002,
            started_at=now - timedelta(minutes=12),
            completed_at=now - timedelta(minutes=11),
        )
        db.add(ar)

        sa = SocialAccount(
            workspace_id=ws_id,
            connected_by_user_id=owner_id,
            platform="youtube",
            external_account_id="yt-123",
            account_handle="discoverx_yt",
            display_name="DiscoverX YouTube",
            status="connected",
            official_api_name="YouTube Data API v3",
        )
        db.add(sa)
        db.flush()

        sp = SocialPost(
            workspace_id=ws_id,
            video_job_id=vj.id,
            social_account_id=sa.id,
            created_by_user_id=owner_id,
            platform="youtube",
            status="failed",
            approval_status="approved",
            prepared_caption="Watch now",
            error_message="Quota exceeded on YouTube upload",
            last_attempt_at=now - timedelta(minutes=3),
        )
        db.add(sp)

        usage = BillingUsageRecord(
            workspace_id=ws_id,
            user_id=owner_id,
            operation_type="video_generation",
            model_name="runway-gen3",
            input_tokens=300,
            output_tokens=150,
            credits_charged=25,
            estimated_cost_usd=0.45,
        )
        db.add(usage)
        db.commit()

        src_id = src.id

    # Story 13.1: Overview, users, workspaces, subscriptions
    overview_res = await async_client.get("/api/v1/admin/overview", headers=owner_auth_headers)
    assert overview_res.status_code == 200
    ov = overview_res.json()
    assert ov["users_count"] >= 2
    assert ov["workspaces_count"] >= 2
    assert ov["unhealthy_sources_count"] >= 1
    assert ov["failed_jobs_count"] >= 4
    assert ov["total_ai_cost_usd"] >= 0.45

    users_res = await async_client.get("/api/v1/admin/users", headers=owner_auth_headers)
    assert users_res.status_code == 200
    assert any(u["id"] == str(other_user_id) for u in users_res.json())

    patch_user_res = await async_client.patch(
        f"/api/v1/admin/users/{other_user_id}",
        headers=owner_auth_headers,
        json={"is_active": False},
    )
    assert patch_user_res.status_code == 200
    assert patch_user_res.json()["is_active"] is False

    ws_res = await async_client.get("/api/v1/admin/workspaces", headers=owner_auth_headers)
    assert ws_res.status_code == 200
    assert any(w["id"] == str(ws_id) and w["credits_used"] == 120 for w in ws_res.json())

    patch_ws_res = await async_client.patch(
        f"/api/v1/admin/workspaces/{ws_id}",
        headers=owner_auth_headers,
        json={"subscription_plan": "pro", "subscription_status": "active"},
    )
    assert patch_ws_res.status_code == 200
    assert patch_ws_res.json()["subscription_plan"] == "pro"
    assert patch_ws_res.json()["monthly_credit_limit"] == 5000

    # Story 13.2: Sources, connector health, ingestion history, jobs
    sources_res = await async_client.get("/api/v1/admin/sources", headers=owner_auth_headers)
    assert sources_res.status_code == 200
    assert any(
        s["id"] == str(src_id) and s["health_status"] == "degraded" for s in sources_res.json()
    )

    reset_src_res = await async_client.patch(
        f"/api/v1/admin/sources/{src_id}",
        headers=owner_auth_headers,
        json={"reset_health": True},
    )
    assert reset_src_res.status_code == 200
    assert reset_src_res.json()["health_status"] == "healthy"
    assert reset_src_res.json()["consecutive_failures"] == 0

    runs_res = await async_client.get("/api/v1/admin/ingestion-runs", headers=owner_auth_headers)
    assert runs_res.status_code == 200
    assert len(runs_res.json()) >= 1
    assert runs_res.json()[0]["source_name"] == "Admin Monitored RSS"

    jobs_res = await async_client.get("/api/v1/admin/jobs", headers=owner_auth_headers)
    assert jobs_res.status_code == 200
    jobs_data = jobs_res.json()
    assert len(jobs_data["research_jobs"]) >= 1
    assert len(jobs_data["video_jobs"]) >= 1
    assert len(jobs_data["agent_runs"]) >= 1
    assert len(jobs_data["failed_jobs"]) >= 3

    # Story 13.3: AI costs, integrations, error logs, audit logs
    costs_res = await async_client.get("/api/v1/admin/costs", headers=owner_auth_headers)
    assert costs_res.status_code == 200
    costs_data = costs_res.json()
    assert costs_data["total_estimated_cost_usd"] >= 0.45
    assert any(m["model_name"] == "runway-gen3" for m in costs_data["by_model"])

    int_res = await async_client.get("/api/v1/admin/integrations", headers=owner_auth_headers)
    assert int_res.status_code == 200
    int_data = int_res.json()
    assert any(a["account_handle"] == "discoverx_yt" for a in int_data["social_accounts"])
    assert any(c["connector_type"] == "rss" for c in int_data["connector_summaries"])

    err_res = await async_client.get("/api/v1/admin/errors", headers=owner_auth_headers)
    assert err_res.status_code == 200
    err_data = err_res.json()
    assert len(err_data) >= 4
    assert any("Citation verification timeout" in e["error_message"] for e in err_data)

    audit_res = await async_client.get("/api/v1/admin/audit-logs", headers=owner_auth_headers)
    assert audit_res.status_code == 200
    actions = {a["action"] for a in audit_res.json()}
    assert {"user.update", "workspace.update", "source.update"}.issubset(actions)
