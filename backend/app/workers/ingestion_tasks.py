from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from celery import Celery
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_session_factory
from app.db.session import get_session_factory as _db_get_session_factory
from app.modules.sources.models import IngestionRun, Source
from app.workers.base import BaseJobTask
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _resolve_session_factory() -> Any:
    if get_session_factory is not _db_get_session_factory:
        return get_session_factory()
    from app.workers import tasks as tasks_mod

    if tasks_mod.get_session_factory is not _db_get_session_factory:
        return tasks_mod.get_session_factory()
    return get_session_factory()


def build_ingestion_beat_schedule(settings: Settings | None = None) -> dict[str, dict[str, Any]]:
    """Build configurable Celery Beat schedules for source polling and retries."""
    cfg = settings or get_settings()
    return {
        "poll-due-sources-configurable": {
            "task": "app.worker.poll_due_sources",
            "schedule": float(cfg.ingestion_poll_interval_seconds),
        },
        "retry-due-sources-configurable": {
            "task": "app.worker.retry_due_sources",
            "schedule": float(cfg.ingestion_retry_interval_seconds),
        },
    }


def configure_ingestion_beat(app: Celery, settings: Settings | None = None) -> dict[str, Any]:
    """Merge configurable ingestion Beat polling entries into a Celery app's beat_schedule."""
    schedule = dict(app.conf.beat_schedule or {})
    schedule.update(build_ingestion_beat_schedule(settings))
    app.conf.beat_schedule = schedule
    return schedule


def record_ingestion_failure(
    db: Session,
    *,
    source: Source,
    error_message: str,
    retry_count: int | None = None,
    retry_of_run_id: uuid.UUID | None = None,
    idempotency_key: str | None = None,
) -> IngestionRun:
    """Persist a failed IngestionRun and update source health, failure, and retry counters."""
    now = datetime.now(UTC)
    effective_retry_count = (
        retry_count if retry_count is not None else int(source.retry_count or 0) + 1
    )
    source.consecutive_failures = int(source.consecutive_failures or 0) + 1
    source.total_failures = int(source.total_failures or 0) + 1
    source.retry_count = effective_retry_count
    source.last_failure_at = now
    source.last_error = error_message[:1000]

    max_retries = int(source.max_retries or 3)
    if source.consecutive_failures > max_retries:
        source.health_status = "unhealthy"
        source.next_retry_at = None
    else:
        source.health_status = "degraded"
        backoff_seconds = min(3600, 60 * (2 ** max(0, source.consecutive_failures - 1)))
        source.next_retry_at = now + timedelta(seconds=backoff_seconds)

    run = IngestionRun(
        workspace_id=source.workspace_id,
        source_id=source.id,
        idempotency_key=idempotency_key or f"failure:{source.id}:{uuid.uuid4().hex[:12]}",
        status="failed",
        outcome="failed",
        retry_count=effective_retry_count,
        retry_of_run_id=retry_of_run_id,
        error_message=error_message[:1000],
        started_at=now,
        completed_at=now,
    )
    db.add(source)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


@celery_app.task(name="app.worker.ingest_source", base=BaseJobTask, bind=True)
def ingest_source_task(
    self: BaseJobTask,
    *,
    source_id: str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Run idempotent ingestion for a single source with failure recording."""
    from app.modules.sources.service import ingest_source

    session_factory = _resolve_session_factory()
    with session_factory() as db:
        source = db.scalar(
            select(Source).where(
                Source.id == uuid.UUID(source_id),
                Source.deleted_at.is_(None),
                Source.is_active.is_(True),
            )
        )
        if source is None:
            return {"status": "skipped", "reason": "source_inactive_or_missing"}
        try:
            run = ingest_source(
                db,
                source=source,
                idempotency_key=idempotency_key,
                raise_on_duplicate_run=False,
            )
        except Exception as exc:
            logger.exception("ingest_source_unexpected_error", extra={"source_id": source_id})
            failed_run = record_ingestion_failure(
                db,
                source=source,
                error_message=str(exc),
                idempotency_key=idempotency_key,
            )
            return {
                "status": failed_run.status,
                "run_id": str(failed_run.id),
                "retry_count": failed_run.retry_count,
                "error_message": failed_run.error_message,
            }
        if run is None:
            return {"status": "duplicate_window_skipped", "source_id": source_id}
        return {
            "status": run.status,
            "run_id": str(run.id),
            "fetched_count": run.fetched_count,
            "new_count": run.new_count,
            "duplicate_count": run.duplicate_count,
            "retry_count": run.retry_count,
        }


@celery_app.task(name="app.worker.poll_due_sources", base=BaseJobTask, bind=True)
def poll_due_sources(self: BaseJobTask) -> dict[str, int]:
    """Find active sources due for polling and execute idempotent ingestion."""
    from app.modules.sources.service import compute_window_idempotency_key, ingest_source

    now = datetime.now(UTC)
    session_factory = _resolve_session_factory()
    dispatched = 0
    skipped = 0
    failed = 0
    with session_factory() as db:
        due_sources = db.scalars(
            select(Source).where(
                Source.deleted_at.is_(None),
                Source.is_active.is_(True),
                or_(Source.next_poll_at.is_(None), Source.next_poll_at <= now),
            )
        ).all()
        for source in due_sources:
            window_key = compute_window_idempotency_key(
                source.id, source.poll_interval_seconds, at=now
            )
            try:
                run = ingest_source(
                    db,
                    source=source,
                    idempotency_key=window_key,
                    raise_on_duplicate_run=False,
                )
            except Exception as exc:
                logger.exception(
                    "poll_due_sources_unexpected_error", extra={"source_id": str(source.id)}
                )
                record_ingestion_failure(
                    db,
                    source=source,
                    error_message=str(exc),
                    idempotency_key=window_key,
                )
                failed += 1
                continue
            if run is None:
                skipped += 1
            else:
                dispatched += 1
                if run.status == "failed":
                    failed += 1
    return {"polled": dispatched, "skipped": skipped, "failed": failed}


@celery_app.task(name="app.worker.retry_due_sources", base=BaseJobTask, bind=True)
def retry_due_sources(self: BaseJobTask) -> dict[str, int]:
    """Retry failed sources whose exponential-backoff next_retry_at has arrived."""
    from app.modules.sources.service import retry_source_ingestion

    now = datetime.now(UTC)
    session_factory = _resolve_session_factory()
    retried = 0
    succeeded = 0
    failed = 0
    with session_factory() as db:
        due_retries = db.scalars(
            select(Source).where(
                Source.deleted_at.is_(None),
                Source.is_active.is_(True),
                Source.next_retry_at.is_not(None),
                Source.next_retry_at <= now,
                Source.consecutive_failures > 0,
                Source.consecutive_failures <= Source.max_retries,
            )
        ).all()
        for source in due_retries:
            run = retry_source_ingestion(db, source=source)
            retried += 1
            if run.status == "completed":
                succeeded += 1
            else:
                failed += 1
    return {"retried": retried, "succeeded": succeeded, "failed": failed}
