from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BackgroundJobResponse(BaseModel):
    """Observable background job status and telemetry record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    job_type: str
    agent_name: str
    state: str
    progress_pct: int = Field(ge=0, le=100)
    progress_message: str | None = None
    idempotency_key: str | None = None
    model_name: str | None = None
    provider_name: str | None = None
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    estimated_cost_usd: float = Field(ge=0.0)
    retry_count: int = Field(ge=0)
    max_retries: int = Field(ge=0)
    failure_details: str | None = None
    output_reference: str | None = None
    result_payload: dict[str, Any] | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class BackgroundJobListResponse(BaseModel):
    """Paginated/filtered list of background jobs."""

    items: list[BackgroundJobResponse]
    total: int
