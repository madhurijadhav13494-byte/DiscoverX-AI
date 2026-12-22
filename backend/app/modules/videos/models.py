from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class VideoJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Background video generation job with scene plan, rendering outputs, and validation."""

    __tablename__ = "video_jobs"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    script_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("scripts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    content_project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("content_projects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    retry_of_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("video_jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued", index=True)
    render_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="template")
    aspect_ratios: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    branding_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    scene_plan: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    voiceover_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    subtitles_srt: Mapped[str | None] = mapped_column(Text, nullable=True)
    subtitles_vtt: Mapped[str | None] = mapped_column(Text, nullable=True)
    render_outputs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    validation_checks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    simulate_validation_failure: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    total_duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False, default="video-agent-v1")
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    assets: Mapped[list[VideoAsset]] = relationship(
        back_populates="video_job",
        cascade="all, delete-orphan",
        order_by="VideoAsset.scene_number.asc()",
    )


class VideoAsset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Licensed stock media or approved generated asset selected by the Video Agent."""

    __tablename__ = "video_assets"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    video_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("video_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    scene_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    external_asset_id: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    media_url: Mapped[str] = mapped_column(String(512), nullable=False)
    license_type: Mapped[str] = mapped_column(String(64), nullable=False)
    license_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    attribution: Mapped[str | None] = mapped_column(String(256), nullable=True)
    is_licensed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    copyright_cleared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    approved_for_use: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    video_job: Mapped[VideoJob] = relationship(back_populates="assets")


class MediaAsset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized media asset record (stock video/image, generated image, or audio track)."""

    __tablename__ = "media_assets"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    video_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("video_jobs.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    scene_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    external_asset_id: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    media_url: Mapped[str] = mapped_column(String(512), nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    license_type: Mapped[str] = mapped_column(String(64), nullable=False)
    license_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    attribution: Mapped[str | None] = mapped_column(String(256), nullable=True)
    is_licensed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    copyright_cleared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    approved_for_use: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class GeneratedVideo(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Rendered MP4 video output produced by a VideoJob."""

    __tablename__ = "generated_videos"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    video_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("video_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    script_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("scripts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(16), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    filename: Mapped[str] = mapped_column(String(256), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    codec: Mapped[str] = mapped_column(String(64), nullable=False, default="h264/aac")
    content_type: Mapped[str] = mapped_column(String(64), nullable=False, default="video/mp4")
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="passed")
    render_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="template")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
