from __future__ import annotations

import hashlib
import logging
import shutil
import subprocess
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError
from app.db.session import get_session_factory
from app.modules.billing.service import (
    OPERATION_CREDIT_COSTS,
    record_ai_usage,
)
from app.modules.content.models import Script
from app.modules.videos.models import GeneratedVideo, VideoJob
from app.modules.videos.renderer import (
    ASPECT_RATIO_DIMENSIONS,
    build_mp4_bytes,
    synthesize_voiceover_and_subtitles,
    validate_rendered_outputs,
)
from app.modules.videos.service import (
    _get_job_for_workspace,
    _store_mp4_object,
    rerun_video_job,
)
from app.workers.base import BaseJobTask
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

SUPPORTED_ASPECT_RATIOS: tuple[str, ...] = ("9:16", "16:9", "1:1")
RERUNNABLE_STATUSES: frozenset[str] = frozenset({"failed", "cancelled", "completed"})
ACTIVE_RENDER_STATUSES: frozenset[str] = frozenset(
    {"queued", "planning", "rendering", "validating"}
)


def estimate_project_rerender_credits(
    *,
    render_provider: str,
    aspect_ratios: list[str] | None,
    total_duration_seconds: int,
) -> dict[str, Any]:
    """Estimate credits and USD cost for re-rendering an edited video project."""
    op_type = (
        "video_generation_generative_ai"
        if render_provider == "generative_ai"
        else "video_generation_template"
    )
    base_credits = int(OPERATION_CREDIT_COSTS[op_type])
    unique_ratios = list(dict.fromkeys(aspect_ratios or ["16:9"]))
    extra_ratios = max(0, len(unique_ratios) - 1)
    duration_minutes = max(1, (max(1, int(total_duration_seconds or 15)) + 59) // 60)
    estimated_credits = (base_credits * duration_minutes) + (extra_ratios * 2)
    per_ratio_usd = 0.05 if render_provider == "template" else 0.45
    estimated_cost_usd = round(per_ratio_usd * max(1, len(unique_ratios)) * duration_minutes, 4)
    return {
        "operation_type": op_type,
        "base_credits": base_credits,
        "aspect_ratio_count": len(unique_ratios),
        "duration_minutes": duration_minutes,
        "estimated_credits": estimated_credits,
        "estimated_cost_usd": estimated_cost_usd,
    }


def build_ffmpeg_command(
    *,
    output_path: Path,
    aspect_ratio: str,
    duration_seconds: int,
    primary_color: str = "#1D4ED8",
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """Build a deterministic FFmpeg render command for 9:16, 16:9, or 1:1 MP4 output."""
    if aspect_ratio not in ASPECT_RATIO_DIMENSIONS:
        raise ValueError(f"Unsupported aspect ratio: {aspect_ratio}")
    width, height = ASPECT_RATIO_DIMENSIONS[aspect_ratio]
    safe_duration = max(1, min(int(duration_seconds or 5), 600))
    hex_color = primary_color.lstrip("#")
    if len(hex_color) != 6:
        hex_color = "1D4ED8"

    return [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x{hex_color}:s={width}x{height}:d={safe_duration}:r=30",
        "-f",
        "lavfi",
        "-i",
        f"anullsrc=r=44100:cl=stereo:d={safe_duration}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        "-movflags",
        "+faststart",
        str(output_path),
    ]


def render_aspect_ratio_mp4(
    *,
    job_id: str,
    aspect_ratio: str,
    render_provider: str,
    duration_seconds: int,
    scene_plan: list[dict[str, Any]],
    branding: dict[str, Any],
    voiceover_metadata: dict[str, Any],
    subtitles_vtt: str,
    prefer_ffmpeg: bool = True,
) -> tuple[bytes, int, int, str]:
    """Render MP4 for target aspect ratio via FFmpeg when available, else ISO-BMFF builder."""
    if aspect_ratio not in ASPECT_RATIO_DIMENSIONS:
        raise ValueError(f"Unsupported aspect ratio: {aspect_ratio}")
    width, height = ASPECT_RATIO_DIMENSIONS[aspect_ratio]
    ffmpeg_bin = shutil.which("ffmpeg") if prefer_ffmpeg else None

    if ffmpeg_bin:
        with tempfile.TemporaryDirectory(prefix="discoverx-ffmpeg-") as tmpdir:
            out_path = Path(tmpdir) / f"{job_id}-{aspect_ratio.replace(':', 'x')}.mp4"
            cmd = build_ffmpeg_command(
                output_path=out_path,
                aspect_ratio=aspect_ratio,
                duration_seconds=duration_seconds,
                primary_color=str(branding.get("primary_color") or "#1D4ED8"),
                ffmpeg_bin=ffmpeg_bin,
            )
            try:
                proc = subprocess.run(
                    cmd,
                    check=True,
                    capture_output=True,
                    timeout=120,
                )
                _ = proc
                if out_path.exists() and out_path.stat().st_size > 64:
                    return out_path.read_bytes(), width, height, "ffmpeg"
            except (subprocess.SubprocessError, OSError) as exc:
                logger.warning(
                    "ffmpeg_render_failed_falling_back_to_isobmff",
                    extra={"job_id": job_id, "aspect_ratio": aspect_ratio, "error": str(exc)},
                )

    mp4_bytes, width, height = build_mp4_bytes(
        job_id=job_id,
        aspect_ratio=aspect_ratio,
        render_provider=render_provider,
        duration_seconds=duration_seconds,
        scene_plan=scene_plan,
        branding=branding,
        voiceover_metadata=voiceover_metadata,
        subtitles_vtt=subtitles_vtt,
    )
    return mp4_bytes, width, height, "template-isobmff"


def mark_render_job_failed(
    db: Session,
    *,
    job_id: uuid.UUID,
    error_message: str,
) -> VideoJob | None:
    """Persist a re-runnable failure state on a VideoJob."""
    job = db.scalar(select(VideoJob).where(VideoJob.id == job_id))
    if job is None:
        return None
    job.status = "failed"
    job.validation_status = "failed"
    job.error_message = error_message
    job.completed_at = datetime.now(UTC)
    db.commit()
    return job


def execute_ffmpeg_render_job(
    db: Session,
    *,
    job_id: uuid.UUID,
    settings: Settings | None = None,
) -> VideoJob | None:
    """Render 9:16, 16:9, 1:1 MP4s and validate every output before marking job completed."""
    cfg = settings or get_settings()
    job = db.scalar(
        select(VideoJob).options(selectinload(VideoJob.assets)).where(VideoJob.id == job_id)
    )
    if job is None:
        return None
    if job.status == "cancelled":
        return job

    script = db.scalar(select(Script).where(Script.id == job.script_id))
    if script is None:
        return mark_render_job_failed(
            db, job_id=job.id, error_message="Source script no longer exists"
        )

    job.status = "rendering"
    job.started_at = datetime.now(UTC)
    job.error_message = None
    db.commit()

    db.refresh(job)
    if job.status == "cancelled":
        return job

    branding = dict(job.branding_config or {})
    scene_plan = list(job.scene_plan or [])
    voiceover_meta, srt_text, vtt_text = synthesize_voiceover_and_subtitles(
        script, scene_plan, branding
    )
    job.voiceover_metadata = voiceover_meta
    job.subtitles_srt = srt_text if branding.get("include_subtitles", True) else None
    job.subtitles_vtt = vtt_text if branding.get("include_subtitles", True) else None

    job.status = "validating"
    db.commit()

    outputs_meta: list[dict[str, Any]] = []
    outputs_with_bytes: list[tuple[dict[str, Any], bytes]] = []
    for ratio in job.aspect_ratios or ["16:9"]:
        mp4_bytes, width, height, backend = render_aspect_ratio_mp4(
            job_id=str(job.id),
            aspect_ratio=ratio,
            render_provider=job.render_provider,
            duration_seconds=job.total_duration_seconds,
            scene_plan=scene_plan,
            branding=branding,
            voiceover_metadata=voiceover_meta,
            subtitles_vtt=job.subtitles_vtt or "",
        )
        ratio_slug = ratio.replace(":", "x")
        storage_key = f"videos/{job.workspace_id}/{job.id}/{ratio_slug}.mp4"
        filename = f"discoverx-{str(job.id)[:8]}-{ratio_slug}.mp4"
        sha256 = hashlib.sha256(mp4_bytes).hexdigest()
        meta = {
            "aspect_ratio": ratio,
            "width": width,
            "height": height,
            "storage_key": storage_key,
            "filename": filename,
            "size_bytes": len(mp4_bytes),
            "sha256": sha256,
            "duration_seconds": job.total_duration_seconds,
            "codec": "h264/aac",
            "content_type": "video/mp4",
            "renderer_backend": backend,
        }
        _store_mp4_object(storage_key, mp4_bytes, cfg)
        outputs_meta.append(meta)
        outputs_with_bytes.append((meta, mp4_bytes))

    assets_dicts = [
        {
            "is_licensed": a.is_licensed,
            "copyright_cleared": a.copyright_cleared,
            "approved_for_use": a.approved_for_use,
        }
        for a in job.assets
    ]
    passed, checks, err_msg = validate_rendered_outputs(
        outputs_with_bytes=outputs_with_bytes,
        assets=assets_dicts,
        voiceover_metadata=voiceover_meta,
        subtitles_vtt=job.subtitles_vtt,
        include_subtitles=bool(branding.get("include_subtitles", True)),
        simulate_validation_failure=job.simulate_validation_failure,
    )

    job.render_outputs = outputs_meta
    job.validation_checks = checks
    job.validation_status = "passed" if passed else "failed"
    job.error_message = err_msg
    job.status = "completed" if passed else "failed"
    job.completed_at = datetime.now(UTC)

    # Validate-before-success: only persist GeneratedVideo rows, charge credits, and notify on pass.
    if passed:
        for meta in outputs_meta:
            db.add(
                GeneratedVideo(
                    workspace_id=job.workspace_id,
                    video_job_id=job.id,
                    script_id=job.script_id,
                    title=job.title,
                    aspect_ratio=str(meta["aspect_ratio"]),
                    width=int(meta["width"]),
                    height=int(meta["height"]),
                    duration_seconds=int(meta["duration_seconds"]),
                    storage_key=str(meta["storage_key"]),
                    filename=str(meta["filename"]),
                    size_bytes=int(meta["size_bytes"]),
                    sha256=str(meta["sha256"]),
                    codec=str(meta["codec"]),
                    content_type=str(meta["content_type"]),
                    validation_status="passed",
                    render_provider=job.render_provider,
                )
            )
        op_type = (
            "video_generation_generative_ai"
            if job.render_provider == "generative_ai"
            else "video_generation_template"
        )
        record_ai_usage(
            db,
            workspace_id=job.workspace_id,
            user_id=job.created_by_user_id,
            operation_type=op_type,
            resource_id=str(job.id),
            model_name=job.model_name,
            input_tokens=0,
            output_tokens=0,
            credits_charged=OPERATION_CREDIT_COSTS[op_type],
            estimated_cost_usd=job.estimated_cost_usd,
            commit=False,
        )
        from app.modules.notifications.service import emit_notification

        emit_notification(
            db,
            event_type="video_completed",
            title="Video rendering completed",
            message="Your video has passed validation and is ready for preview and export.",
            user_id=job.created_by_user_id,
            workspace_id=job.workspace_id,
            action_url="/video-studio",
            metadata={"video_job_id": str(job.id), "render_provider": job.render_provider},
            commit=False,
        )
    db.commit()
    return _get_job_for_workspace(db, workspace_id=job.workspace_id, job_id=job.id)


def rerun_failed_video_job(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    job_id: uuid.UUID,
    settings: Settings | None = None,
) -> VideoJob:
    """Create a fresh re-runnable VideoJob from a failed, cancelled, or completed job."""
    original = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    if original.status not in RERUNNABLE_STATUSES:
        raise ConflictError(
            f"Cannot retry video job in '{original.status}' state; "
            "wait for completion or cancel first"
        )
    return rerun_video_job(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        job_id=job_id,
        settings=settings,
    )


def rerender_edited_video_project(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    aspect_ratios: list[str] | None = None,
    simulate_validation_failure: bool = False,
    settings: Settings | None = None,
) -> tuple[VideoJob, dict[str, Any]]:
    """Re-render a persisted edited VideoJob with credit estimation and validation."""
    cfg = settings or get_settings()
    job = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    if job.status in ACTIVE_RENDER_STATUSES:
        raise ConflictError(f"Cannot re-render edited project while job is in '{job.status}' state")

    target_ratios = (
        list(dict.fromkeys(aspect_ratios))
        if aspect_ratios is not None
        else list(job.aspect_ratios or ["16:9"])
    )
    estimate = estimate_project_rerender_credits(
        render_provider=job.render_provider,
        aspect_ratios=target_ratios,
        total_duration_seconds=job.total_duration_seconds,
    )
    job.aspect_ratios = target_ratios
    job.estimated_cost_usd = float(estimate["estimated_cost_usd"])
    job.simulate_validation_failure = simulate_validation_failure
    if user_id is not None and job.created_by_user_id is None:
        job.created_by_user_id = user_id
    db.commit()

    rendered = execute_ffmpeg_render_job(db, job_id=job.id, settings=cfg)
    if rendered is None:
        raise ConflictError("Video project disappeared during re-render")
    return rendered, estimate


@celery_app.task(name="app.worker.render_video_ffmpeg", base=BaseJobTask, bind=True)
def render_video_ffmpeg_task(self: BaseJobTask, *, job_id: str) -> dict[str, Any]:
    """Celery task for rendering 9:16, 16:9, 1:1 MP4s with validate-before-success."""
    _ = self
    session_factory = get_session_factory()
    with session_factory() as db:
        job = execute_ffmpeg_render_job(db, job_id=uuid.UUID(job_id))
        if job is None:
            return {"status": "missing", "job_id": job_id}
        return {
            "status": job.status,
            "job_id": str(job.id),
            "validation_status": job.validation_status,
            "outputs_count": len(job.render_outputs or []),
        }


@celery_app.task(name="app.worker.retry_video_render", base=BaseJobTask, bind=True)
def retry_video_render_task(
    self: BaseJobTask,
    *,
    job_id: str,
    workspace_id: str,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Celery task to re-run a failed or cancelled video render job."""
    _ = self
    session_factory = get_session_factory()
    with session_factory() as db:
        new_job = rerun_failed_video_job(
            db,
            workspace_id=uuid.UUID(workspace_id),
            user_id=uuid.UUID(user_id) if user_id else None,
            job_id=uuid.UUID(job_id),
        )
        executed = execute_ffmpeg_render_job(db, job_id=new_job.id)
        return {
            "status": executed.status if executed else "missing",
            "job_id": str(new_job.id),
            "retry_of_job_id": job_id,
            "validation_status": executed.validation_status if executed else "failed",
        }


@celery_app.task(name="app.worker.rerender_edited_project", base=BaseJobTask, bind=True)
def rerender_edited_project_task(
    self: BaseJobTask,
    *,
    job_id: str,
    workspace_id: str,
    user_id: str | None = None,
    aspect_ratios: list[str] | None = None,
    simulate_validation_failure: bool = False,
) -> dict[str, Any]:
    """Celery task to re-render an edited video project with credit estimation."""
    _ = self
    session_factory = get_session_factory()
    with session_factory() as db:
        rendered, estimate = rerender_edited_video_project(
            db,
            workspace_id=uuid.UUID(workspace_id),
            job_id=uuid.UUID(job_id),
            user_id=uuid.UUID(user_id) if user_id else None,
            aspect_ratios=aspect_ratios,
            simulate_validation_failure=simulate_validation_failure,
        )
        return {
            "status": rendered.status,
            "job_id": str(rendered.id),
            "validation_status": rendered.validation_status,
            "outputs_count": len(rendered.render_outputs or []),
            "estimated_credits": estimate["estimated_credits"],
            "estimated_cost_usd": estimate["estimated_cost_usd"],
        }
