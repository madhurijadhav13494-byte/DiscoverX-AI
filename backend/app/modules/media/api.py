from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.videos.schemas import (
    AspectRatioType,
    VideoCatalogAssetItem,
    VideoExportRequest,
    VideoExportResponse,
    VideoGenerateRequest,
    VideoJobResponse,
    VideoPreviewResponse,
    VideoStudioUpdateRequest,
)
from app.modules.videos.service import (
    cancel_video_job,
    dispatch_video_job,
    enqueue_video_job,
    export_video_mp4,
    get_video_job_status,
    get_video_preview,
    list_licensed_asset_catalog,
    list_video_jobs,
    read_video_mp4_bytes,
    update_video_studio_project,
)
from app.workers.video_tasks import rerun_failed_video_job

router = APIRouter(prefix="/api/v1/videos", tags=["media"])


@router.post(
    "/generate",
    response_model=VideoJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_video_endpoint(
    payload: VideoGenerateRequest,
    background_tasks: BackgroundTasks,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VideoJobResponse:
    """Plan scenes, select licensed assets, and queue a video generation job."""
    job = enqueue_video_job(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        payload=payload,
        settings=settings,
    )
    dispatch_video_job(
        job.id,
        background_tasks=background_tasks,
        settings=settings,
        bind=db.get_bind(),
    )
    return get_video_job_status(
        db,
        workspace_id=context.workspace_id,
        job_id=job.id,
    )


@router.get("", response_model=list[VideoJobResponse])
def list_video_jobs_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[VideoJobResponse]:
    """List video generation history in the active workspace."""
    return list_video_jobs(db, workspace_id=context.workspace_id, limit=limit)


@router.get("/catalog", response_model=list[VideoCatalogAssetItem])
def list_video_catalog_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
) -> list[VideoCatalogAssetItem]:
    """Return licensed stock and approved generated media assets for the Video Studio."""
    _ = context
    return list_licensed_asset_catalog()


@router.get("/{job_id}/status", response_model=VideoJobResponse)
def get_video_job_status_endpoint(
    job_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> VideoJobResponse:
    """Return status, scene plan, licensed assets, outputs, and validation checks."""
    return get_video_job_status(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
    )


@router.patch("/{job_id}", response_model=VideoJobResponse)
def update_video_studio_endpoint(
    job_id: uuid.UUID,
    payload: VideoStudioUpdateRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VideoJobResponse:
    """Persist Video Editing Studio changes and re-render MP4 outputs."""
    return update_video_studio_project(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
        payload=payload,
        settings=settings,
    )


@router.post("/{job_id}/cancel", response_model=VideoJobResponse)
def cancel_video_job_endpoint(
    job_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> VideoJobResponse:
    """Cancel an active or queued video generation job."""
    return cancel_video_job(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
    )


def _dispatch_retry(
    job_id: uuid.UUID,
    *,
    background_tasks: BackgroundTasks,
    context: AuthContext,
    db: Session,
    settings: Settings,
) -> VideoJobResponse:
    job = rerun_failed_video_job(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        job_id=job_id,
        settings=settings,
    )
    dispatch_video_job(
        job.id,
        background_tasks=background_tasks,
        settings=settings,
        bind=db.get_bind(),
    )
    return get_video_job_status(
        db,
        workspace_id=context.workspace_id,
        job_id=job.id,
    )


@router.post(
    "/{job_id}/retry",
    response_model=VideoJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_video_job_endpoint(
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VideoJobResponse:
    """Retry a failed, cancelled, or completed video generation job."""
    return _dispatch_retry(
        job_id,
        background_tasks=background_tasks,
        context=context,
        db=db,
        settings=settings,
    )


@router.post(
    "/{job_id}/rerun",
    response_model=VideoJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def rerun_video_job_endpoint(
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VideoJobResponse:
    """Re-run a failed, cancelled, or completed video generation job."""
    return _dispatch_retry(
        job_id,
        background_tasks=background_tasks,
        context=context,
        db=db,
        settings=settings,
    )


@router.get("/{job_id}/preview", response_model=VideoPreviewResponse)
def get_video_preview_endpoint(
    job_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> VideoPreviewResponse:
    """Return preview metadata, stream URLs, and subtitles for a completed video job."""
    return get_video_preview(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
    )


@router.post("/{job_id}/export", response_model=VideoExportResponse)
def export_video_mp4_endpoint(
    job_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    payload: VideoExportRequest | None = None,
) -> VideoExportResponse:
    """Export a validated MP4 artifact for the requested aspect ratio."""
    ratio: AspectRatioType = payload.aspect_ratio if payload is not None else "16:9"
    return export_video_mp4(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
        aspect_ratio=ratio,
    )


@router.get("/{job_id}/download")
def download_video_mp4_endpoint(
    job_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    aspect_ratio: Annotated[AspectRatioType, Query()] = "16:9",
) -> Response:
    """Stream the rendered MP4 file bytes for preview or download."""
    data, filename = read_video_mp4_bytes(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
        aspect_ratio=aspect_ratio,
        settings=settings,
    )
    return Response(
        content=data,
        media_type="video/mp4",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
