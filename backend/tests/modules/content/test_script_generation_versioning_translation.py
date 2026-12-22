from __future__ import annotations

import uuid

import httpx
import pytest
from app.core.config import Settings
from app.modules.content.models import ScriptScene, ScriptVersion
from app.modules.identity import create_access_token
from sqlalchemy.orm import Session, sessionmaker


async def _seed_research_report(
    async_client: httpx.AsyncClient,
    headers: dict[str, str],
) -> tuple[str, str]:
    src_resp = await async_client.post(
        "/api/v1/sources",
        headers=headers,
        json={
            "name": f"Content Module Source {uuid.uuid4().hex[:6]}",
            "connector_type": "rss",
            "endpoint_url": f"https://example.com/content-mod-{uuid.uuid4().hex[:6]}.xml",
            "poll_interval_seconds": 300,
        },
    )
    assert src_resp.status_code == 201
    source_id = src_resp.json()["id"]

    rss = (
        "<rss version='2.0'><channel><title>AI Systems</title><item>"
        "<title>Deterministic Runtime 4.0</title>"
        f"<link>https://example.com/runtime-{uuid.uuid4().hex[:6]}</link>"
        "<description>"
        "Deterministic Runtime 4.0 cuts cold-start latency by 45% with typed DAGs."
        "</description>"
        "<pubDate>Tue, 22 Dec 2026 08:00:00 GMT</pubDate>"
        "</item></channel></rss>"
    )
    ingest_resp = await async_client.post(
        f"/api/v1/sources/{source_id}/ingest",
        headers=headers,
        json={"idempotency_key": f"modcnt-{uuid.uuid4().hex[:8]}", "raw_content": rss},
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
async def test_script_generation_creates_normalized_scenes_and_initial_version(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    """Generating a script persists structured sections, normalized scenes, and version 1."""
    session_factory, _ = seeded_db
    disc_id, report_id = await _seed_research_report(async_client, owner_auth_headers)

    proj_resp = await async_client.post(
        "/api/v1/content/projects",
        headers=owner_auth_headers,
        json={
            "title": "Deterministic Runtime Overview",
            "topic": "Deterministic Runtime 4.0",
            "research_report_id": report_id,
            "discovery_event_id": disc_id,
            "audience": "platform engineers",
            "language": "en",
            "tone": "technical",
            "video_format": "explainer",
            "duration_seconds": 180,
            "platform": "youtube",
            "content_category": "architecture",
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    gen_resp = await async_client.post(
        f"/api/v1/content/projects/{project_id}/scripts",
        headers=owner_auth_headers,
        json={"focus_instructions": "Highlight cold-start latency gains"},
    )
    assert gen_resp.status_code == 201
    script = gen_resp.json()
    script_uuid = uuid.UUID(script["id"])

    assert script["current_version_number"] == 1
    assert script["is_translation"] is False
    assert script["approval_status"] == "pending"
    assert len(script["scenes"]) >= 3
    assert script["hook"]
    assert script["introduction"]
    assert script["visual_instructions"]
    assert script["subtitle_text"]
    assert script["conclusion"]
    assert script["call_to_action"]

    with session_factory() as db:
        scene_rows = (
            db.query(ScriptScene)
            .filter(ScriptScene.script_id == script_uuid)
            .order_by(ScriptScene.scene_number.asc())
            .all()
        )
        assert len(scene_rows) == len(script["scenes"])
        assert [row.scene_number for row in scene_rows] == list(range(1, len(scene_rows) + 1))

        versions = db.query(ScriptVersion).filter(ScriptVersion.script_id == script_uuid).all()
        assert len(versions) == 1
        assert versions[0].version_number == 1
        assert versions[0].change_type == "initial_generation"


@pytest.mark.anyio
async def test_script_versioning_manual_edit_and_section_regeneration(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    """Manual edits and section/scene regenerations increment immutable version snapshots."""
    proj_resp = await async_client.post(
        "/api/v1/content/projects",
        headers=owner_auth_headers,
        json={
            "topic": "Typed DAG Pipelines",
            "audience": "backend engineers",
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
    v1 = gen_resp.json()
    script_id = v1["id"]

    # Version 2: manual edit
    patch_resp = await async_client.patch(
        f"/api/v1/content/scripts/{script_id}",
        headers=owner_auth_headers,
        json={
            "hook": "Edited hook: why typed DAGs eliminate silent runtime bugs.",
            "change_summary": "Tightened opening hook",
        },
    )
    assert patch_resp.status_code == 200
    v2 = patch_resp.json()
    assert v2["current_version_number"] == 2
    assert v2["hook"] == "Edited hook: why typed DAGs eliminate silent runtime bugs."

    # Version 3: single-scene regeneration preserves other scenes
    scene1_before = v2["scenes"][0]["narration"]
    regen_scene_resp = await async_client.post(
        f"/api/v1/content/scripts/{script_id}/regenerate",
        headers=owner_auth_headers,
        json={
            "section": "scenes",
            "scene_number": 2,
            "instructions": "Add a concrete schema validation example",
        },
    )
    assert regen_scene_resp.status_code == 200
    v3 = regen_scene_resp.json()
    assert v3["current_version_number"] == 3
    assert v3["scenes"][0]["narration"] == scene1_before
    assert "schema validation" in v3["scenes"][1]["narration"]

    # Version 4: conclusion regeneration with tone override
    regen_conc_resp = await async_client.post(
        f"/api/v1/content/scripts/{script_id}/regenerate",
        headers=owner_auth_headers,
        json={
            "section": "conclusion",
            "instructions": "Summarize key deployment takeaways",
            "tone": "executive",
        },
    )
    assert regen_conc_resp.status_code == 200
    v4 = regen_conc_resp.json()
    assert v4["current_version_number"] == 4
    assert v4["tone"] == "executive"
    assert "deployment takeaways" in v4["conclusion"]

    versions_resp = await async_client.get(
        f"/api/v1/content/scripts/{script_id}/versions",
        headers=owner_auth_headers,
    )
    assert versions_resp.status_code == 200
    versions = versions_resp.json()
    assert [v["version_number"] for v in versions] == [4, 3, 2, 1]
    assert versions[0]["change_type"] == "section_regeneration"
    assert versions[0]["changed_section"] == "conclusion"
    assert versions[1]["changed_section"] == "scenes"
    assert versions[2]["change_type"] == "manual_edit"
    assert versions[3]["change_type"] == "initial_generation"


@pytest.mark.anyio
async def test_script_translation_linking_approval_and_tenant_isolation(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    """Translating a script creates a linked child script, syncs scenes, and enforces isolation."""
    session_factory, seed_info = seeded_db
    editor_id = seed_info["editor_id"]
    other_ws_id = seed_info["workspace_other_id"]
    assert isinstance(editor_id, uuid.UUID)
    assert isinstance(other_ws_id, uuid.UUID)
    other_token = create_access_token(editor_id, workspace_id=other_ws_id, settings=test_settings)
    other_headers = {
        "Authorization": f"Bearer {other_token}",
        "X-Workspace-ID": str(other_ws_id),
    }

    proj_resp = await async_client.post(
        "/api/v1/content/projects",
        headers=owner_auth_headers,
        json={
            "topic": "Zero-Copy Serialization",
            "audience": "systems engineers",
            "language": "en",
            "tone": "technical",
            "video_format": "deep_dive",
            "duration_seconds": 180,
            "platform": "youtube",
            "content_category": "engineering",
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
    parent_script = gen_resp.json()
    parent_id = parent_script["id"]

    # Translate into French and Spanish
    fr_resp = await async_client.post(
        f"/api/v1/content/scripts/{parent_id}/translate",
        headers=owner_auth_headers,
        json={"target_language": "fr"},
    )
    assert fr_resp.status_code == 201
    fr_script = fr_resp.json()
    assert fr_script["parent_script_id"] == parent_id
    assert fr_script["is_translation"] is True
    assert fr_script["language"] == "fr"
    assert "[Français]" in fr_script["title"]
    assert len(fr_script["scenes"]) == len(parent_script["scenes"])

    es_resp = await async_client.post(
        f"/api/v1/content/scripts/{parent_id}/translate",
        headers=owner_auth_headers,
        json={"target_language": "es"},
    )
    assert es_resp.status_code == 201
    es_script = es_resp.json()
    assert es_script["language"] == "es"

    # Normalized scenes exist for translated script
    with session_factory() as db:
        fr_scenes = (
            db.query(ScriptScene).filter(ScriptScene.script_id == uuid.UUID(fr_script["id"])).all()
        )
        assert len(fr_scenes) == len(fr_script["scenes"])

    # Parent script tracks both translations
    parent_after = await async_client.get(
        f"/api/v1/content/scripts/{parent_id}",
        headers=owner_auth_headers,
    )
    assert parent_after.status_code == 200
    translation_ids = parent_after.json()["translation_ids"]
    assert fr_script["id"] in translation_ids
    assert es_script["id"] in translation_ids

    # Approve parent script
    approve_resp = await async_client.post(
        f"/api/v1/content/scripts/{parent_id}/approve",
        headers=owner_auth_headers,
        json={"status": "approved", "notes": "Approved for production"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["approval_status"] == "approved"
    assert approve_resp.json()["approved_at"] is not None

    # Tenant isolation on script, versions, and translation endpoints
    assert (
        await async_client.get(f"/api/v1/content/scripts/{parent_id}", headers=other_headers)
    ).status_code == 404
    assert (
        await async_client.get(
            f"/api/v1/content/scripts/{parent_id}/versions", headers=other_headers
        )
    ).status_code == 404
    assert (
        await async_client.post(
            f"/api/v1/content/scripts/{parent_id}/translate",
            headers=other_headers,
            json={"target_language": "de"},
        )
    ).status_code == 404
