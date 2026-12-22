from __future__ import annotations

import hashlib
import logging
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.s3 import S3ClientError, s3_session
from app.db.session import get_session_factory
from app.modules.billing.service import (
    OPERATION_CREDIT_COSTS,
    enforce_credits,
    record_ai_usage,
)
from app.modules.content.models import Script
from app.modules.videos.models import GeneratedVideo, MediaAsset, VideoAsset, VideoJob
from app.modules.videos.renderer import (
    LICENSED_STOCK_CATALOG,
    _select_licensed_asset,
    build_mp4_bytes,
    plan_scenes_and_assets,
    synthesize_voiceover_and_subtitles,
    validate_rendered_outputs,
)
from app.modules.videos.schemas import (
    AspectRatioType,
    VideoAssetResponse,
    VideoCatalogAssetItem,
    VideoExportResponse,
    VideoGenerateRequest,
    VideoJobResponse,
    VideoPreviewResponse,
    VideoRenderOutputItem,
    VideoScenePlanItem,
    VideoStudioUpdateRequest,
    VideoValidationCheckItem,
)

logger = logging.getLogger(__name__)


def _local_cache_path(storage_key: str) -> Path:
    safe_name = storage_key.replace("/", "_")
    cache_dir = Path(tempfile.gettempdir()) / "discoverx-video-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / safe_name


def _store_mp4_object(storage_key: str, data: bytes, settings: Settings) -> None:
    if settings.environment == "test":
        _local_cache_path(storage_key).write_bytes(data)
        return
    try:
        with s3_session(settings) as client:
            client.ensure_bucket()
            client.put_object(storage_key, data, content_type="video/mp4")
    except S3ClientError as exc:
        logger.warning(
            "video_s3_upload_failed_using_local_fallback",
            extra={"storage_key": storage_key, "error": str(exc)},
        )
        _local_cache_path(storage_key).write_bytes(data)


def _load_mp4_object(storage_key: str, settings: Settings) -> bytes:
    local_path = _local_cache_path(storage_key)
    if settings.environment == "test":
        if not local_path.exists():
            raise NotFoundError("Rendered MP4 artifact not found in storage")
        return local_path.read_bytes()
    try:
        with s3_session(settings) as client:
            return client.get_object(storage_key)
    except S3ClientError:
        if local_path.exists():
            return local_path.read_bytes()
        raise NotFoundError("Rendered MP4 artifact not found in object storage") from None


def _to_job_response(job: VideoJob) -> VideoJobResponse:
    return VideoJobResponse(
        id=job.id,
        workspace_id=job.workspace_id,
        script_id=job.script_id,
        content_project_id=job.content_project_id,
        retry_of_job_id=job.retry_of_job_id,
        title=job.title,
        status=job.status,  # type: ignore[arg-type]
        render_provider=job.render_provider,  # type: ignore[arg-type]
        aspect_ratios=list(job.aspect_ratios or []),
        branding_config=dict(job.branding_config or {}),
        scene_plan=[VideoScenePlanItem(**item) for item in (job.scene_plan or [])],
        voiceover_metadata=dict(job.voiceover_metadata or {}),
        subtitles_srt=job.subtitles_srt,
        subtitles_vtt=job.subtitles_vtt,
        render_outputs=[VideoRenderOutputItem(**item) for item in (job.render_outputs or [])],
        validation_status=job.validation_status,  # type: ignore[arg-type]
        validation_checks=[
            VideoValidationCheckItem(**item) for item in (job.validation_checks or [])
        ],
        error_message=job.error_message,
        total_duration_seconds=job.total_duration_seconds,
        model_name=job.model_name,
        estimated_cost_usd=job.estimated_cost_usd,
        can_cancel=job.status in {"queued", "planning", "rendering", "validating"},
        can_rerun=job.status in {"failed", "cancelled", "completed"},
        assets=[
            VideoAssetResponse(
                id=asset.id,
                video_job_id=asset.video_job_id,
                scene_number=asset.scene_number,
                asset_type=asset.asset_type,
                source_provider=asset.source_provider,
                external_asset_id=asset.external_asset_id,
                title=asset.title,
                media_url=asset.media_url,
                license_type=asset.license_type,
                license_url=asset.license_url,
                attribution=asset.attribution,
                is_licensed=asset.is_licensed,
                copyright_cleared=asset.copyright_cleared,
                approved_for_use=asset.approved_for_use,
                created_at=asset.created_at,
            )
            for asset in (job.assets or [])
        ],
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        cancelled_at=job.cancelled_at,
    )


def _get_job_for_workspace(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> VideoJob:
    job = db.scalar(
        select(VideoJob)
        .options(selectinload(VideoJob.assets))
        .where(
            VideoJob.id == job_id,
            VideoJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise NotFoundError("Video generation job not found in this workspace")
    return job


def enqueue_video_job(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    payload: VideoGenerateRequest,
    settings: Settings | None = None,
    retry_of_job_id: uuid.UUID | None = None,
) -> VideoJob:
    """Validate script & licensing policy, plan scenes, and queue a VideoJob."""
    cfg = settings or get_settings()
    script = db.scalar(
        select(Script).where(
            Script.id == payload.script_id,
            Script.workspace_id == workspace_id,
        )
    )
    if script is None:
        raise NotFoundError("Script not found in this workspace")
    if script.status not in {"ready", "approved"}:
        raise ConflictError("Script must be ready or approved before generating video")

    render_provider = payload.render_provider or cfg.video_default_render_provider
    if render_provider == "generative_ai" and not cfg.video_generative_provider_enabled:
        raise AppError(
            "Generative AI video provider is disabled; enable "
            "video_generative_provider_enabled or use template rendering",
            status_code=422,
            code="GENERATIVE_PROVIDER_DISABLED",
        )

    op_type = (
        "video_generation_generative_ai"
        if render_provider == "generative_ai"
        else "video_generation_template"
    )
    enforce_credits(
        db,
        workspace_id=workspace_id,
        required_credits=OPERATION_CREDIT_COSTS[op_type],
        operation_type=op_type,
    )

    # Deduplicate aspect ratios preserving order
    aspect_ratios = list(dict.fromkeys(payload.aspect_ratios))
    overrides = [item.model_dump() for item in payload.asset_overrides]
    scene_plan, selected_assets, total_duration = plan_scenes_and_assets(
        script, asset_overrides=overrides
    )

    job = VideoJob(
        workspace_id=workspace_id,
        script_id=script.id,
        content_project_id=script.content_project_id,
        created_by_user_id=user_id,
        retry_of_job_id=retry_of_job_id,
        title=f"{script.title} — Video",
        status="queued",
        render_provider=render_provider,
        aspect_ratios=aspect_ratios,
        branding_config=payload.branding.model_dump(),
        scene_plan=scene_plan,
        voiceover_metadata={},
        render_outputs=[],
        validation_status="pending",
        validation_checks=[],
        simulate_validation_failure=payload.simulate_validation_failure,
        total_duration_seconds=total_duration,
        model_name=(
            cfg.video_generative_provider_name
            if render_provider == "generative_ai"
            else "template-renderer-v1"
        ),
        estimated_cost_usd=0.05 if render_provider == "template" else 0.45,
    )
    db.add(job)
    db.flush()

    for asset_data in selected_assets:
        db.add(
            VideoAsset(
                workspace_id=workspace_id,
                video_job_id=job.id,
                **asset_data,
            )
        )
        db.add(
            MediaAsset(
                workspace_id=workspace_id,
                video_job_id=job.id,
                **asset_data,
            )
        )
    db.commit()
    return _to_job_response(_get_job_for_workspace(db, workspace_id=workspace_id, job_id=job.id))


def _render_and_validate_job_outputs(
    job: VideoJob,
    *,
    cfg: Settings,
) -> tuple[bool, list[dict[str, Any]], str | None, list[dict[str, Any]]]:
    """Render MP4 outputs for all configured aspect ratios and validate them."""
    branding = dict(job.branding_config or {})
    scene_plan = list(job.scene_plan or [])
    voiceover_meta = dict(job.voiceover_metadata or {})
    vtt_for_render = job.subtitles_vtt or ""

    outputs_meta: list[dict[str, Any]] = []
    outputs_with_bytes: list[tuple[dict[str, Any], bytes]] = []

    for ratio in job.aspect_ratios or ["16:9"]:
        mp4_bytes, width, height = build_mp4_bytes(
            job_id=str(job.id),
            aspect_ratio=ratio,
            render_provider=job.render_provider,
            duration_seconds=job.total_duration_seconds,
            scene_plan=scene_plan,
            branding=branding,
            voiceover_metadata=voiceover_meta,
            subtitles_vtt=vtt_for_render,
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
    return passed, checks, err_msg, outputs_meta


def execute_video_job(
    db: Session,
    *,
    job_id: uuid.UUID,
    settings: Settings | None = None,
) -> VideoJob | None:
    """Execute scene rendering, voiceover/subtitles, MP4 packaging, and validation."""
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
        job.status = "failed"
        job.validation_status = "failed"
        job.error_message = "Source script no longer exists"
        job.completed_at = datetime.now(UTC)
        db.commit()
        return job

    job.status = "rendering"
    job.started_at = datetime.now(UTC)
    db.commit()

    # Re-check cancellation before rendering outputs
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

    passed, checks, err_msg, outputs_meta = _render_and_validate_job_outputs(job, cfg=cfg)

    job.render_outputs = outputs_meta
    job.validation_checks = checks
    job.validation_status = "passed" if passed else "failed"
    job.error_message = err_msg
    job.status = "completed" if passed else "failed"
    job.completed_at = datetime.now(UTC)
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


def run_video_job_inline(
    job_id: uuid.UUID,
    *,
    bind: Engine | Connection | None = None,
) -> None:
    """Run a video job inline using the provided DB bind or default session factory."""
    if bind is not None:
        local_session = sessionmaker(bind=bind, expire_on_commit=False)
        with local_session() as db:
            execute_video_job(db, job_id=job_id)
        return
    with get_session_factory()() as db:
        execute_video_job(db, job_id=job_id)


def dispatch_video_job(
    job_id: uuid.UUID,
    *,
    background_tasks: BackgroundTasks | None = None,
    settings: Settings | None = None,
    bind: Engine | Connection | None = None,
) -> None:
    """Dispatch a committed VideoJob to Celery worker or BackgroundTasks fallback."""
    cfg = settings or get_settings()
    if cfg.environment == "test":
        if background_tasks is not None:
            background_tasks.add_task(run_video_job_inline, job_id, bind=bind)
        return

    try:
        from app.workers.tasks import run_video_job

        run_video_job.delay(job_id=str(job_id))
    except Exception:
        logger.warning(
            "video_job_celery_dispatch_failed_falling_back_to_background",
            extra={"job_id": str(job_id)},
        )
        if background_tasks is not None:
            background_tasks.add_task(run_video_job_inline, job_id, bind=bind)


def get_video_job_status(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> VideoJobResponse:
    job = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    return _to_job_response(job)


def list_video_jobs(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    limit: int = 25,
) -> list[VideoJobResponse]:
    jobs = db.scalars(
        select(VideoJob)
        .options(selectinload(VideoJob.assets))
        .where(VideoJob.workspace_id == workspace_id)
        .order_by(VideoJob.created_at.desc())
        .limit(limit)
    ).all()
    return [_to_job_response(job) for job in jobs]


def cancel_video_job(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> VideoJobResponse:
    job = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    if job.status == "cancelled":
        return _to_job_response(job)
    if job.status in {"completed", "failed"}:
        raise ConflictError(f"Cannot cancel video job in '{job.status}' state")
    job.status = "cancelled"
    job.cancelled_at = datetime.now(UTC)
    job.error_message = "Cancelled by user"
    db.commit()
    return _to_job_response(_get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id))


def rerun_video_job(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    job_id: uuid.UUID,
    settings: Settings | None = None,
) -> VideoJob:
    original = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    payload = VideoGenerateRequest(
        script_id=original.script_id,
        aspect_ratios=list(original.aspect_ratios or ["16:9"]),  # type: ignore[arg-type]
        render_provider=original.render_provider,  # type: ignore[arg-type]
        branding=original.branding_config or {},  # type: ignore[arg-type]
        simulate_validation_failure=False,
    )
    return enqueue_video_job(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        payload=payload,
        settings=settings,
        retry_of_job_id=original.id,
    )


def get_video_preview(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> VideoPreviewResponse:
    job = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    if job.status != "completed" or job.validation_status != "passed":
        raise ConflictError("Video preview is only available for validated completed jobs")
    outputs = [VideoRenderOutputItem(**item) for item in (job.render_outputs or [])]
    stream_urls = {
        out.aspect_ratio: f"/api/v1/videos/{job.id}/download?aspect_ratio={out.aspect_ratio}"
        for out in outputs
    }
    return VideoPreviewResponse(
        job_id=job.id,
        title=job.title,
        status=job.status,
        render_provider=job.render_provider,
        total_duration_seconds=job.total_duration_seconds,
        render_outputs=outputs,
        subtitles_vtt=job.subtitles_vtt,
        subtitles_srt=job.subtitles_srt,
        stream_urls=stream_urls,
    )


def export_video_mp4(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    aspect_ratio: AspectRatioType = "16:9",
) -> VideoExportResponse:
    job = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    if job.status != "completed" or job.validation_status != "passed":
        raise ConflictError("MP4 export is only available for validated completed jobs")
    matched = next(
        (item for item in (job.render_outputs or []) if item["aspect_ratio"] == aspect_ratio),
        None,
    )
    if matched is None:
        raise NotFoundError(f"Rendered output for aspect ratio '{aspect_ratio}' not found")
    return VideoExportResponse(
        job_id=job.id,
        aspect_ratio=aspect_ratio,
        filename=matched["filename"],
        content_type="video/mp4",
        size_bytes=matched["size_bytes"],
        sha256=matched["sha256"],
        storage_key=matched["storage_key"],
        download_url=f"/api/v1/videos/{job.id}/download?aspect_ratio={aspect_ratio}",
        exported_at=datetime.now(UTC),
    )


def read_video_mp4_bytes(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    aspect_ratio: AspectRatioType = "16:9",
    settings: Settings | None = None,
) -> tuple[bytes, str]:
    cfg = settings or get_settings()
    job = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    if job.status != "completed" or job.validation_status != "passed":
        raise ConflictError("MP4 download is only available for validated completed jobs")
    matched = next(
        (item for item in (job.render_outputs or []) if item["aspect_ratio"] == aspect_ratio),
        None,
    )
    if matched is None:
        raise NotFoundError(f"Rendered output for aspect ratio '{aspect_ratio}' not found")
    data = _load_mp4_object(matched["storage_key"], cfg)
    return data, matched["filename"]


def list_licensed_asset_catalog() -> list[VideoCatalogAssetItem]:
    """Return the built-in licensed stock and approved generated media catalog."""
    return [
        VideoCatalogAssetItem(
            external_asset_id=item["external_asset_id"],
            asset_type=item["asset_type"],
            source_provider=item["source_provider"],
            title=item["title"],
            media_url=item["media_url"],
            license_type=item["license_type"],
            license_url=item.get("license_url"),
            attribution=item.get("attribution"),
        )
        for item in LICENSED_STOCK_CATALOG
    ]


def update_video_studio_project(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    payload: VideoStudioUpdateRequest,
    settings: Settings | None = None,
) -> VideoJobResponse:
    """Persist Video Editing Studio changes (scenes, assets, audio, subtitles, branding, ratios)."""
    cfg = settings or get_settings()
    job = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    if job.status != "completed":
        raise ConflictError(
            "Video studio editing is only available for completed jobs "
            f"(current status: {job.status})"
        )

    if payload.title is not None:
        job.title = payload.title

    if payload.aspect_ratios is not None:
        job.aspect_ratios = list(dict.fromkeys(payload.aspect_ratios))

    branding = dict(job.branding_config or {})
    if payload.branding is not None:
        branding.update(payload.branding.model_dump())
        job.branding_config = branding

    scene_plan = [dict(s) for s in (job.scene_plan or [])]
    if payload.scenes is not None:
        edits_by_num = {item.scene_number: item for item in payload.scenes}
        assets_by_scene = {asset.scene_number: asset for asset in job.assets}
        cursor = 0
        updated_plan: list[dict[str, Any]] = []

        for scene in scene_plan:
            num = int(scene["scene_number"])
            edit = edits_by_num.get(num)
            if edit is not None:
                if edit.title is not None:
                    scene["title"] = edit.title
                if edit.narration is not None:
                    scene["narration"] = edit.narration
                if edit.visual_instructions is not None:
                    scene["visual_instructions"] = edit.visual_instructions
                if edit.duration_seconds is not None:
                    scene["duration_seconds"] = edit.duration_seconds
                if edit.transition is not None:
                    scene["transition"] = edit.transition
                if edit.asset_override is not None:
                    override_dict = edit.asset_override.model_dump()
                    selected = _select_licensed_asset(
                        num,
                        scene.get("visual_instructions", ""),
                        scene.get("title", ""),
                        {num: override_dict},
                    )
                    scene["asset_type"] = selected["asset_type"]
                    scene["asset_title"] = selected["title"]
                    scene["asset_source_provider"] = selected["source_provider"]
                    scene["asset_license_type"] = selected["license_type"]
                    scene["asset_media_url"] = selected["media_url"]
                    scene["copyright_cleared"] = True

                    existing_asset = assets_by_scene.get(num)
                    if existing_asset is not None:
                        existing_asset.asset_type = selected["asset_type"]
                        existing_asset.source_provider = selected["source_provider"]
                        existing_asset.external_asset_id = selected["external_asset_id"]
                        existing_asset.title = selected["title"]
                        existing_asset.media_url = selected["media_url"]
                        existing_asset.license_type = selected["license_type"]
                        existing_asset.attribution = selected["attribution"]
                        existing_asset.is_licensed = True
                        existing_asset.copyright_cleared = True
                        existing_asset.approved_for_use = True
                    else:
                        db.add(
                            VideoAsset(
                                workspace_id=job.workspace_id,
                                video_job_id=job.id,
                                scene_number=num,
                                asset_type=selected["asset_type"],
                                source_provider=selected["source_provider"],
                                external_asset_id=selected["external_asset_id"],
                                title=selected["title"],
                                media_url=selected["media_url"],
                                license_type=selected["license_type"],
                                license_url=selected.get("license_url"),
                                attribution=selected.get("attribution"),
                                is_licensed=True,
                                copyright_cleared=True,
                                approved_for_use=True,
                            )
                        )

            dur = max(5, int(scene.get("duration_seconds") or 15))
            scene["duration_seconds"] = dur
            scene["start_time_seconds"] = cursor
            scene["end_time_seconds"] = cursor + dur
            cursor += dur
            updated_plan.append(scene)

        job.scene_plan = updated_plan
        job.total_duration_seconds = cursor
        scene_plan = updated_plan

    script = db.scalar(select(Script).where(Script.id == job.script_id))
    voiceover_meta, generated_srt, generated_vtt = synthesize_voiceover_and_subtitles(
        script, scene_plan, branding
    )
    job.voiceover_metadata = voiceover_meta

    include_subtitles = bool(branding.get("include_subtitles", True))
    if not include_subtitles:
        job.subtitles_vtt = None
        job.subtitles_srt = None
    else:
        if payload.subtitles_vtt is not None:
            vtt_val = payload.subtitles_vtt.strip()
            if vtt_val and "WEBVTT" not in vtt_val:
                vtt_val = f"WEBVTT\n\n{vtt_val}"
            job.subtitles_vtt = vtt_val + "\n" if vtt_val else generated_vtt
        elif payload.scenes is not None or job.subtitles_vtt is None:
            job.subtitles_vtt = generated_vtt

        if payload.subtitles_srt is not None:
            job.subtitles_srt = payload.subtitles_srt.strip() + "\n"
        elif payload.scenes is not None or job.subtitles_srt is None:
            job.subtitles_srt = generated_srt

    db.flush()
    passed, checks, err_msg, outputs_meta = _render_and_validate_job_outputs(job, cfg=cfg)
    job.render_outputs = outputs_meta
    job.validation_checks = checks
    job.validation_status = "passed" if passed else "failed"
    job.error_message = err_msg
    db.commit()
    return _to_job_response(_get_job_for_workspace(db, workspace_id=workspace_id, job_id=job.id))
