from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class AdminOverviewResponse(BaseModel):
    """High-level platform KPIs for the admin dashboard."""

    users_count: int
    active_users_count: int
    workspaces_count: int
    active_subscriptions_count: int
    sources_count: int
    unhealthy_sources_count: int
    failed_jobs_count: int
    total_ai_cost_usd: float
    audit_logs_count: int


class AdminBootstrapResponse(BaseModel):
    """Response when activating platform admin in dev/test environments."""

    user_id: uuid.UUID
    email: str
    is_superuser: bool


class AdminUserItem(BaseModel):
    """Platform user summary for admin management."""

    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    is_superuser: bool
    is_verified: bool
    workspace_count: int
    created_at: datetime


class AdminUserUpdateRequest(BaseModel):
    """Admin update payload for user status or privileges."""

    is_active: bool | None = None
    is_superuser: bool | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=255)


class AdminWorkspaceItem(BaseModel):
    """Platform workspace and subscription summary."""

    id: uuid.UUID
    name: str
    slug: str
    owner_id: uuid.UUID
    owner_email: str | None
    is_active: bool
    member_count: int
    subscription_plan: str
    subscription_status: str
    monthly_credit_limit: int
    credits_used: int
    created_at: datetime


class AdminWorkspaceUpdateRequest(BaseModel):
    """Admin update payload for workspace status and subscription plan."""

    is_active: bool | None = None
    subscription_plan: Literal["free", "creator", "pro", "agency"] | None = None
    subscription_status: Literal["active", "past_due", "canceled", "trialing"] | None = None
    monthly_credit_limit: int | None = Field(default=None, ge=0, le=10_000_000)


class AdminSourceItem(BaseModel):
    """Source and connector health summary across all workspaces."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    workspace_name: str
    name: str
    connector_type: str
    endpoint_url: str
    is_active: bool
    health_status: str
    verification_status: str
    consecutive_failures: int
    total_failures: int
    last_error: str | None
    last_polled_at: datetime | None
    last_success_at: datetime | None
    last_failure_at: datetime | None


class AdminSourceUpdateRequest(BaseModel):
    """Admin update payload for source activation or health reset."""

    is_active: bool | None = None
    reset_health: bool = False


class AdminIngestionRunItem(BaseModel):
    """Ingestion run history entry across workspaces."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    source_id: uuid.UUID
    source_name: str
    status: str
    outcome: str
    fetched_count: int
    new_count: int
    duplicate_count: int
    retry_count: int
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None


class AdminJobItem(BaseModel):
    """Unified job oversight entry for research, video, agent, and social jobs."""

    id: uuid.UUID
    job_type: Literal["research", "video", "agent", "social_publish"]
    workspace_id: uuid.UUID
    title_or_name: str
    status: str
    model_or_provider: str | None
    estimated_cost_usd: float
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class AdminJobsResponse(BaseModel):
    """Grouped and failed job views for pipeline oversight."""

    research_jobs: list[AdminJobItem]
    video_jobs: list[AdminJobItem]
    agent_runs: list[AdminJobItem]
    failed_jobs: list[AdminJobItem]


class AdminProviderCostSummary(BaseModel):
    """Aggregated AI usage and cost per provider/model."""

    model_name: str
    operation_type: str
    usage_count: int
    input_tokens: int
    output_tokens: int
    credits_charged: int
    estimated_cost_usd: float


class AdminUsageRecordItem(BaseModel):
    """Individual AI usage record for cost auditing."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    operation_type: str
    model_name: str | None
    input_tokens: int
    output_tokens: int
    credits_charged: int
    estimated_cost_usd: float
    created_at: datetime


class AdminCostMonitoringResponse(BaseModel):
    """AI provider usage and cost monitoring summary."""

    total_estimated_cost_usd: float
    total_credits_charged: int
    total_input_tokens: int
    total_output_tokens: int
    by_model: list[AdminProviderCostSummary]
    recent_records: list[AdminUsageRecordItem]


class AdminSocialIntegrationItem(BaseModel):
    """Connected social platform integration status."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    platform: str
    account_handle: str
    display_name: str
    status: str
    official_api_name: str
    token_expires_at: datetime | None
    last_refreshed_at: datetime | None


class AdminConnectorSummaryItem(BaseModel):
    """Aggregated connector health by connector_type."""

    connector_type: str
    total_sources: int
    active_sources: int
    healthy_sources: int
    degraded_or_failing_sources: int


class AdminIntegrationsResponse(BaseModel):
    """Platform integration status across social platforms and ingestion connectors."""

    social_accounts: list[AdminSocialIntegrationItem]
    connector_summaries: list[AdminConnectorSummaryItem]


class AdminErrorLogItem(BaseModel):
    """Aggregated platform error log entry from failed jobs, runs, and connectors."""

    source_kind: str
    source_id: str
    workspace_id: str | None
    title: str
    error_message: str
    occurred_at: datetime


class AdminAuditLogItem(BaseModel):
    """Serialized admin audit log entry."""

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_email: str
    action: str
    target_type: str
    target_id: str
    summary: str
    details_json: dict[str, Any]
    created_at: datetime
