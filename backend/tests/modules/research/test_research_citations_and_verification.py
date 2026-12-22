from __future__ import annotations

import uuid

import httpx
import pytest
from app.core.config import Settings
from app.modules.identity import create_access_token
from sqlalchemy.orm import Session, sessionmaker


async def _ingest_discovery(
    async_client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    title: str,
    summary: str,
    link: str,
    include_pub_date: bool = True,
) -> str:
    src_resp = await async_client.post(
        "/api/v1/sources",
        headers=headers,
        json={
            "name": f"Research Feed {uuid.uuid4().hex[:6]}",
            "connector_type": "rss",
            "endpoint_url": f"https://example.com/feed-{uuid.uuid4().hex[:6]}.xml",
            "poll_interval_seconds": 300,
        },
    )
    assert src_resp.status_code == 201
    source_id = src_resp.json()["id"]

    pub_tag = "<pubDate>Tue, 22 Dec 2026 09:00:00 GMT</pubDate>" if include_pub_date else ""
    rss = (
        "<rss version='2.0'><channel><title>Tech Signal</title><item>"
        f"<title>{title}</title>"
        f"<link>{link}</link>"
        f"<description>{summary}</description>"
        f"{pub_tag}"
        "</item></channel></rss>"
    )
    ingest_resp = await async_client.post(
        f"/api/v1/sources/{source_id}/ingest",
        headers=headers,
        json={"idempotency_key": f"res-{uuid.uuid4().hex[:8]}", "raw_content": rss},
    )
    assert ingest_resp.status_code == 201

    feed_resp = await async_client.get("/api/v1/discoveries?limit=20", headers=headers)
    assert feed_resp.status_code == 200
    items = feed_resp.json()["items"]
    matched = [item for item in items if item["title"] == title]
    assert len(matched) >= 1
    return str(matched[0]["id"])


@pytest.mark.anyio
async def test_research_citations_and_verification_statuses_single_source_without_arch(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    """Single-source discovery without architecture details produces verified/unverified claims."""
    disc_id = await _ingest_discovery(
        async_client,
        owner_auth_headers,
        title="Minimalist Model 0.9",
        summary="Minimalist Model 0.9 is now available for early evaluation.",
        link="https://example.com/minimalist-model",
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

    # Sources (citations) must include the primary source URL and verification status
    assert len(report["sources"]) >= 1
    primary_source = report["sources"][0]
    assert primary_source["url"] == "https://example.com/minimalist-model"
    assert primary_source["verification_status"] in {
        "verified",
        "partially_verified",
        "unverified",
    }

    # Claims must cover verified/partially_verified facts AND unverified gaps
    claim_statuses = {claim["verification_status"] for claim in report["claims"]}
    assert "unverified" in claim_statuses
    assert "partially_verified" in claim_statuses
    assert len(report["unverified_claims"]) >= 1
    assert any(
        "corroboration" in item["statement"].lower() or "architecture" in item["statement"].lower()
        for item in report["unverified_claims"]
    )
    assert report["approval_status"] == "pending"


@pytest.mark.anyio
async def test_research_followup_approval_and_workspace_isolation(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    """Follow-up research, report approval, and cross-workspace isolation work end-to-end."""
    _, seed_info = seeded_db
    editor_id = seed_info["editor_id"]
    other_ws_id = seed_info["workspace_other_id"]
    assert isinstance(editor_id, uuid.UUID)
    assert isinstance(other_ws_id, uuid.UUID)

    other_token = create_access_token(editor_id, workspace_id=other_ws_id, settings=test_settings)
    other_headers = {
        "Authorization": f"Bearer {other_token}",
        "X-Workspace-ID": str(other_ws_id),
    }

    disc_id = await _ingest_discovery(
        async_client,
        owner_auth_headers,
        title="NeuroGraph Engine 3.1",
        summary=(
            "NeuroGraph Engine 3.1 introduces a distributed graph runtime architecture "
            "with deterministic memory bounds."
        ),
        link="https://example.com/neurograph-3-1",
        include_pub_date=True,
    )

    # Start initial research
    start_resp = await async_client.post(
        "/api/v1/research",
        headers=owner_auth_headers,
        json={"discovery_event_id": disc_id},
    )
    assert start_resp.status_code == 202
    job_id = start_resp.json()["id"]

    # Follow-up research with focus prompt
    followup_resp = await async_client.post(
        f"/api/v1/research/{job_id}/follow-up",
        headers=owner_auth_headers,
        json={"focus_prompt": "Compare memory bounds and latency guarantees"},
    )
    assert followup_resp.status_code == 202
    followup_job_id = followup_resp.json()["id"]

    followup_report_resp = await async_client.get(
        f"/api/v1/research/{followup_job_id}/report",
        headers=owner_auth_headers,
    )
    assert followup_report_resp.status_code == 200
    followup_report = followup_report_resp.json()
    assert any("Compare memory bounds" in claim["statement"] for claim in followup_report["claims"])
    assert followup_report["architecture"] is not None

    # Approve report
    approve_resp = await async_client.post(
        f"/api/v1/research/{followup_job_id}/report/approve",
        headers=owner_auth_headers,
        json={"decision": "approved", "notes": "Citations verified for script studio."},
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["approval_status"] == "approved"
    assert approved["approval_notes"] == "Citations verified for script studio."
    assert approved["approved_at"] is not None

    # Other workspace cannot access or approve the report
    forbidden_report = await async_client.get(
        f"/api/v1/research/{followup_job_id}/report",
        headers=other_headers,
    )
    assert forbidden_report.status_code == 404

    forbidden_approve = await async_client.post(
        f"/api/v1/research/{followup_job_id}/report/approve",
        headers=other_headers,
        json={"decision": "approved"},
    )
    assert forbidden_approve.status_code == 404
