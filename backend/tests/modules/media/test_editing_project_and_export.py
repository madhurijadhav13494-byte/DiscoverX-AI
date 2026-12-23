from __future__ import annotations

import uuid

import httpx
import pytest
from app.modules.billing.models import BillingUsageRecord
from app.modules.content.models import ContentProject, Script
from app.modules.videos.models import VideoJob
from app.workers.video_tasks import (
    estimate_project_rerender_credits,
    rerender_edited_video_project,
)
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker


def _seed_approved_script(
    session_factory: sessionmaker[Session],
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> uuid.UUID:
    with session_factory() as db:
        project = ContentProject(
            workspace_id=workspace_id,
            created_by_user_id=user_id,
            title="Editing Persistence Project",
            topic="Editing Studio Persistence",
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
            title="Editing Persistence Script",
            language="en",
            hook="Hook line for editing studio.",
            introduction="Intro line.",
            visual_instructions="Studio setup",
            subtitle_text="Subtitle line.",
            conclusion="Conclusion line.",
            call_to_action="Subscribe!",
            duration_seconds=30,
            approval_status="approved",
            scenes=[
                {
                    "scene_number": 1,
                    "title": "Opening Hook",
                    "narration": "Hook line for editing studio.",
                    "visual_instructions": "Studio setup",
                    "duration_seconds": 15,
                },
                {
                    "scene_number": 2,
                    "title": "Call to Action",
                    "narration": "Subscribe!",
                    "visual_instructions": "CTA card",
                    "duration_seconds": 15,
                },
            ],
        )
        db.add(script)
        db.commit()
        db.refresh(script)
        return script.id


def test_estimate_project_rerender_credits_scales_with_provider_and_ratios() -> None:
    single_template = estimate_project_rerender_credits(
        render_provider="template",
        aspect_ratios=["16:9"],
        total_duration_seconds=30,
    )
    multi_template = estimate_project_rerender_credits(
        render_provider="template",
        aspect_ratios=["16:9", "9:16", "1:1"],
        total_duration_seconds=30,
    )
    genai_estimate = estimate_project_rerender_credits(
        render_provider="generative_ai",
        aspect_ratios=["16:9", "9:16"],
        total_duration_seconds=90,
    )

    assert single_template["estimated_credits"] > 0
    assert multi_template["estimated_credits"] > single_template["estimated_credits"]
    assert genai_estimate["estimated_credits"] > multi_template["estimated_credits"]
    assert genai_estimate["estimated_cost_usd"] > single_template["estimated_cost_usd"]


@pytest.mark.anyio
async def test_editing_project_persistence_rerender_credit_estimation_and_export(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))
    script_id = _seed_approved_script(session_factory, workspace_id=ws_id, user_id=user_id)

    gen_resp = await async_client.post(
        "/api/v1/videos/generate",
        headers=owner_auth_headers,
        json={"script_id": str(script_id), "aspect_ratios": ["16:9"]},
    )
    assert gen_resp.status_code == 202
    job_id = gen_resp.json()["id"]

    custom_vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:15.000\nPersisted custom subtitle\n"
    patch_resp = await async_client.patch(
        f"/api/v1/videos/{job_id}/project",
        headers=owner_auth_headers,
        json={
            "title": "Persisted Studio Cut",
            "aspect_ratios": ["16:9", "9:16", "1:1"],
            "subtitles_vtt": custom_vtt,
            "branding": {
                "brand_name": "DiscoverX Pro",
                "primary_color": "#0F172A",
                "watermark_text": "DiscoverX Pro",
                "voice_profile": "neural-en-warm",
                "background_audio_track": "upbeat_tech",
                "include_subtitles": True,
            },
            "scenes": [
                {
                    "scene_number": 1,
                    "title": "Persisted Scene 1",
                    "narration": "Updated narration for scene 1.",
                    "duration_seconds": 20,
                    "transition": "slide_left",
                }
            ],
        },
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    assert patched["title"] == "Persisted Studio Cut"
    assert patched["estimated_credits"] > 0
    assert patched["estimated_cost_usd"] > 0

    # Reload via GET /project to verify full persistence
    get_resp = await async_client.get(
        f"/api/v1/videos/{job_id}/project",
        headers=owner_auth_headers,
    )
    assert get_resp.status_code == 200
    loaded = get_resp.json()
    assert loaded["title"] == "Persisted Studio Cut"
    assert loaded["subtitles_vtt"] == custom_vtt
    assert loaded["branding_config"]["brand_name"] == "DiscoverX Pro"
    assert loaded["branding_config"]["voice_profile"] == "neural-en-warm"
    assert loaded["scene_plan"][0]["title"] == "Persisted Scene 1"
    assert loaded["scene_plan"][0]["transition"] == "slide_left"
    assert set(loaded["aspect_ratios"]) == {"16:9", "9:16", "1:1"}

    # Re-render from the edited project via HTTP endpoint and worker helper
    render_resp = await async_client.post(
        f"/api/v1/videos/{job_id}/project/render",
        headers=owner_auth_headers,
        json={"aspect_ratios": ["16:9", "9:16", "1:1"]},
    )
    assert render_resp.status_code == 200
    rendered_payload = render_resp.json()
    assert rendered_payload["status"] == "completed"
    assert rendered_payload["validation_status"] == "passed"
    assert len(rendered_payload["render_outputs"]) == 3

    # Re-render from the edited project via worker helper
    with session_factory() as db:
        rendered_job, estimate = rerender_edited_video_project(
            db,
            workspace_id=ws_id,
            job_id=uuid.UUID(job_id),
            user_id=user_id,
            aspect_ratios=["16:9", "9:16", "1:1"],
        )
        assert rendered_job.status == "completed"
        assert rendered_job.validation_status == "passed"
        assert estimate["estimated_credits"] > 0
        txs = db.scalars(
            select(BillingUsageRecord).where(BillingUsageRecord.resource_id == job_id)
        ).all()
        assert len(txs) >= 1

    # Export and download all 3 aspect ratios
    for ratio in ("16:9", "9:16", "1:1"):
        exp = await async_client.post(
            f"/api/v1/videos/{job_id}/export",
            headers=owner_auth_headers,
            json={"aspect_ratio": ratio},
        )
        assert exp.status_code == 200
        exp_data = exp.json()
        assert exp_data["aspect_ratio"] == ratio
        assert exp_data["filename"].endswith(".mp4")

        dl = await async_client.get(
            f"/api/v1/videos/{job_id}/download?aspect_ratio={ratio}",
            headers=owner_auth_headers,
        )
        assert dl.status_code == 200
        assert b"ftyp" in dl.content[:32]
        assert b"moov" in dl.content


@pytest.mark.anyio
async def test_editing_project_blocks_rerender_while_active(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))
    script_id = _seed_approved_script(session_factory, workspace_id=ws_id, user_id=user_id)

    with session_factory() as db:
        active_job = VideoJob(
            workspace_id=ws_id,
            script_id=script_id,
            created_by_user_id=user_id,
            title="Active Rendering Job",
            status="rendering",
            render_provider="template",
            aspect_ratios=["16:9"],
            branding_config={},
            scene_plan=[],
            total_duration_seconds=15,
        )
        db.add(active_job)
        db.commit()
        db.refresh(active_job)

        from app.core.errors import ConflictError

        with pytest.raises(ConflictError):
            rerender_edited_video_project(
                db,
                workspace_id=ws_id,
                job_id=active_job.id,
            )
