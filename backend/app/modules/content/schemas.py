from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ScriptSceneItem(BaseModel):
    """Single scene in a generated or edited video script."""

    scene_number: int = Field(ge=1)
    title: str
    narration: str
    visual_instructions: str
    subtitle_text: str
    duration_seconds: int = Field(ge=5, le=1800)


class ContentProjectCreate(BaseModel):
    """Payload to create a content project from a research report or manual topic."""

    title: str | None = Field(default=None, max_length=512)
    topic: str = Field(min_length=2, max_length=512)
    research_report_id: uuid.UUID | None = None
    discovery_event_id: uuid.UUID | None = None
    audience: str = Field(default="developers", max_length=128)
    language: str = Field(default="en", max_length=64)
    tone: str = Field(default="engaging", max_length=64)
    video_format: str = Field(default="explainer", max_length=64)
    duration_seconds: int = Field(default=180, ge=15, le=3600)
    platform: str = Field(default="youtube", max_length=64)
    content_category: str = Field(default="tech_review", max_length=64)


class ContentProjectResponse(BaseModel):
    """Content project configuration and status."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    created_by_user_id: uuid.UUID | None = None
    research_report_id: uuid.UUID | None = None
    discovery_event_id: uuid.UUID | None = None
    title: str
    topic: str
    audience: str
    language: str
    tone: str
    video_format: str
    duration_seconds: int
    platform: str
    content_category: str
    status: str
    script_count: int = 0
    created_at: datetime
    updated_at: datetime


class ScriptGenerateRequest(BaseModel):
    """Payload to generate a script for a content project."""

    research_report_id: uuid.UUID | None = None
    topic: str | None = Field(default=None, max_length=512)
    audience: str | None = Field(default=None, max_length=128)
    language: str | None = Field(default=None, max_length=64)
    tone: str | None = Field(default=None, max_length=64)
    video_format: str | None = Field(default=None, max_length=64)
    duration_seconds: int | None = Field(default=None, ge=15, le=3600)
    platform: str | None = Field(default=None, max_length=64)
    content_category: str | None = Field(default=None, max_length=64)
    focus_instructions: str | None = Field(default=None, max_length=1000)


class ScriptUpdateRequest(BaseModel):
    """Payload to manually edit script sections and create a new version."""

    title: str | None = Field(default=None, max_length=512)
    tone: str | None = Field(default=None, max_length=64)
    hook: str | None = None
    introduction: str | None = None
    scenes: list[ScriptSceneItem] | None = None
    visual_instructions: str | None = None
    subtitle_text: str | None = None
    conclusion: str | None = None
    call_to_action: str | None = None
    change_summary: str | None = Field(default=None, max_length=512)


ScriptSectionName = Literal[
    "title",
    "hook",
    "introduction",
    "scenes",
    "visual_instructions",
    "subtitle_text",
    "conclusion",
    "call_to_action",
]


class ScriptRegenerateSectionRequest(BaseModel):
    """Payload to regenerate a single section or scene of an existing script."""

    section: ScriptSectionName
    scene_number: int | None = Field(default=None, ge=1)
    instructions: str | None = Field(default=None, max_length=1000)
    tone: str | None = Field(default=None, max_length=64)


class ScriptApprovalRequest(BaseModel):
    """Payload to approve or reject a script."""

    status: Literal["approved", "rejected"]
    notes: str | None = Field(default=None, max_length=1000)


class ScriptTranslateRequest(BaseModel):
    """Payload to translate a script into a target language."""

    target_language: str = Field(min_length=2, max_length=64)
    tone: str | None = Field(default=None, max_length=64)


class ScriptVersionResponse(BaseModel):
    """Version snapshot of a script."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    script_id: uuid.UUID
    version_number: int
    change_type: str
    changed_section: str | None = None
    change_summary: str | None = None
    edited_by_user_id: uuid.UUID | None = None
    title: str
    language: str
    tone: str
    hook: str
    introduction: str
    scenes: list[ScriptSceneItem] = Field(default_factory=list)
    visual_instructions: str
    subtitle_text: str
    conclusion: str
    call_to_action: str
    created_at: datetime


class ScriptResponse(BaseModel):
    """Full script representation with scenes, metadata, and translation link."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    content_project_id: uuid.UUID
    research_report_id: uuid.UUID | None = None
    parent_script_id: uuid.UUID | None = None
    created_by_user_id: uuid.UUID | None = None
    title: str
    language: str
    tone: str
    audience: str
    video_format: str
    duration_seconds: int
    platform: str
    content_category: str
    is_translation: bool
    current_version_number: int
    status: str
    hook: str
    introduction: str
    scenes: list[ScriptSceneItem] = Field(default_factory=list)
    visual_instructions: str
    subtitle_text: str
    conclusion: str
    call_to_action: str
    model_name: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    approval_status: str = "pending"
    approved_by_user_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    approval_notes: str | None = None
    translation_ids: list[uuid.UUID] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
