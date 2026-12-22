from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.jobs.models import BackgroundJob


def create_or_get_background_job(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_type: str,
    agent_name: str,
    idempotency_key: str | None = None,
    model_name: str | None = None,
    provider_name: str | None = None,
    max_retries: int = 3,
    input_payload: dict[str, Any] | None = None,
) -> tuple[BackgroundJob, bool]:
    """Create a persistent job or return the existing one for the same idempotency key."""
    if idempotency_key:
        existing = db.scalar(
            select(BackgroundJob).where(
                BackgroundJob.workspace_id == workspace_id,
                BackgroundJob.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            return existing, False

    job = BackgroundJob(
        workspace_id=workspace_id,
        job_type=job_type,
        agent_name=agent_name,
        state="pending",
        progress_pct=0,
        progress_message="Queued",
        idempotency_key=idempotency_key,
        model_name=model_name,
        provider_name=provider_name,
        max_retries=max_retries,
        input_payload=input_payload or {},
    )
    try:
        with db.begin_nested():
            db.add(job)
            db.flush()
        return job, True
    except IntegrityError:
        if idempotency_key:
            existing = db.scalar(
                select(BackgroundJob).where(
                    BackgroundJob.workspace_id == workspace_id,
                    BackgroundJob.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                return existing, False
        raise


def mark_job_running(
    db: Session,
    job: BackgroundJob,
    *,
    progress_pct: int = 5,
    progress_message: str = "Running",
) -> BackgroundJob:
    job.state = "running"
    job.progress_pct = max(0, min(100, progress_pct))
    job.progress_message = progress_message
    if job.started_at is None:
        job.started_at = datetime.now(UTC)
    db.flush()
    return job


def update_job_progress(
    db: Session,
    job: BackgroundJob,
    *,
    progress_pct: int,
    progress_message: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
    model_name: str | None = None,
    provider_name: str | None = None,
) -> BackgroundJob:
    job.progress_pct = max(0, min(100, progress_pct))
    job.progress_message = progress_message
    job.input_tokens += max(0, input_tokens)
    job.output_tokens += max(0, output_tokens)
    job.total_tokens = job.input_tokens + job.output_tokens
    job.estimated_cost_usd = round(job.estimated_cost_usd + max(0.0, estimated_cost_usd), 6)
    if model_name:
        job.model_name = model_name
    if provider_name:
        job.provider_name = provider_name
    db.flush()
    return job


def mark_job_waiting_approval(
    db: Session,
    job: BackgroundJob,
    *,
    progress_pct: int = 80,
    progress_message: str = "Waiting for human approval before publishing",
    output_reference: str | None = None,
) -> BackgroundJob:
    job.state = "waiting_approval"
    job.progress_pct = max(0, min(100, progress_pct))
    job.progress_message = progress_message
    if output_reference:
        job.output_reference = output_reference
    db.flush()
    return job


def mark_job_retrying(
    db: Session,
    job: BackgroundJob,
    *,
    failure_details: str,
) -> BackgroundJob:
    job.state = "retrying"
    job.retry_count += 1
    job.failure_details = failure_details
    job.progress_message = f"Retrying (attempt {job.retry_count}/{job.max_retries})"
    db.flush()
    return job


def mark_job_succeeded(
    db: Session,
    job: BackgroundJob,
    *,
    output_reference: str | None = None,
    result_payload: dict[str, Any] | None = None,
    progress_message: str = "Completed",
) -> BackgroundJob:
    job.state = "succeeded"
    job.progress_pct = 100
    job.progress_message = progress_message
    job.failure_details = None
    if output_reference is not None:
        job.output_reference = output_reference
    if result_payload is not None:
        job.result_payload = result_payload
    job.completed_at = datetime.now(UTC)
    db.flush()
    return job


def mark_job_failed(
    db: Session,
    job: BackgroundJob,
    *,
    failure_details: str,
    output_reference: str | None = None,
) -> BackgroundJob:
    job.state = "failed"
    job.failure_details = failure_details
    job.progress_message = "Failed"
    if output_reference is not None:
        job.output_reference = output_reference
    job.completed_at = datetime.now(UTC)
    db.flush()
    return job


def list_background_jobs(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    state: str | None = None,
    agent_name: str | None = None,
    limit: int = 50,
) -> tuple[list[BackgroundJob], int]:
    filters = [BackgroundJob.workspace_id == workspace_id]
    if state:
        filters.append(BackgroundJob.state == state)
    if agent_name:
        filters.append(BackgroundJob.agent_name == agent_name)

    total = db.scalar(select(func.count(BackgroundJob.id)).where(*filters)) or 0
    items = list(
        db.scalars(
            select(BackgroundJob)
            .where(*filters)
            .order_by(BackgroundJob.created_at.desc())
            .limit(limit)
        ).all()
    )
    return items, int(total)


def get_background_job(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> BackgroundJob:
    job = db.scalar(
        select(BackgroundJob).where(
            BackgroundJob.id == job_id,
            BackgroundJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise NotFoundError("Background job not found")
    return job
