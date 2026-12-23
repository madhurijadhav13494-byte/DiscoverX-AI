from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, NotFoundError
from app.db.session import get_db
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.videos.models import VideoAsset, VideoJob
from app.modules.videos.renderer import LICENSED_STOCK_CATALOG, _select_licensed_asset
from app.modules.videos.schemas import (
    AspectRatioType,
    RenderProviderType,
    VideoAssetOverrideInput,
    VideoAssetResponse,
    VideoJobStatusType,
    VideoRenderOutputItem,
    VideoScenePlanItem,
    VideoStudioUpdateRequest,
    VideoValidationCheckItem,
)
from app.modules.videos.service import (
    _get_job_for_workspace,
    _to_job_response,
    update_video_studio_project,
)
from app.workers.video_tasks import (
    estimate_project_rerender_credits,
    rerender_edited_video_project,
)

router = APIRouter(prefix="/api/v1/videos", tags=["media-project"])


class SceneImageReplacementRequest(BaseModel):
    """Replace a scene's visual asset using a licensed catalog ID or explicit override."""

    external_asset_id: str | None = Field(default=None, min_length=1, max_length=128)
    asset_override: VideoAssetOverrideInput | None = None


class VideoProjectRenderRequest(BaseModel):
    """Render or re-render a persisted editing project."""

    aspect_ratios: list[AspectRatioType] | None = Field(default=None, min_length=1)
    simulate_validation_failure: bool = False


class VideoEditingProjectResponse(BaseModel):
    """Persisted editing project state for a VideoJob."""

    job_id: uuid.UUID
    workspace_id: uuid.UUID
    script_id: uuid.UUID
    title: str
    status: VideoJobStatusType
    render_provider: RenderProviderType
    aspect_ratios: list[str]
    branding_config: dict[str, Any]
    scene_plan: list[VideoScenePlanItem]
    voiceover_metadata: dict[str, Any]
    subtitles_srt: str | None = None
    subtitles_vtt: str | None = None
    render_outputs: list[VideoRenderOutputItem]
    validation_status: str
    validation_checks: list[VideoValidationCheckItem]
    error_message: str | None = None
    total_duration_seconds: int
    estimated_credits: int = 0
    estimated_cost_usd: float = 0.0
    assets: list[VideoAssetResponse]
    updated_at: datetime


def _to_project_response(job: VideoJob) -> VideoEditingProjectResponse:
    job_resp = _to_job_response(job)
    estimate = estimate_project_rerender_credits(
        render_provider=job.render_provider,
        aspect_ratios=job_resp.aspect_ratios,
        total_duration_seconds=job_resp.total_duration_seconds,
    )
    return VideoEditingProjectResponse(
        job_id=job_resp.id,
        workspace_id=job_resp.workspace_id,
        script_id=job_resp.script_id,
        title=job_resp.title,
        status=job_resp.status,
        render_provider=job_resp.render_provider,
        aspect_ratios=job_resp.aspect_ratios,
        branding_config=job_resp.branding_config,
        scene_plan=job_resp.scene_plan,
        voiceover_metadata=job_resp.voiceover_metadata,
        subtitles_srt=job_resp.subtitles_srt,
        subtitles_vtt=job_resp.subtitles_vtt,
        render_outputs=job_resp.render_outputs,
        validation_status=job_resp.validation_status,
        validation_checks=job_resp.validation_checks,
        error_message=job_resp.error_message,
        total_duration_seconds=job_resp.total_duration_seconds,
        estimated_credits=int(estimate["estimated_credits"]),
        estimated_cost_usd=float(estimate["estimated_cost_usd"]),
        assets=job_resp.assets,
        updated_at=job.updated_at,
    )


def get_video_project(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> VideoEditingProjectResponse:
    """Return the persisted editing project state for a video job."""
    job = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    return _to_project_response(job)


def replace_scene_image(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    scene_number: int,
    payload: SceneImageReplacementRequest,
) -> VideoEditingProjectResponse:
    """Replace a scene's visual asset in the persisted editing project."""
    job = _get_job_for_workspace(db, workspace_id=workspace_id, job_id=job_id)
    if job.status in {"queued", "planning", "rendering", "validating"}:
        raise ConflictError(f"Cannot edit scene image while video job is in '{job.status}' state")

    scene_plan = [dict(s) for s in (job.scene_plan or [])]
    target_scene = next(
        (s for s in scene_plan if int(s.get("scene_number", 0)) == scene_number),
        None,
    )
    if target_scene is None:
        raise NotFoundError(f"Scene {scene_number} not found in editing project")

    override_dict: dict[str, Any] | None = None
    if payload.asset_override is not None:
        override_dict = payload.asset_override.model_dump()
        override_dict["scene_number"] = scene_number
    elif payload.external_asset_id is not None:
        catalog_item = next(
            (
                item
                for item in LICENSED_STOCK_CATALOG
                if item["external_asset_id"] == payload.external_asset_id
            ),
            None,
        )
        if catalog_item is None:
            raise NotFoundError(f"Licensed catalog asset '{payload.external_asset_id}' not found")
        override_dict = {
            "scene_number": scene_number,
            "external_asset_id": catalog_item["external_asset_id"],
            "asset_type": catalog_item["asset_type"],
            "source_provider": catalog_item["source_provider"],
            "title": catalog_item["title"],
            "media_url": catalog_item["media_url"],
            "license_type": catalog_item["license_type"],
            "license_url": catalog_item.get("license_url"),
            "attribution": catalog_item.get("attribution"),
            "is_licensed": True,
            "copyright_cleared": True,
            "approved_for_use": True,
        }
    else:
        raise ConflictError("Provide either external_asset_id or asset_override")

    selected = _select_licensed_asset(
        scene_number,
        str(target_scene.get("visual_instructions") or ""),
        str(target_scene.get("title") or ""),
        {scene_number: override_dict},
    )
    target_scene["asset_type"] = selected["asset_type"]
    target_scene["asset_title"] = selected["title"]
    target_scene["asset_source_provider"] = selected["source_provider"]
    target_scene["asset_license_type"] = selected["license_type"]
    target_scene["asset_media_url"] = selected["media_url"]
    target_scene["copyright_cleared"] = True
    job.scene_plan = scene_plan

    existing_asset = next(
        (asset for asset in job.assets if asset.scene_number == scene_number),
        None,
    )
    if existing_asset is not None:
        existing_asset.asset_type = selected["asset_type"]
        existing_asset.source_provider = selected["source_provider"]
        existing_asset.external_asset_id = selected["external_asset_id"]
        existing_asset.title = selected["title"]
        existing_asset.media_url = selected["media_url"]
        existing_asset.license_type = selected["license_type"]
        existing_asset.license_url = selected.get("license_url")
        existing_asset.attribution = selected.get("attribution")
        existing_asset.is_licensed = True
        existing_asset.copyright_cleared = True
        existing_asset.approved_for_use = True
    else:
        db.add(
            VideoAsset(
                workspace_id=job.workspace_id,
                video_job_id=job.id,
                scene_number=scene_number,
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

    db.commit()
    return get_video_project(db, workspace_id=workspace_id, job_id=job_id)


def render_video_project(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    payload: VideoProjectRenderRequest | None = None,
    settings: Settings | None = None,
) -> VideoEditingProjectResponse:
    """Render all requested aspect ratios for a persisted editing project."""
    cfg = settings or get_settings()
    rendered, _ = rerender_edited_video_project(
        db,
        workspace_id=workspace_id,
        job_id=job_id,
        aspect_ratios=payload.aspect_ratios if payload is not None else None,
        simulate_validation_failure=(
            payload.simulate_validation_failure if payload is not None else False
        ),
        settings=cfg,
    )
    return _to_project_response(rendered)


@router.get("/{job_id}/project", response_model=VideoEditingProjectResponse)
def get_video_project_endpoint(
    job_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> VideoEditingProjectResponse:
    """Return persisted editing project state for a video job."""
    return get_video_project(db, workspace_id=context.workspace_id, job_id=job_id)


@router.patch("/{job_id}/project", response_model=VideoEditingProjectResponse)
def patch_video_project_endpoint(
    job_id: uuid.UUID,
    payload: VideoStudioUpdateRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VideoEditingProjectResponse:
    """Persist editing project updates (scenes, assets, audio, subtitles, branding, ratios)."""
    update_video_studio_project(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
        payload=payload,
        settings=settings,
    )
    return get_video_project(db, workspace_id=context.workspace_id, job_id=job_id)


@router.post(
    "/{job_id}/project/scenes/{scene_number}/image",
    response_model=VideoEditingProjectResponse,
)
def replace_scene_image_endpoint(
    job_id: uuid.UUID,
    scene_number: int,
    payload: SceneImageReplacementRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> VideoEditingProjectResponse:
    """Replace a scene's image/media asset in the persisted editing project."""
    return replace_scene_image(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
        scene_number=scene_number,
        payload=payload,
    )


@router.post("/{job_id}/project/render", response_model=VideoEditingProjectResponse)
def render_video_project_endpoint(
    job_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    payload: VideoProjectRenderRequest | None = None,
) -> VideoEditingProjectResponse:
    """Render the persisted editing project across requested aspect ratios."""
    return render_video_project(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
        payload=payload,
        settings=settings,
    )
