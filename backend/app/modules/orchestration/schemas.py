from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentLimits(BaseModel):
    """Execution guardrails enforced on each agent node."""

    max_steps: int = Field(default=6, ge=1, le=50)
    max_tokens: int = Field(default=4096, ge=1, le=128000)
    timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    max_retries: int = Field(default=2, ge=0, le=10)


class AgentExecutionContext(BaseModel):
    """Runtime execution context passed to every pipeline agent."""

    workspace_id: uuid.UUID
    workflow_run_id: uuid.UUID
    user_id: uuid.UUID | None = None
    provider_name: str = "deterministic"
    model_name: str = "deterministic-rule-v1"
    limits: AgentLimits = Field(default_factory=AgentLimits)
    approved_tools: tuple[str, ...] = ()


class AgentStepResult(BaseModel):
    """Typed result returned by an agent node."""

    status: Literal["completed", "failed"] = "completed"
    output_data: dict[str, Any] = Field(default_factory=dict)
    tools_used: list[str] = Field(default_factory=list)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)
    duration_ms: int = Field(default=1, ge=0)
    provider_name: str = "deterministic"
    model_name: str = "deterministic-rule-v1"
    error_message: str | None = None


class DiscoveryStageOutput(BaseModel):
    topic: str
    category: str
    opportunity_score: float
    summary: str


class ResearchStageOutput(BaseModel):
    report_title: str
    key_findings: list[str]
    claims_verified: int


class ScriptStageOutput(BaseModel):
    hook: str
    outline: list[str]
    script_text: str


class VideoStageOutput(BaseModel):
    storyboard_scenes: int
    render_provider: str
    asset_reference: str


class PublishingStageOutput(BaseModel):
    platforms: list[str]
    compatibility_checked: bool
    publish_status: str
    published_references: list[str]


class PipelineStartRequest(BaseModel):
    """Request to start an asynchronous LangGraph orchestration pipeline."""

    topic: str = Field(min_length=2, max_length=300)
    discovery_event_id: uuid.UUID | None = None
    target_platforms: list[str] = Field(default_factory=lambda: ["youtube"])
    require_publish_approval: bool = True
    provider_name: str = Field(default="deterministic", min_length=1, max_length=64)
    model_name: str = Field(default="deterministic-rule-v1", min_length=1, max_length=120)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=255)
    extra_agents: list[str] = Field(default_factory=list)
    limits: AgentLimits = Field(default_factory=AgentLimits)


class WorkflowApprovalRequest(BaseModel):
    """Human-in-the-loop decision for a workflow paused before publishing."""

    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=500)


class WorkflowCheckpointResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_run_id: uuid.UUID
    step_name: str
    step_index: int
    status: str
    agent_run_id: uuid.UUID | None = None
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    duration_ms: int
    error_message: str | None = None
    created_at: datetime


class WorkflowRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    initiated_by_user_id: uuid.UUID | None = None
    background_job_id: uuid.UUID | None = None
    pipeline_name: str
    status: str
    current_step: str | None = None
    planned_steps: list[str]
    completed_steps: list[str]
    require_publish_approval: bool
    approval_status: str
    approved_by_user_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    approval_comment: str | None = None
    idempotency_key: str | None = None
    provider_name: str
    model_name: str
    state_json: dict[str, Any]
    checkpoint_version: int
    total_input_tokens: int
    total_output_tokens: int
    total_cost_usd: float
    failed_step: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    checkpoints: list[WorkflowCheckpointResponse] = Field(default_factory=list)


class WorkflowRunListResponse(BaseModel):
    items: list[WorkflowRunResponse]
    total: int


class RegisteredAgentInfo(BaseModel):
    name: str
    description: str
    approved_tools: list[str]
    requires_human_approval: bool
    default_limits: AgentLimits
    output_schema_name: str
