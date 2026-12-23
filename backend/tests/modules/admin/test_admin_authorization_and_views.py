from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.core.config import Settings, get_settings
from app.modules.billing.models import BillingSubscription, BillingUsageRecord
from app.modules.content.models import ContentProject, Script
from app.modules.discoveries.models import AgentRun
from app.modules.identity import create_access_token
from app.modules.identity.models import User, Workspace
from app.modules.research.models import ResearchJob
from app.modules.social.models import SocialAccount
from app.modules.sources.models import DiscoveryEvent, IngestionRun, Source
from app.modules.videos.models import VideoJob
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker


@pytest.mark.anyio
async def test_all_admin_endpoints_reject_unauthenticated_and_non_superuser(
    async_client: httpx.AsyncClient,
    test_settings: Settings,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    _, seed_info = seeded_db
    editor_id = seed_info["editor_id"]
    ws_other_id = seed_info["workspace_other_id"]
    ws_primary_id = seed_info["workspace_primary_id"]
    assert isinstance(editor_id, uuid.UUID)
    assert isinstance(ws_other_id, uuid.UUID)
    assert isinstance(ws_primary_id, uuid.UUID)

    editor_token = create_access_token(editor_id, workspace_id=ws_other_id, settings=test_settings)
    editor_headers = {
        "Authorization": f"Bearer {editor_token}",
        "X-Workspace-ID": str(ws_other_id),
    }

    get_paths = [
        "/api/v1/admin/overview",
        "/api/v1/admin/users",
        "/api/v1/admin/workspaces",
        "/api/v1/admin/sources",
        "/api/v1/admin/ingestion-runs",
        "/api/v1/admin/jobs",
        "/api/v1/admin/costs",
        "/api/v1/admin/integrations",
        "/api/v1/admin/errors",
        "/api/v1/admin/audit-logs",
    ]
    for path in get_paths:
        unauth = await async_client.get(path)
        assert unauth.status_code == 401, f"Expected 401 for {path}"

        owner_res = await async_client.get(path, headers=owner_auth_headers)
        assert owner_res.status_code == 403, f"Expected 403 for owner on {path}"

        editor_res = await async_client.get(path, headers=editor_headers)
        assert editor_res.status_code == 403, f"Expected 403 for editor on {path}"

    patch_cases = [
        (f"/api/v1/admin/users/{editor_id}", {"is_active": False}),
        (f"/api/v1/admin/workspaces/{ws_primary_id}", {"subscription_plan": "pro"}),
        (f"/api/v1/admin/sources/{uuid.uuid4()}", {"is_active": False}),
    ]
    for path, payload in patch_cases:
        unauth = await async_client.patch(path, json=payload)
        assert unauth.status_code == 401, f"Expected 401 for PATCH {path}"

        owner_res = await async_client.patch(path, headers=owner_auth_headers, json=payload)
        assert owner_res.status_code == 403, f"Expected 403 for owner PATCH {path}"

        editor_res = await async_client.patch(path, headers=editor_headers, json=payload)
        assert editor_res.status_code == 403, f"Expected 403 for editor PATCH {path}"


@pytest.mark.anyio
async def test_admin_bootstrap_allowed_in_test_and_blocked_in_production(
    app_instance: FastAPI,
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    unauth = await async_client.post("/api/v1/admin/bootstrap")
    assert unauth.status_code == 401

    prod_settings = Settings(
        environment="production",
        jwt_secret_key="test-secret-key-at-least-32-bytes",
    )
    app_instance.dependency_overrides[get_settings] = lambda: prod_settings
    transport = httpx.ASGITransport(app=app_instance)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as prod_client:
        prod_res = await prod_client.post("/api/v1/admin/bootstrap", headers=owner_auth_headers)
        assert prod_res.status_code == 403


@pytest.mark.anyio
async def test_admin_views_and_mutations_with_seeded_operational_data(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed_info = seeded_db
    ws_id = seed_info["workspace_primary_id"]
    owner_id = seed_info["owner_id"]
    editor_id = seed_info["editor_id"]
    assert isinstance(ws_id, uuid.UUID)
    assert isinstance(owner_id, uuid.UUID)
    assert isinstance(editor_id, uuid.UUID)

    now = datetime.now(UTC)
    with session_factory() as db:
        owner = db.get(User, owner_id)
        assert owner is not None
        owner.is_superuser = True

        ws = db.get(Workspace, ws_id)
        assert ws is not None
        ws.subscription_plan = "creator"

        db.add(
            BillingSubscription(
                workspace_id=ws_id,
                plan_id="creator",
                billing_interval="monthly",
                status="active",
                monthly_credit_limit=1000,
                credits_used=250,
                current_period_start=now - timedelta(days=3),
                current_period_end=now + timedelta(days=27),
            )
        )
        source = Source(
            workspace_id=ws_id,
            created_by_id=owner_id,
            name="Admin Test Feed",
            connector_type="rss",
            endpoint_url="https://example.com/admin-test.xml",
            health_status="degraded",
            consecutive_failures=1,
            total_failures=2,
            last_error="Timeout fetching feed",
            last_failure_at=now - timedelta(minutes=5),
        )
        db.add(source)
        db.flush()

        db.add(
            IngestionRun(
                workspace_id=ws_id,
                source_id=source.id,
                idempotency_key=f"admin-view-run-{uuid.uuid4()}",
                status="failed",
                outcome="failed",
                fetched_count=0,
                new_count=0,
                duplicate_count=0,
                retry_count=1,
                error_message="Timeout fetching feed",
                started_at=now - timedelta(minutes=5),
                completed_at=now - timedelta(minutes=4),
            )
        )
        event = DiscoveryEvent(
            workspace_id=ws_id,
            title="Admin Test Discovery",
            summary="Summary",
            primary_category="Agentic AI",
            earliest_published_at=now - timedelta(hours=1),
            latest_published_at=now,
        )
        db.add(event)
        db.flush()

        db.add(
            ResearchJob(
                workspace_id=ws_id,
                discovery_event_id=event.id,
                requested_by_user_id=owner_id,
                status="failed",
                focus_prompt="Agentic Workflows",
                model_name="gpt-4o-mini",
                error_message="Rate limit exceeded",
                started_at=now - timedelta(minutes=8),
                completed_at=now - timedelta(minutes=7),
            )
        )
        proj = ContentProject(
            workspace_id=ws_id,
            created_by_user_id=owner_id,
            title="Admin Video Project",
            topic="Agentic Workflows",
        )
        db.add(proj)
        db.flush()

        script = Script(
            workspace_id=ws_id,
            content_project_id=proj.id,
            title="Admin Video Script",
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

        db.add(
            VideoJob(
                workspace_id=ws_id,
                script_id=script.id,
                content_project_id=proj.id,
                created_by_user_id=owner_id,
                title="Admin View Video",
                status="completed",
                render_provider="generative_ai",
                model_name="runway-gen3",
                started_at=now - timedelta(minutes=6),
                completed_at=now - timedelta(minutes=5),
            )
        )
        db.add(
            AgentRun(
                workspace_id=ws_id,
                discovery_event_id=event.id,
                agent_name="discovery_agent",
                status="completed",
                model_name="deterministic-rule-v1",
                input_tokens=150,
                output_tokens=80,
                estimated_cost_usd=0.002,
                started_at=now - timedelta(minutes=2),
                completed_at=now - timedelta(minutes=1),
            )
        )
        db.add(
            BillingUsageRecord(
                workspace_id=ws_id,
                user_id=owner_id,
                operation_type="research",
                model_name="gpt-4o-mini",
                input_tokens=1000,
                output_tokens=500,
                credits_charged=10,
                estimated_cost_usd=0.05,
            )
        )
        db.add(
            SocialAccount(
                workspace_id=ws_id,
                connected_by_user_id=owner_id,
                platform="youtube",
                external_account_id="yt-admin-test-1",
                account_handle="@discoverx_admin_test",
                display_name="DiscoverX Test Channel",
                status="connected",
                official_api_name="YouTube Data API v3",
            )
        )
        db.commit()
        source_id = source.id

    overview = await async_client.get("/api/v1/admin/overview", headers=owner_auth_headers)
    assert overview.status_code == 200
    ov = overview.json()
    assert ov["users_count"] >= 2
    assert ov["workspaces_count"] >= 2
    assert ov["sources_count"] >= 1
    assert ov["unhealthy_sources_count"] >= 1
    assert ov["failed_jobs_count"] >= 1

    users = await async_client.get("/api/v1/admin/users", headers=owner_auth_headers)
    assert users.status_code == 200
    assert any(u["id"] == str(editor_id) for u in users.json())

    workspaces = await async_client.get("/api/v1/admin/workspaces", headers=owner_auth_headers)
    assert workspaces.status_code == 200
    assert any(w["id"] == str(ws_id) for w in workspaces.json())

    sources = await async_client.get("/api/v1/admin/sources", headers=owner_auth_headers)
    assert sources.status_code == 200
    assert any(s["id"] == str(source_id) for s in sources.json())

    runs = await async_client.get("/api/v1/admin/ingestion-runs", headers=owner_auth_headers)
    assert runs.status_code == 200
    assert len(runs.json()) >= 1

    jobs = await async_client.get("/api/v1/admin/jobs", headers=owner_auth_headers)
    assert jobs.status_code == 200
    assert len(jobs.json()["failed_jobs"]) >= 1

    costs = await async_client.get("/api/v1/admin/costs", headers=owner_auth_headers)
    assert costs.status_code == 200
    assert costs.json()["total_estimated_cost_usd"] >= 0.05

    integrations = await async_client.get("/api/v1/admin/integrations", headers=owner_auth_headers)
    assert integrations.status_code == 200
    assert any(
        acc["account_handle"] == "@discoverx_admin_test"
        for acc in integrations.json()["social_accounts"]
    )

    errors = await async_client.get("/api/v1/admin/errors", headers=owner_auth_headers)
    assert errors.status_code == 200
    assert len(errors.json()) >= 1

    # Mutations record audit logs
    patch_user = await async_client.patch(
        f"/api/v1/admin/users/{editor_id}",
        headers=owner_auth_headers,
        json={"is_active": False},
    )
    assert patch_user.status_code == 200
    assert patch_user.json()["is_active"] is False

    patch_ws = await async_client.patch(
        f"/api/v1/admin/workspaces/{ws_id}",
        headers=owner_auth_headers,
        json={"subscription_plan": "pro"},
    )
    assert patch_ws.status_code == 200
    assert patch_ws.json()["subscription_plan"] == "pro"

    patch_src = await async_client.patch(
        f"/api/v1/admin/sources/{source_id}",
        headers=owner_auth_headers,
        json={"is_active": False},
    )
    assert patch_src.status_code == 200
    assert patch_src.json()["is_active"] is False

    audit_logs = await async_client.get("/api/v1/admin/audit-logs", headers=owner_auth_headers)
    assert audit_logs.status_code == 200
    actions = {entry["action"] for entry in audit_logs.json()}
    assert "user.update" in actions
    assert "workspace.update" in actions
    assert "source.update" in actions
