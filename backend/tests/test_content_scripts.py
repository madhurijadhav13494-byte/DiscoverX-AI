from __future__ import annotations

import uuid

import httpx
import pytest
from app.core.config import Settings
from app.modules.identity import create_access_token
from sqlalchemy.orm import Session, sessionmaker


async def _seed_completed_research_report(
    async_client: httpx.AsyncClient,
    headers: dict[str, str],
) -> tuple[str, str]:
    src_resp = await async_client.post(
        "/api/v1/sources",
        headers=headers,
        json={
            "name": f"Content Source {uuid.uuid4().hex[:6]}",
            "connector_type": "rss",
            "endpoint_url": f"https://example.com/content-{uuid.uuid4().hex[:6]}.xml",
            "poll_interval_seconds": 300,
        },
    )
    assert src_resp.status_code == 201
    source_id = src_resp.json()["id"]

    rss = (
        "<rss version='2.0'><channel><title>AI Feed</title><item>"
        "<title>Agentic Compiler 3.0 Release</title>"
        f"<link>https://example.com/docs/{uuid.uuid4().hex[:6]}</link>"
        "<description>"
        "Agentic Compiler 3.0 introduces deterministic multi-step verification."
        "</description>"
        "<pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate>"
        "</item></channel></rss>"
    )
    ingest_resp = await async_client.post(
        f"/api/v1/sources/{source_id}/ingest",
        headers=headers,
        json={"idempotency_key": f"cnt-{uuid.uuid4().hex[:6]}", "raw_content": rss},
    )
    assert ingest_resp.status_code == 201

    feed_resp = await async_client.get("/api/v1/discoveries?limit=10", headers=headers)
    assert feed_resp.status_code == 200
    disc_id = str(feed_resp.json()["items"][0]["id"])

    job_resp = await async_client.post(
        "/api/v1/research",
        headers=headers,
        json={"discovery_event_id": disc_id},
    )
    assert job_resp.status_code == 202
    job_id = job_resp.json()["id"]

    report_resp = await async_client.get(f"/api/v1/research/{job_id}/report", headers=headers)
    assert report_resp.status_code == 200
    return disc_id, str(report_resp.json()["id"])


@pytest.mark.anyio
async def test_script_generation_editing_regeneration_versions_and_translation(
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
    other_token = create_access_token(editor_id, workspace_id=other_ws_id, settings=test_settings)
    other_headers = {
        "Authorization": f"Bearer {other_token}",
        "X-Workspace-ID": str(other_ws_id),
    }

    disc_id, report_id = await _seed_completed_research_report(async_client, owner_auth_headers)

    # 1. Create content project from approved research report
    proj_resp = await async_client.post(
        "/api/v1/content/projects",
        headers=owner_auth_headers,
        json={
            "title": "Agentic Compiler 3.0 Deep Dive",
            "topic": "Agentic Compiler 3.0",
            "research_report_id": report_id,
            "discovery_event_id": disc_id,
            "audience": "staff engineers",
            "language": "es",
            "tone": "technical",
            "video_format": "deep_dive",
            "duration_seconds": 240,
            "platform": "youtube",
            "content_category": "architecture",
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    # 2. Generate script via POST /api/v1/content/projects/{id}/scripts
    gen_resp = await async_client.post(
        f"/api/v1/content/projects/{project_id}/scripts",
        headers=owner_auth_headers,
        json={"focus_instructions": "Emphasize deterministic verification"},
    )
    assert gen_resp.status_code == 201
    script = gen_resp.json()
    script_id = script["id"]

    assert script["content_project_id"] == project_id
    assert script["research_report_id"] == report_id
    assert script["language"] == "es"
    assert script["tone"] == "technical"
    assert script["current_version_number"] == 1
    assert script["is_translation"] is False
    assert script["title"]
    assert "¿Sabías que" in script["hook"]
    assert script["introduction"]
    assert len(script["scenes"]) >= 3
    assert script["visual_instructions"]
    assert script["subtitle_text"]
    assert script["conclusion"]
    assert script["call_to_action"]

    # 3. Edit script via PATCH /api/v1/content/scripts/{id}
    patch_resp = await async_client.patch(
        f"/api/v1/content/scripts/{script_id}",
        headers=owner_auth_headers,
        json={
            "hook": "Custom edited hook for Agentic Compiler 3.0",
            "change_summary": "Sharpened opening hook",
        },
    )
    assert patch_resp.status_code == 200
    edited = patch_resp.json()
    assert edited["current_version_number"] == 2
    assert edited["hook"] == "Custom edited hook for Agentic Compiler 3.0"

    # 4. Regenerate single section via POST /api/v1/content/scripts/{id}/regenerate
    regen_resp = await async_client.post(
        f"/api/v1/content/scripts/{script_id}/regenerate",
        headers=owner_auth_headers,
        json={
            "section": "conclusion",
            "instructions": "Include callout to benchmark reproducibility",
            "tone": "executive",
        },
    )
    assert regen_resp.status_code == 200
    regenerated = regen_resp.json()
    assert regenerated["current_version_number"] == 3
    assert regenerated["tone"] == "executive"
    assert "benchmark reproducibility" in regenerated["conclusion"]

    # 5. Verify version history
    versions_resp = await async_client.get(
        f"/api/v1/content/scripts/{script_id}/versions",
        headers=owner_auth_headers,
    )
    assert versions_resp.status_code == 200
    versions = versions_resp.json()
    assert [v["version_number"] for v in versions] == [3, 2, 1]
    assert versions[0]["change_type"] == "section_regeneration"
    assert versions[0]["changed_section"] == "conclusion"
    assert versions[1]["change_type"] == "manual_edit"
    assert versions[2]["change_type"] == "initial_generation"

    # 6. Translate script via POST /api/v1/content/scripts/{id}/translate
    trans_resp = await async_client.post(
        f"/api/v1/content/scripts/{script_id}/translate",
        headers=owner_auth_headers,
        json={"target_language": "fr"},
    )
    assert trans_resp.status_code == 201
    translated = trans_resp.json()
    assert translated["parent_script_id"] == script_id
    assert translated["is_translation"] is True
    assert translated["language"] == "fr"
    assert "[Français]" in translated["title"]
    assert len(translated["scenes"]) == len(regenerated["scenes"])

    # Original script lists translation_ids
    orig_after = await async_client.get(
        f"/api/v1/content/scripts/{script_id}",
        headers=owner_auth_headers,
    )
    assert orig_after.status_code == 200
    assert translated["id"] in orig_after.json()["translation_ids"]

    # 7. Cross-workspace tenant isolation
    iso_resp = await async_client.get(
        f"/api/v1/content/scripts/{script_id}",
        headers=other_headers,
    )
    assert iso_resp.status_code == 404


@pytest.mark.anyio
async def test_manual_topic_script_generation_without_research_report(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    proj_resp = await async_client.post(
        "/api/v1/content/projects",
        headers=owner_auth_headers,
        json={
            "topic": "Zero-Copy Arrow IPC in Python",
            "audience": "data engineers",
            "language": "en",
            "tone": "educational",
            "video_format": "short",
            "duration_seconds": 60,
            "platform": "linkedin",
            "content_category": "tutorial",
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    gen_resp = await async_client.post(
        f"/api/v1/content/projects/{project_id}/scripts",
        headers=owner_auth_headers,
        json={},
    )
    assert gen_resp.status_code == 201
    script = gen_resp.json()
    assert script["research_report_id"] is None
    assert script["language"] == "en"
    assert script["platform"] == "linkedin"
    assert len(script["scenes"]) == 3
    assert script["approval_status"] == "pending"

    # Per-scene regeneration (only scene 2 should change)
    scene1_before = script["scenes"][0]["narration"]
    regen_scene_resp = await async_client.post(
        f"/api/v1/content/scripts/{script['id']}/regenerate",
        headers=owner_auth_headers,
        json={
            "section": "scenes",
            "scene_number": 2,
            "instructions": "Include a concrete memory benchmark",
        },
    )
    assert regen_scene_resp.status_code == 200
    regen_script = regen_scene_resp.json()
    assert regen_script["current_version_number"] == 2
    assert regen_script["scenes"][0]["narration"] == scene1_before
    assert "memory benchmark" in regen_script["scenes"][1]["narration"]

    # Approve script
    approve_resp = await async_client.post(
        f"/api/v1/content/scripts/{script['id']}/approve",
        headers=owner_auth_headers,
        json={"status": "approved", "notes": "Ready for video generation."},
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["approval_status"] == "approved"
    assert approved["status"] == "approved"
    assert approved["approval_notes"] == "Ready for video generation."
    assert approved["approved_at"] is not None
