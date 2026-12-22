from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ContentProject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Content production project configured from a research report or manual topic."""

    __tablename__ = "content_projects"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    research_report_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_reports.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    discovery_event_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("discovery_events.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    topic: Mapped[str] = mapped_column(String(512), nullable=False)
    audience: Mapped[str] = mapped_column(String(128), nullable=False, default="developers")
    language: Mapped[str] = mapped_column(String(64), nullable=False, default="en")
    tone: Mapped[str] = mapped_column(String(64), nullable=False, default="engaging")
    video_format: Mapped[str] = mapped_column(String(64), nullable=False, default="explainer")
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    platform: Mapped[str] = mapped_column(String(64), nullable=False, default="youtube")
    content_category: Mapped[str] = mapped_column(String(64), nullable=False, default="tech_review")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")

    scripts: Mapped[list[Script]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="Script.created_at.desc()",
    )


class Script(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Generated or translated video script with structured scenes and version tracking."""

    __tablename__ = "scripts"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    content_project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("content_projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    research_report_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_reports.id", ondelete="SET NULL"),
        nullable=True,
    )
    parent_script_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("scripts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    language: Mapped[str] = mapped_column(String(64), nullable=False, default="en")
    tone: Mapped[str] = mapped_column(String(64), nullable=False, default="engaging")
    audience: Mapped[str] = mapped_column(String(128), nullable=False, default="developers")
    video_format: Mapped[str] = mapped_column(String(64), nullable=False, default="explainer")
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    platform: Mapped[str] = mapped_column(String(64), nullable=False, default="youtube")
    content_category: Mapped[str] = mapped_column(String(64), nullable=False, default="tech_review")
    is_translation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    current_version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ready")
    hook: Mapped[str] = mapped_column(Text, nullable=False)
    introduction: Mapped[str] = mapped_column(Text, nullable=False)
    scenes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    visual_instructions: Mapped[str] = mapped_column(Text, nullable=False)
    subtitle_text: Mapped[str] = mapped_column(Text, nullable=False)
    conclusion: Mapped[str] = mapped_column(Text, nullable=False)
    call_to_action: Mapped[str] = mapped_column(Text, nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False, default="script-agent-v1")
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    approval_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", index=True
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    project: Mapped[ContentProject] = relationship(back_populates="scripts")
    versions: Mapped[list[ScriptVersion]] = relationship(
        back_populates="script",
        cascade="all, delete-orphan",
        order_by="ScriptVersion.version_number.desc()",
    )
    scene_rows: Mapped[list[ScriptScene]] = relationship(
        back_populates="script",
        cascade="all, delete-orphan",
        order_by="ScriptScene.scene_number.asc()",
    )


class ScriptVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable snapshot of a script at a specific version number."""

    __tablename__ = "script_versions"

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
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    change_type: Mapped[str] = mapped_column(String(64), nullable=False)
    changed_section: Mapped[str | None] = mapped_column(String(64), nullable=True)
    change_summary: Mapped[str | None] = mapped_column(String(512), nullable=True)
    edited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    language: Mapped[str] = mapped_column(String(64), nullable=False)
    tone: Mapped[str] = mapped_column(String(64), nullable=False)
    hook: Mapped[str] = mapped_column(Text, nullable=False)
    introduction: Mapped[str] = mapped_column(Text, nullable=False)
    scenes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    visual_instructions: Mapped[str] = mapped_column(Text, nullable=False)
    subtitle_text: Mapped[str] = mapped_column(Text, nullable=False)
    conclusion: Mapped[str] = mapped_column(Text, nullable=False)
    call_to_action: Mapped[str] = mapped_column(Text, nullable=False)

    script: Mapped[Script] = relationship(back_populates="versions")


class ScriptScene(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized scene record linked to a generated or edited script."""

    __tablename__ = "scenes"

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
    scene_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    narration: Mapped[str] = mapped_column(Text, nullable=False)
    visual_instructions: Mapped[str] = mapped_column(Text, nullable=False)
    subtitle_text: Mapped[str] = mapped_column(Text, nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    script: Mapped[Script] = relationship(back_populates="scene_rows")
