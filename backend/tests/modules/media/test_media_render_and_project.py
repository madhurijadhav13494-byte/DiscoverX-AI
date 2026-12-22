from __future__ import annotations

import uuid
from pathlib import Path

import httpx
import pytest
from app.modules.content.models import ContentProject, Script
from app.modules.videos.models import GeneratedVideo, VideoAsset, VideoJob
from app.workers.video_tasks import (
    build_ffmpeg_command,
    execute_ffmpeg_render_job,
    mark_render_job_failed,
)
from sqlalchemy.orm import Session, sessionmaker


def _seed_project_and_script(
    session_factory: sessionmaker[Session],
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> uuid.UUID:
    with session_factory() as db:
        project = ContentProject(
            workspace_id=workspace_id,
            created_by_user_id=user_id,
            title="Media Worker Test Project",
            topic="FFmpeg Multi-Aspect Rendering",
            audience="creators",
            language="en",
            tone="educational",
            video_format="explainer",
            duration_seconds=30,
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
            title="Approved Multi-Ratio Script",
            language="en",
            hook="Ship 9:16, 16:9, and 1:1 videos automatically.",
            introduction="FFmpeg render worker with validate-before-success.",
            visual_instructions="Developer workstation and cloud diagram",
            subtitle_text="Render once, export everywhere.",
            conclusion="Ready for publishing.",
            call_to_action="Subscribe now.",
            duration_seconds=30,
            approval_status="approved",
            scenes=[
                {
                    "scene_number": 1,
                    "title": "Hook",
                    "narration": "Ship 9:16, 16:9, and 1:1 videos automatically.",
                    "visual_instructions": "Developer workstation",
                    "duration_seconds": 15,
                },
                {
                    "scene_number": 2,
                    "title": "Outro",
                    "narration": "Subscribe now.",
                    "visual_instructions": "Subscribe CTA",
                    "duration_seconds": 15,
                },
            ],
        )
        db.add(script)
        db.commit()
        db.refresh(script)
        return script.id


def test_build_ffmpeg_command_supports_9_16_16_9_and_1_1(tmp_path: Path) -> None:
    cmd_16_9 = build_ffmpeg_command(
        output_path=tmp_path / "16x9.mp4",
        aspect_ratio="16:9",
        duration_seconds=15,
    )
    cmd_9_16 = build_ffmpeg_command(
        output_path=tmp_path / "9x16.mp4",
        aspect_ratio="9:16",
        duration_seconds=15,
    )
    cmd_1_1 = build_ffmpeg_command(
        output_path=tmp_path / "1x1.mp4",
        aspect_ratio="1:1",
        duration_seconds=15,
    )

    assert "1920x1080" in " ".join(cmd_16_9)
    assert "1080x1920" in " ".join(cmd_9_16)
    assert "1080x1080" in " ".join(cmd_1_1)
    assert "libx264" in cmd_16_9
    assert "aac" in cmd_16_9


@pytest.mark.anyio
async def test_ffmpeg_worker_validate_before_success_and_retry_on_failure(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))
    script_id = _seed_project_and_script(session_factory, workspace_id=ws_id, user_id=user_id)

    # 1. Trigger a job with simulated validation failure -> must fail before success
    fail_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=owner_auth_headers,
        json={
            "script_id": str(script_id),
            "aspect_ratios": ["9:16", "16:9", "1:1"],
            "simulate_validation_failure": True,
        },
    )
    assert fail_resp.status_code == 202
    failed_job_id = fail_resp.json()["id"]

    status_resp = await async_client.get(
        f"/api/v1/videos/{failed_job_id}/status",
        headers=owner_auth_headers,
    )
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["status"] == "failed"
    assert status_data["validation_status"] == "failed"
    assert status_data["can_rerun"] is True

    # Export must be blocked when validation failed
    blocked_export = await async_client.post(
        f"/api/v1/videos/{failed_job_id}/export",
        headers=owner_auth_headers,
        json={"aspect_ratio": "16:9"},
    )
    assert blocked_export.status_code == 409

    with session_factory() as db:
        gen_rows = db.query(GeneratedVideo).filter_by(video_job_id=uuid.UUID(failed_job_id)).all()
        assert len(gen_rows) == 0

    # 2. Retry the failed job via POST /api/v1/videos/{id}/retry -> succeeds
    retry_resp = await async_client.post(
        f"/api/v1/videos/{failed_job_id}/retry",
        headers=owner_auth_headers,
    )
    assert retry_resp.status_code == 202
    retry_data = retry_resp.json()
    retry_job_id = retry_data["id"]
    assert retry_data["retry_of_job_id"] == failed_job_id

    retry_status = await async_client.get(
        f"/api/v1/videos/{retry_job_id}/status",
        headers=owner_auth_headers,
    )
    assert retry_status.status_code == 200
    ok_data = retry_status.json()
    assert ok_data["status"] == "completed"
    assert ok_data["validation_status"] == "passed"
    assert {o["aspect_ratio"] for o in ok_data["render_outputs"]} == {"9:16", "16:9", "1:1"}

    # 3. Export & download 9:16 MP4
    export_resp = await async_client.post(
        f"/api/v1/videos/{retry_job_id}/export",
        headers=owner_auth_headers,
        json={"aspect_ratio": "9:16"},
    )
    assert export_resp.status_code == 200
    export_data = export_resp.json()
    assert export_data["aspect_ratio"] == "9:16"
    assert export_data["content_type"] == "video/mp4"

    dl_resp = await async_client.get(
        f"/api/v1/videos/{retry_job_id}/download?aspect_ratio=9:16",
        headers=owner_auth_headers,
    )
    assert dl_resp.status_code == 200
    assert dl_resp.headers["content-type"].startswith("video/mp4")
    assert b"ftyp" in dl_resp.content[:32]
    assert b"moov" in dl_resp.content


@pytest.mark.anyio
async def test_video_cancel_and_worker_direct_execution(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))
    script_id = _seed_project_and_script(session_factory, workspace_id=ws_id, user_id=user_id)

    with session_factory() as db:
        job = VideoJob(
            workspace_id=ws_id,
            script_id=script_id,
            created_by_user_id=user_id,
            title="Direct Worker Job",
            status="queued",
            render_provider="template",
            aspect_ratios=["16:9", "9:16", "1:1"],
            branding_config={"brand_name": "DiscoverX", "include_subtitles": True},
            scene_plan=[
                {
                    "scene_number": 1,
                    "title": "Hook",
                    "narration": "Direct worker test.",
                    "visual_instructions": "Studio",
                    "duration_seconds": 15,
                    "start_time_seconds": 0,
                    "end_time_seconds": 15,
                    "transition": "crossfade",
                    "asset_type": "licensed_stock_video",
                    "asset_title": "Studio clip",
                    "asset_source_provider": "pexels_cc0",
                    "asset_license_type": "Pexels-Free-License",
                    "copyright_cleared": True,
                }
            ],
            total_duration_seconds=15,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        job_id = job.id

    # Cancel queued job via API
    cancel_resp = await async_client.post(
        f"/api/v1/videos/{job_id}/cancel",
        headers=owner_auth_headers,
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    # Mark failed and execute worker directly on a fresh queued job
    with session_factory() as db:
        marked = mark_render_job_failed(db, job_id=job_id, error_message="Transient error")
        assert marked is not None
        assert marked.status == "failed"

        fresh_job = VideoJob(
            workspace_id=ws_id,
            script_id=script_id,
            created_by_user_id=user_id,
            title="Fresh Worker Job",
            status="queued",
            render_provider="template",
            aspect_ratios=["9:16", "16:9", "1:1"],
            branding_config={"brand_name": "DiscoverX", "include_subtitles": True},
            scene_plan=[
                {
                    "scene_number": 1,
                    "title": "Hook",
                    "narration": "Fresh worker test.",
                    "visual_instructions": "Studio",
                    "duration_seconds": 15,
                    "start_time_seconds": 0,
                    "end_time_seconds": 15,
                    "transition": "crossfade",
                    "asset_type": "licensed_stock_video",
                    "asset_title": "Studio clip",
                    "asset_source_provider": "pexels_cc0",
                    "asset_license_type": "Pexels-Free-License",
                    "copyright_cleared": True,
                }
            ],
            total_duration_seconds=15,
        )
        db.add(fresh_job)
        db.flush()
        db.add(
            VideoAsset(
                workspace_id=ws_id,
                video_job_id=fresh_job.id,
                scene_number=1,
                asset_type="licensed_stock_video",
                source_provider="pexels_cc0",
                external_asset_id="pexels-tech-001",
                title="Studio clip",
                media_url="https://assets.discoverx.ai/licensed/pexels-tech-001.mp4",
                license_type="Pexels-Free-License",
                is_licensed=True,
                copyright_cleared=True,
                approved_for_use=True,
            )
        )
        db.commit()
        db.refresh(fresh_job)

        executed = execute_ffmpeg_render_job(db, job_id=fresh_job.id)
        assert executed is not None
        assert executed.status == "completed"
        assert executed.validation_status == "passed"
        assert len(executed.render_outputs) == 3


@pytest.mark.anyio
async def test_persisted_editing_project_endpoints_scene_image_replace_and_render(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))
    script_id = _seed_project_and_script(session_factory, workspace_id=ws_id, user_id=user_id)

    gen_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=owner_auth_headers,
        json={
            "script_id": str(script_id),
            "aspect_ratios": ["16:9"],
        },
    )
    assert gen_resp.status_code == 202
    job_id = gen_resp.json()["id"]

    # GET /videos/{id}/project
    get_proj = await async_client.get(
        f"/api/v1/videos/{job_id}/project",
        headers=owner_auth_headers,
    )
    assert get_proj.status_code == 200
    proj_data = get_proj.json()
    assert proj_data["job_id"] == job_id
    assert len(proj_data["scene_plan"]) == 2

    # PATCH /videos/{id}/project
    patch_proj = await async_client.patch(
        f"/api/v1/videos/{job_id}/project",
        headers=owner_auth_headers,
        json={
            "title": "Edited Project Title",
            "aspect_ratios": ["16:9", "1:1"],
            "scenes": [{"scene_number": 1, "title": "Edited Scene 1"}],
        },
    )
    assert patch_proj.status_code == 200
    patched = patch_proj.json()
    assert patched["title"] == "Edited Project Title"
    assert patched["scene_plan"][0]["title"] == "Edited Scene 1"
    assert set(patched["aspect_ratios"]) == {"16:9", "1:1"}

    # Scene image replacement with licensed catalog ID
    replace_resp = await async_client.post(
        f"/api/v1/videos/{job_id}/project/scenes/1/image",
        headers=owner_auth_headers,
        json={"external_asset_id": "unsplash-arch-002"},
    )
    assert replace_resp.status_code == 200
    replaced = replace_resp.json()
    assert "Cloud architecture diagram" in replaced["scene_plan"][0]["asset_title"]
    assert replaced["scene_plan"][0]["copyright_cleared"] is True

    # Unlicensed override must be rejected
    bad_replace = await async_client.post(
        f"/api/v1/videos/{job_id}/project/scenes/1/image",
        headers=owner_auth_headers,
        json={
            "asset_override": {
                "scene_number": 1,
                "title": "Uncleared Image",
                "media_url": "https://example.com/uncleared.jpg",
                "asset_type": "licensed_stock_image",
                "source_provider": "unknown",
                "license_type": "all_rights_reserved",
                "is_licensed": False,
                "copyright_cleared": False,
                "approved_for_use": False,
            }
        },
    )
    assert bad_replace.status_code == 422

    # Render persisted editing project across all 3 aspect ratios
    render_resp = await async_client.post(
        f"/api/v1/videos/{job_id}/project/render",
        headers=owner_auth_headers,
        json={"aspect_ratios": ["9:16", "16:9", "1:1"]},
    )
    assert render_resp.status_code == 200
    rendered = render_resp.json()
    assert rendered["status"] == "completed"
    assert rendered["validation_status"] == "passed"
    assert {o["aspect_ratio"] for o in rendered["render_outputs"]} == {"9:16", "16:9", "1:1"}
