from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.models import ProviderUsage


def record_provider_usage(
    db: Session,
    *,
    workspace_id: uuid.UUID | None,
    research_job_id: uuid.UUID | None = None,
    agent_run_id: uuid.UUID | None = None,
    agent_name: str = "research_agent",
    provider: str = "openrouter",
    model_name: str,
    status: str = "completed",
    input_tokens: int = 0,
    output_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
    retries: int = 0,
    failures: int = 0,
    fallback_used: bool = False,
    duration_ms: int = 0,
    error_message: str | None = None,
    metadata_json: dict[str, Any] | None = None,
    commit: bool = False,
) -> ProviderUsage:
    """Persist an observability record in provider_usage for an AI provider execution."""
    record = ProviderUsage(
        workspace_id=workspace_id,
        research_job_id=research_job_id,
        agent_run_id=agent_run_id,
        agent_name=agent_name,
        provider=provider,
        model_name=model_name,
        status=status,
        input_tokens=max(0, input_tokens),
        output_tokens=max(0, output_tokens),
        total_tokens=max(0, input_tokens) + max(0, output_tokens),
        estimated_cost_usd=max(0.0, round(estimated_cost_usd, 6)),
        retries=max(0, retries),
        failures=max(0, failures),
        fallback_used=fallback_used,
        duration_ms=max(0, duration_ms),
        error_message=error_message,
        metadata_json=metadata_json or {},
    )
    db.add(record)
    if commit:
        db.commit()
        db.refresh(record)
    else:
        db.flush()
    return record


def list_provider_usage(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    research_job_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[ProviderUsage]:
    """List provider_usage records for a workspace or specific research job."""
    stmt = select(ProviderUsage).where(ProviderUsage.workspace_id == workspace_id)
    if research_job_id is not None:
        stmt = stmt.where(ProviderUsage.research_job_id == research_job_id)
    return list(db.scalars(stmt.order_by(ProviderUsage.created_at.desc()).limit(limit)).all())
