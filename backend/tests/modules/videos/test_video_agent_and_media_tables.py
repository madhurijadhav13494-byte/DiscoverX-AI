from __future__ import annotations

import uuid

import httpx
import pytest
from app.agents.video import run_video_graph
from app.core.errors import AppError
from app.modules.content.models import ContentProject, Script
from app.modules.videos.models import GeneratedVideo, MediaAsset
from sqlalchemy.orm import Session, sessionmaker


def test_video_agent_graph_plans_scenes_media_tts_subtitles_and_branding() -> None:
    script = Script(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        content_project_id=uuid.uuid4(),
        title="AI Video Agent Pipeline",
        language="en",
        hook="Stop editing videos manually.",
        introduction="Here is how our video agent builds scenes.",
        subtitle_text="Scene 1 narration. Scene 2 narration.",
        conclusion="Ship faster with automated branding.",
        call_to_action="Subscribe for more.",
        visual_instructions="Developer workstation and cloud architecture",
        duration_seconds=40,
        scenes=[
            {
                "scene_number": 1,
                "title": "Hook",
                "narration": "Stop editing videos manually.",
                "visual_instructions": "Developer workstation terminal",
                "duration_seconds": 15,
            },
            {
                "scene_number": 2,
                "title": "Architecture",
                "narration": "Our pipeline selects licensed stock and approved AI images.",
                "visual_instructions": "Cloud architecture diagram",
                "duration_seconds": 25,
            },
        ],
    )

    result = run_video_graph(
        script=script,
        branding_config={
            "brand_name": "DiscoverX",
            "primary_color": "#0ea5e9",
            "font_family": "Space Grotesk",
            "voice_profile": "neural-en-warm",
            "include_subtitles": True,
            "include_background_audio": True,
            "background_audio_track": "synthwave-cc0",
            "transition_style": "dissolve",
        },
    )

    assert result["model_name"] == "video-agent-v1"
    assert result["total_duration_seconds"] == 40
    assert len(result["scene_plan"]) == 2
    assert len(result["selected_assets"]) == 2
    assert all(s["transition"] == "dissolve" for s in result["scene_plan"])
    assert all(a["is_licensed"] and a["copyright_cleared"] for a in result["selected_assets"])
    assert result["voiceover_metadata"]["voice_profile"] == "neural-en-warm"
    assert result["voiceover_metadata"]["background_audio_track"] == "synthwave-cc0"
    assert "WEBVTT" in result["subtitles_vtt"]
    assert "Stop editing videos manually." in result["subtitles_srt"]
    assert result["branding_summary"]["brand_name"] == "DiscoverX"
    assert result["branding_summary"]["transitions_applied"] == ["dissolve", "dissolve"]


def test_video_agent_rejects_unlicensed_media_override() -> None:
    script = Script(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        content_project_id=uuid.uuid4(),
        title="Unlicensed Test",
        language="en",
        hook="Hook",
        introduction="Intro",
        visual_instructions="Visual",
        subtitle_text="Body",
        conclusion="Conclusion",
        call_to_action="CTA",
        duration_seconds=30,
        scenes=[],
    )

    with pytest.raises(AppError) as exc_info:
        run_video_graph(
            script=script,
            asset_overrides=[
                {
                    "scene_number": 1,
                    "asset_type": "licensed_stock_video",
                    "source_provider": "unknown",
                    "title": "Uncleared Clip",
                    "media_url": "https://example.com/bad.mp4",
                    "license_type": "all_rights_reserved",
                    "is_licensed": False,
                    "copyright_cleared": False,
                    "approved_for_use": False,
                }
            ],
        )
    assert exc_info.value.code == "UNLICENSED_MEDIA_REJECTED"


@pytest.mark.anyio
async def test_video_generation_persists_media_assets_and_generated_videos(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))

    with session_factory() as db:
        project = ContentProject(
            workspace_id=ws_id,
            created_by_user_id=user_id,
            title="Video Persistence Project",
            topic="Media Assets & Generated Videos",
            audience="creators",
            language="en",
            tone="educational",
            video_format="short",
            duration_seconds=30,
            platform="youtube",
            content_category="tech",
            status="draft",
        )
        db.add(project)
        db.flush()
        script = Script(
            workspace_id=ws_id,
            content_project_id=project.id,
            created_by_user_id=user_id,
            title="Persisted Video Script",
            language="en",
            hook="Hook line.",
            introduction="Intro line.",
            visual_instructions="Developer terminal",
            subtitle_text="Body line.",
            conclusion="Conclusion line.",
            call_to_action="Subscribe now.",
            duration_seconds=30,
            approval_status="approved",
            scenes=[
                {
                    "scene_number": 1,
                    "title": "Hook",
                    "narration": "Hook line.",
                    "visual_instructions": "Developer terminal",
                    "duration_seconds": 15,
                },
                {
                    "scene_number": 2,
                    "title": "CTA",
                    "narration": "Subscribe now.",
                    "visual_instructions": "Subscribe CTA",
                    "duration_seconds": 15,
                },
            ],
        )
        db.add(script)
        db.commit()
        db.refresh(script)
        script_id = str(script.id)

    res = await async_client.post(
        "/api/v1/videos/generate",
        headers=owner_auth_headers,
        json={
            "script_id": script_id,
            "render_provider": "template",
            "aspect_ratios": ["16:9", "9:16"],
        },
    )
    assert res.status_code == 202
    job_id = uuid.UUID(res.json()["id"])

    with session_factory() as db:
        media_rows = db.query(MediaAsset).filter_by(video_job_id=job_id).all()
        assert len(media_rows) == 2
        assert all(m.is_licensed and m.copyright_cleared for m in media_rows)

        gen_rows = db.query(GeneratedVideo).filter_by(video_job_id=job_id).all()
        assert len(gen_rows) == 2
        assert {g.aspect_ratio for g in gen_rows} == {"16:9", "9:16"}
