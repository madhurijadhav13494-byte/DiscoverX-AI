from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

AspectRatioType = Literal["16:9", "9:16", "1:1"]
RenderProviderType = Literal["template", "generative_ai"]
VideoJobStatusType = Literal[
    "queued",
    "planning",
    "rendering",
    "validating",
    "completed",
    "failed",
    "cancelled",
]


class VideoAssetOverrideInput(BaseModel):
    """Optional caller-supplied asset reference; must be licensed or approved."""

    scene_number: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=256)
    media_url: str = Field(min_length=1, max_length=512)
    asset_type: Literal[
        "licensed_stock_video",
        "licensed_stock_image",
        "approved_generated_image",
    ] = "licensed_stock_video"
    source_provider: str = Field(default="pexels_cc0", min_length=1, max_length=64)
    license_type: str = Field(default="CC0-1.0", min_length=1, max_length=64)
    is_licensed: bool = True
    copyright_cleared: bool = True
    approved_for_use: bool = True


class VideoBrandingConfig(BaseModel):
    """Branding, audio, and subtitle configuration for video rendering."""

    brand_name: str = Field(default="DiscoverX Studio", min_length=1, max_length=120)
    primary_color: str = Field(default="#1D4ED8", min_length=4, max_length=32)
    watermark_text: str = Field(default="DiscoverX AI", max_length=120)
    logo_url: str | None = Field(default=None, max_length=512)
    include_subtitles: bool = True
    include_background_audio: bool = True
    background_audio_track: str = Field(
        default="ambient-tech-pulse-cc0", min_length=1, max_length=128
    )
    background_audio_volume: int = Field(default=35, ge=0, le=100)
    voice_profile: str = Field(default="neural-en-studio", min_length=1, max_length=64)
    voiceover_volume: int = Field(default=100, ge=0, le=100)
    voiceover_speed: float = Field(default=1.0, ge=0.5, le=2.0)


class VideoGenerateRequest(BaseModel):
    """Request to plan and render a video from a ready or approved script."""

    script_id: uuid.UUID
    aspect_ratios: list[AspectRatioType] = Field(
        default_factory=lambda: ["16:9", "9:16", "1:1"],
        min_length=1,
    )
    render_provider: RenderProviderType | None = None
    branding: VideoBrandingConfig = Field(default_factory=VideoBrandingConfig)
    asset_overrides: list[VideoAssetOverrideInput] = Field(default_factory=list)
    simulate_validation_failure: bool = False


class VideoExportRequest(BaseModel):
    """Request to export a rendered MP4 for a specific aspect ratio."""

    aspect_ratio: AspectRatioType = "16:9"


class VideoScenePlanItem(BaseModel):
    """Planned scene with timing, transition, and licensed asset reference."""

    scene_number: int
    title: str
    narration: str
    visual_instructions: str
    duration_seconds: int
    start_time_seconds: int
    end_time_seconds: int
    transition: str
    asset_type: str
    asset_title: str
    asset_source_provider: str
    asset_license_type: str
    asset_media_url: str | None = None
    copyright_cleared: bool


class VideoSceneEditInput(BaseModel):
    """Editable fields for a single scene in the Video Editing Studio."""

    scene_number: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=256)
    narration: str | None = Field(default=None, max_length=4000)
    visual_instructions: str | None = Field(default=None, max_length=1000)
    duration_seconds: int | None = Field(default=None, ge=5, le=600)
    transition: Literal["crossfade", "slide_left", "cut", "dissolve"] | None = None
    asset_override: VideoAssetOverrideInput | None = None


class VideoStudioUpdateRequest(BaseModel):
    """Autosave/persist payload for Video Editing Studio changes."""

    title: str | None = Field(default=None, min_length=1, max_length=512)
    aspect_ratios: list[AspectRatioType] | None = Field(default=None, min_length=1)
    branding: VideoBrandingConfig | None = None
    scenes: list[VideoSceneEditInput] | None = None
    subtitles_vtt: str | None = None
    subtitles_srt: str | None = None


class VideoCatalogAssetItem(BaseModel):
    """Licensed stock or approved generated asset available in the studio catalog."""

    external_asset_id: str
    asset_type: str
    source_provider: str
    title: str
    media_url: str
    license_type: str
    license_url: str | None = None
    attribution: str | None = None


class VideoAssetResponse(BaseModel):
    """Persisted licensed or approved asset selected for a video job."""

    id: uuid.UUID
    video_job_id: uuid.UUID
    scene_number: int
    asset_type: str
    source_provider: str
    external_asset_id: str
    title: str
    media_url: str
    license_type: str
    license_url: str | None
    attribution: str | None
    is_licensed: bool
    copyright_cleared: bool
    approved_for_use: bool
    created_at: datetime


class VideoRenderOutputItem(BaseModel):
    """Rendered MP4 output metadata for an aspect ratio."""

    aspect_ratio: AspectRatioType
    width: int
    height: int
    storage_key: str
    filename: str
    size_bytes: int
    sha256: str
    duration_seconds: int
    codec: str
    content_type: str


class VideoValidationCheckItem(BaseModel):
    """Single structural/policy validation check on rendered output."""

    name: str
    passed: bool
    detail: str


class VideoJobResponse(BaseModel):
    """Full status, scene plan, assets, rendering outputs, and validation report."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    script_id: uuid.UUID
    content_project_id: uuid.UUID | None
    retry_of_job_id: uuid.UUID | None
    title: str
    status: VideoJobStatusType
    render_provider: RenderProviderType
    aspect_ratios: list[str]
    branding_config: dict[str, Any]
    scene_plan: list[VideoScenePlanItem]
    voiceover_metadata: dict[str, Any]
    subtitles_srt: str | None
    subtitles_vtt: str | None
    render_outputs: list[VideoRenderOutputItem]
    validation_status: Literal["pending", "passed", "failed"]
    validation_checks: list[VideoValidationCheckItem]
    error_message: str | None
    total_duration_seconds: int
    model_name: str
    estimated_cost_usd: float
    can_cancel: bool
    can_rerun: bool
    assets: list[VideoAssetResponse] = Field(default_factory=list)
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None


class VideoPreviewResponse(BaseModel):
    """Preview payload for a completed video job."""

    job_id: uuid.UUID
    title: str
    status: str
    render_provider: str
    total_duration_seconds: int
    render_outputs: list[VideoRenderOutputItem]
    subtitles_vtt: str | None
    subtitles_srt: str | None
    stream_urls: dict[str, str]


class VideoExportResponse(BaseModel):
    """MP4 export receipt and download URL for a completed video job."""

    job_id: uuid.UUID
    aspect_ratio: AspectRatioType
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    storage_key: str
    download_url: str
    exported_at: datetime
