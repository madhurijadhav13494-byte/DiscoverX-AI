from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.main import create_app
from app.modules.identity import create_access_token
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


async def _seed_script(
    async_client: httpx.AsyncClient,
    headers: dict[str, str],
) -> str:
    proj_resp = await async_client.post(
        "/api/v1/content/projects",
        headers=headers,
        json={
            "title": "Video Pipeline Project",
            "topic": "Agentic Video Generation",
            "audience": "developers",
            "language": "en",
            "tone": "technical",
            "video_format": "explainer",
            "duration_seconds": 120,
            "platform": "youtube",
            "content_category": "tech_review",
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    script_resp = await async_client.post(
        f"/api/v1/content/projects/{project_id}/scripts",
        headers=headers,
        json={},
    )
    assert script_resp.status_code == 201
    return str(script_resp.json()["id"])


@pytest.mark.anyio
async def test_video_generation_full_flow_preview_export_and_history(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    script_id = await _seed_script(async_client, owner_auth_headers)

    gen_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=owner_auth_headers,
        json={
            "script_id": script_id,
            "aspect_ratios": ["16:9", "9:16", "1:1"],
            "branding": {
                "brand_name": "DiscoverX Studio",
                "include_subtitles": True,
                "include_background_audio": True,
            },
        },
    )
    assert gen_resp.status_code == 202
    job_data = gen_resp.json()
    job_id = job_data["id"]

    # Template-based rendering is default
    assert job_data["render_provider"] == "template"
    assert len(job_data["scene_plan"]) >= 2
    assert all(asset["is_licensed"] and asset["copyright_cleared"] for asset in job_data["assets"])

    # Poll status (BackgroundTasks executed inline in test environment)
    status_resp = await async_client.get(
        f"/api/v1/videos/{job_id}/status", headers=owner_auth_headers
    )
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["status"] == "completed"
    assert status_data["validation_status"] == "passed"
    assert len(status_data["render_outputs"]) == 3
    ratios = {item["aspect_ratio"] for item in status_data["render_outputs"]}
    assert ratios == {"16:9", "9:16", "1:1"}
    assert status_data["voiceover_metadata"]["audio_codec"] == "aac"
    assert "WEBVTT" in (status_data["subtitles_vtt"] or "")

    # Preview
    preview_resp = await async_client.get(
        f"/api/v1/videos/{job_id}/preview", headers=owner_auth_headers
    )
    assert preview_resp.status_code == 200
    preview_data = preview_resp.json()
    assert preview_data["job_id"] == job_id
    assert "16:9" in preview_data["stream_urls"]

    # Export MP4
    export_resp = await async_client.post(
        f"/api/v1/videos/{job_id}/export",
        headers=owner_auth_headers,
        json={"aspect_ratio": "9:16"},
    )
    assert export_resp.status_code == 200
    export_data = export_resp.json()
    assert export_data["content_type"] == "video/mp4"
    assert export_data["aspect_ratio"] == "9:16"
    assert export_data["size_bytes"] > 64

    # Download actual MP4 bytes and verify ftyp/moov/mdat atoms
    dl_resp = await async_client.get(export_data["download_url"], headers=owner_auth_headers)
    assert dl_resp.status_code == 200
    assert dl_resp.headers["content-type"] == "video/mp4"
    assert b"ftyp" in dl_resp.content[:24]
    assert b"moov" in dl_resp.content
    assert b"mdat" in dl_resp.content

    # Generation history
    history_resp = await async_client.get("/api/v1/videos", headers=owner_auth_headers)
    assert history_resp.status_code == 200
    assert any(item["id"] == job_id for item in history_resp.json())


@pytest.mark.anyio
async def test_unlicensed_media_rejected_and_validation_failure_rerunnable(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    script_id = await _seed_script(async_client, owner_auth_headers)

    # Unlicensed copyrighted asset must be rejected
    bad_asset_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=owner_auth_headers,
        json={
            "script_id": script_id,
            "asset_overrides": [
                {
                    "scene_number": 1,
                    "title": "Unlicensed Movie Clip",
                    "media_url": "https://example.com/unlicensed.mp4",
                    "is_licensed": False,
                    "copyright_cleared": False,
                    "approved_for_use": False,
                }
            ],
        },
    )
    assert bad_asset_resp.status_code == 422

    # Disabled generative_ai provider must be rejected when not enabled
    gen_ai_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=owner_auth_headers,
        json={
            "script_id": script_id,
            "render_provider": "generative_ai",
        },
    )
    assert gen_ai_resp.status_code == 422

    # Simulate validation failure -> job marked failed and re-runnable
    fail_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=owner_auth_headers,
        json={
            "script_id": script_id,
            "aspect_ratios": ["16:9"],
            "simulate_validation_failure": True,
        },
    )
    assert fail_resp.status_code == 202
    failed_id = fail_resp.json()["id"]

    status_resp = await async_client.get(
        f"/api/v1/videos/{failed_id}/status", headers=owner_auth_headers
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "failed"
    assert status_resp.json()["validation_status"] == "failed"
    assert status_resp.json()["can_rerun"] is True

    # Preview/export blocked on failed job
    prev_fail = await async_client.get(
        f"/api/v1/videos/{failed_id}/preview", headers=owner_auth_headers
    )
    assert prev_fail.status_code == 409

    # Re-run succeeds
    rerun_resp = await async_client.post(
        f"/api/v1/videos/{failed_id}/rerun", headers=owner_auth_headers
    )
    assert rerun_resp.status_code == 202
    rerun_id = rerun_resp.json()["id"]
    assert rerun_resp.json()["retry_of_job_id"] == failed_id

    rerun_status = await async_client.get(
        f"/api/v1/videos/{rerun_id}/status", headers=owner_auth_headers
    )
    assert rerun_status.status_code == 200
    assert rerun_status.json()["status"] == "completed"
    assert rerun_status.json()["validation_status"] == "passed"


@pytest.mark.anyio
async def test_video_job_cancel_and_workspace_isolation(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker, dict[str, Any]],
    test_settings: Settings,
) -> None:
    script_id = await _seed_script(async_client, owner_auth_headers)

    gen_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=owner_auth_headers,
        json={"script_id": script_id, "aspect_ratios": ["16:9"]},
    )
    assert gen_resp.status_code == 202
    job_id = gen_resp.json()["id"]

    # Completed job cannot be cancelled
    cancel_completed = await async_client.post(
        f"/api/v1/videos/{job_id}/cancel", headers=owner_auth_headers
    )
    assert cancel_completed.status_code == 409

    # Different workspace cannot access this job
    _, seed_info = seeded_db
    other_token = create_access_token(
        uuid.UUID(str(seed_info["editor_id"])),
        workspace_id=uuid.UUID(str(seed_info["workspace_other_id"])),
        settings=test_settings,
    )
    other_headers = {
        "Authorization": f"Bearer {other_token}",
        "X-Workspace-ID": str(seed_info["workspace_other_id"]),
    }

    isolated_resp = await async_client.get(f"/api/v1/videos/{job_id}/status", headers=other_headers)
    assert isolated_resp.status_code == 404


def test_generative_ai_provider_when_enabled(
    seeded_db: tuple[sessionmaker, dict[str, Any]],
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
) -> None:
    """Generative AI provider works when explicitly enabled in Settings."""
    session_local, _ = seeded_db
    cfg = test_settings.model_copy(
        update={
            "video_generative_provider_enabled": True,
            "video_generative_provider_name": "custom-gen-video-v2",
        }
    )
    app = create_app(cfg)

    def _override_db():
        with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: cfg

    with TestClient(app) as client:
        proj_resp = client.post(
            "/api/v1/content/projects",
            headers=owner_auth_headers,
            json={"title": "GenAI Video", "topic": "GenAI Video Topic"},
        )
        assert proj_resp.status_code == 201
        scr_resp = client.post(
            f"/api/v1/content/projects/{proj_resp.json()['id']}/scripts",
            headers=owner_auth_headers,
            json={},
        )
        assert scr_resp.status_code == 201
        vid_resp = client.post(
            "/api/v1/videos/generate",
            headers=owner_auth_headers,
            json={
                "script_id": scr_resp.json()["id"],
                "render_provider": "generative_ai",
                "aspect_ratios": ["16:9"],
            },
        )
        assert vid_resp.status_code == 202
        assert vid_resp.json()["render_provider"] == "generative_ai"
        assert vid_resp.json()["model_name"] == "custom-gen-video-v2"
