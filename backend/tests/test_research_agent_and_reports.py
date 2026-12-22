from __future__ import annotations

import uuid

import httpx
import pytest
from app.core.config import Settings
from app.modules.identity import create_access_token
from app.modules.research.models import ResearchJob
from app.modules.research.service import execute_research_job
from sqlalchemy.orm import Session, sessionmaker


async def _seed_discovery(
    async_client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    title: str = "VectorDB 2.0 Architecture Release",
    summary: str = "VectorDB 2.0 introduces a hybrid HNSW runtime architecture.",
    include_pub_date: bool = True,
) -> str:
    src_resp = await async_client.post(
        "/api/v1/sources",
        headers=headers,
        json={
            "name": f"Research Source {uuid.uuid4().hex[:6]}",
            "connector_type": "rss",
            "endpoint_url": f"https://example.com/feed-{uuid.uuid4().hex[:6]}.xml",
            "poll_interval_seconds": 300,
        },
    )
    assert src_resp.status_code == 201
    source_id = src_resp.json()["id"]

    pub_tag = "<pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate>" if include_pub_date else ""
    rss = (
        "<rss version='2.0'><channel><title>Tech Feed</title><item>"
        f"<title>{title}</title>"
        f"<link>https://example.com/docs/{uuid.uuid4().hex[:6]}</link>"
        f"<description>{summary}</description>"
        f"{pub_tag}"
        "</item></channel></rss>"
    )
    ingest_resp = await async_client.post(
        f"/api/v1/sources/{source_id}/ingest",
        headers=headers,
        json={"idempotency_key": f"res-{uuid.uuid4().hex[:6]}", "raw_content": rss},
    )
    assert ingest_resp.status_code == 201

    feed_resp = await async_client.get("/api/v1/discoveries?limit=10", headers=headers)
    assert feed_resp.status_code == 200
    items = feed_resp.json()["items"]
    assert len(items) >= 1
    return str(items[0]["id"])


@pytest.mark.anyio
async def test_research_job_lifecycle_report_and_followup(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    _, seed_info = seeded_db
    editor_id = seed_info["editor_id"]
    other_ws_id = seed_info["workspace_other_id"]
    assert isinstance(editor_id, uuid.UUID)
    assert isinstance(other_ws_id, uuid.UUID)
    editor_token = create_access_token(editor_id, workspace_id=other_ws_id, settings=test_settings)
    editor_auth_headers = {
        "Authorization": f"Bearer {editor_token}",
        "X-Workspace-ID": str(other_ws_id),
    }
    disc_id = await _seed_discovery(async_client, owner_auth_headers)
    # Seed a second discovery so comparisons include a real workspace technology
    await _seed_discovery(
        async_client,
        owner_auth_headers,
        title="Agentic Runtime 1.5",
        summary="Agentic Runtime 1.5 adds tool sandboxing.",
    )

    start_resp = await async_client.post(
        "/api/v1/research",
        headers=owner_auth_headers,
        json={"discovery_event_id": disc_id},
    )
    assert start_resp.status_code == 202
    job_payload = start_resp.json()
    job_id = job_payload["id"]
    assert job_payload["discovery_event_id"] == disc_id
    assert job_payload["status"] in {"queued", "running", "completed"}

    # BackgroundTasks runs after response in TestClient/AsyncClient; check status endpoint
    status_resp = await async_client.get(
        f"/api/v1/research/{job_id}/status",
        headers=owner_auth_headers,
    )
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["id"] == job_id
    assert status_data["status"] == "completed", status_data.get("error_message")
    assert status_data["model_name"] == "research-verifier-v1"
    assert status_data["total_tokens"] > 0
    assert status_data["estimated_cost_usd"] > 0
    assert status_data["started_at"] is not None
    assert status_data["completed_at"] is not None
    assert status_data["report_id"] is not None
    assert len(status_data["tools_used"]) >= 5

    # Fetch structured report
    report_resp = await async_client.get(
        f"/api/v1/research/{job_id}/report",
        headers=owner_auth_headers,
    )
    assert report_resp.status_code == 200
    report = report_resp.json()
    for required_field in (
        "overview",
        "what_happened",
        "why_it_matters",
        "how_it_works",
        "architecture",
        "features",
        "advantages",
        "limitations",
        "use_cases",
        "comparisons",
        "developer_opportunities",
        "sources",
        "claims",
        "unverified_claims",
    ):
        assert required_field in report

    assert len(report["sources"]) >= 1
    assert len(report["claims"]) >= 2
    claim_types = {c["claim_type"] for c in report["claims"]}
    assert "verified_fact" in claim_types
    assert "interpretation" in claim_types
    assert "uncertain" in claim_types
    assert len(report["unverified_claims"]) >= 1
    assert all(c["verification_status"] == "unverified" for c in report["unverified_claims"])

    # Workspace isolation: editor in other workspace cannot view owner's job or report
    other_status = await async_client.get(
        f"/api/v1/research/{job_id}/status",
        headers=editor_auth_headers,
    )
    assert other_status.status_code == 404

    # Follow-up additional research
    followup_resp = await async_client.post(
        f"/api/v1/research/{job_id}/follow-up",
        headers=owner_auth_headers,
        json={"focus_prompt": "Deep dive into memory footprint and deployment constraints"},
    )
    assert followup_resp.status_code == 202
    followup_data = followup_resp.json()
    assert followup_data["parent_job_id"] == job_id
    assert "memory footprint" in followup_data["focus_prompt"]

    list_resp = await async_client.get("/api/v1/research", headers=owner_auth_headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) >= 2


@pytest.mark.anyio
async def test_research_never_fabricates_dates_and_records_failures(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    disc_id = await _seed_discovery(
        async_client,
        owner_auth_headers,
        title="Undated Release Note",
        summary="Minimal release note with no technical details.",
        include_pub_date=False,
    )
    start_resp = await async_client.post(
        "/api/v1/research",
        headers=owner_auth_headers,
        json={"discovery_event_id": disc_id},
    )
    assert start_resp.status_code == 202
    job_id = start_resp.json()["id"]

    report_resp = await async_client.get(
        f"/api/v1/research/{job_id}/report",
        headers=owner_auth_headers,
    )
    assert report_resp.status_code == 200
    report = report_resp.json()
    assert report["architecture"] is None
    assert all(src["published_at"] is None for src in report["sources"])

    # Verify failure observability when discovery_event_id is missing during execution
    session_factory, seed_info = seeded_db
    ws_id = seed_info["workspace_primary_id"]
    assert isinstance(ws_id, uuid.UUID)
    with session_factory() as db:
        broken_job = ResearchJob(
            workspace_id=ws_id,
            discovery_event_id=uuid.uuid4(),
            status="queued",
            model_name="research-verifier-v1",
        )
        # SQLite with FK pragma off or we simulate an execution error via invalid state
        broken_job.discovery_event_id = uuid.UUID(disc_id)
        db.add(broken_job)
        db.commit()
        db.refresh(broken_job)
        # Point to a non-existent workspace_id so execute_research_job fails cleanly
        broken_job.workspace_id = uuid.uuid4()
        db.commit()
        failed = execute_research_job(db, job_id=broken_job.id)
        assert failed is not None
        assert failed.status == "failed"
        assert failed.error_message is not None


@pytest.mark.anyio
async def test_research_get_approve_cancel_and_observability(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    from app.agents.models import ProviderUsage
    from sqlalchemy import select

    disc_id = await _seed_discovery(
        async_client,
        owner_auth_headers,
        title="OpenRouter Research Verification",
        summary="OpenRouter Research Verification uses a multi-step LangGraph runtime.",
    )
    start_resp = await async_client.post(
        "/api/v1/research",
        headers=owner_auth_headers,
        json={"discovery_event_id": disc_id, "model_name": "openai/gpt-4o-mini"},
    )
    assert start_resp.status_code == 202
    job_id = start_resp.json()["id"]

    # GET /api/v1/research/{id}
    detail_resp = await async_client.get(
        f"/api/v1/research/{job_id}",
        headers=owner_auth_headers,
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["id"] == job_id

    # POST /api/v1/research/{id}/report/approve
    approve_resp = await async_client.post(
        f"/api/v1/research/{job_id}/report/approve",
        headers=owner_auth_headers,
        json={"decision": "approved", "notes": "Verified citations look solid."},
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["approval_status"] == "approved"
    assert approved["approval_notes"] == "Verified citations look solid."
    assert approved["approved_at"] is not None

    # Cannot cancel an already completed job
    cancel_completed = await async_client.post(
        f"/api/v1/research/{job_id}/cancel",
        headers=owner_auth_headers,
    )
    assert cancel_completed.status_code == 409

    # Queued job can be cancelled and provider_usage was recorded for completed job
    session_factory, seed_info = seeded_db
    ws_id = seed_info["workspace_primary_id"]
    assert isinstance(ws_id, uuid.UUID)
    with session_factory() as db:
        usage_rows = db.scalars(
            select(ProviderUsage).where(ProviderUsage.research_job_id == uuid.UUID(job_id))
        ).all()
        assert len(usage_rows) >= 1
        assert usage_rows[0].status == "completed"
        assert usage_rows[0].total_tokens > 0

        queued_job = ResearchJob(
            workspace_id=ws_id,
            discovery_event_id=uuid.UUID(disc_id),
            status="queued",
            model_name="research-verifier-v1",
        )
        db.add(queued_job)
        db.commit()
        db.refresh(queued_job)
        queued_job_id = str(queued_job.id)

    cancel_resp = await async_client.post(
        f"/api/v1/research/{queued_job_id}/cancel",
        headers=owner_auth_headers,
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"
