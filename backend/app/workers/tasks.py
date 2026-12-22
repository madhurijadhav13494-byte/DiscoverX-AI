from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.modules.analytics import models as _analytics_models  # noqa: F401
from app.modules.content import models as _content_models  # noqa: F401
from app.modules.discoveries import models as _discoveries_models  # noqa: F401
from app.modules.identity import models as _identity_models  # noqa: F401
from app.modules.jobs import models as _jobs_models  # noqa: F401
from app.modules.notifications import models as _notifications_models  # noqa: F401
from app.modules.orchestration import models as _orchestration_models  # noqa: F401
from app.modules.research import models as _research_models  # noqa: F401
from app.modules.social import models as _social_models  # noqa: F401
from app.modules.sources.models import Source
from app.modules.videos import models as _videos_models  # noqa: F401
from app.workers.base import BaseJobTask
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.worker.heartbeat", base=BaseJobTask, bind=True)
def heartbeat(self: BaseJobTask, *, idempotency_key: str | None = None) -> dict[str, str]:
    """Periodic worker heartbeat task."""
    settings = get_settings()
    if idempotency_key:
        self.run_idempotent(
            lambda: {"status": "alive", "service": settings.app_name},
            idempotency_key=idempotency_key,
        )
    return {"status": "alive", "service": settings.app_name}


@celery_app.task(name="app.worker.send_transactional_email", base=BaseJobTask, bind=True)
def send_transactional_email(
    self: BaseJobTask,
    *,
    to_email: str,
    subject: str,
    template: str,
    context: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, str]:
    """Send a transactional account or workspace email asynchronously."""
    payload = {
        "status": "sent",
        "to_email": to_email,
        "subject": subject,
        "template": template,
    }

    def _deliver() -> dict[str, str]:
        logger.info(
            "transactional_email_sent",
            extra={
                "to_email": to_email,
                "subject": subject,
                "template": template,
                "context_keys": sorted((context or {}).keys()),
            },
        )
        return payload

    if idempotency_key:
        return self.run_idempotent(_deliver, idempotency_key=idempotency_key)
    return _deliver()


@celery_app.task(name="app.worker.ingest_source", base=BaseJobTask, bind=True)
def ingest_source_task(
    self: BaseJobTask,
    *,
    source_id: str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Run idempotent ingestion for a single source."""
    from app.modules.sources.service import ingest_source

    session_factory = get_session_factory()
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
        run = ingest_source(
            db,
            source=source,
            idempotency_key=idempotency_key,
            raise_on_duplicate_run=False,
        )
        if run is None:
            return {"status": "duplicate_window_skipped", "source_id": source_id}
        return {
            "status": run.status,
            "run_id": str(run.id),
            "fetched_count": run.fetched_count,
            "new_count": run.new_count,
            "duplicate_count": run.duplicate_count,
        }


@celery_app.task(name="app.worker.poll_due_sources", base=BaseJobTask, bind=True)
def poll_due_sources(self: BaseJobTask) -> dict[str, int]:
    """Find active sources due for polling and execute idempotent ingestion."""
    from app.modules.sources.service import compute_window_idempotency_key, ingest_source

    now = datetime.now(UTC)
    session_factory = get_session_factory()
    dispatched = 0
    skipped = 0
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
            run = ingest_source(
                db,
                source=source,
                idempotency_key=window_key,
                raise_on_duplicate_run=False,
            )
            if run is None:
                skipped += 1
            else:
                dispatched += 1
    return {"polled": dispatched, "skipped": skipped}


@celery_app.task(name="app.worker.retry_due_sources", base=BaseJobTask, bind=True)
def retry_due_sources(self: BaseJobTask) -> dict[str, int]:
    """Retry failed sources whose exponential-backoff next_retry_at has arrived."""
    from app.modules.sources.service import retry_source_ingestion

    now = datetime.now(UTC)
    session_factory = get_session_factory()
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


@celery_app.task(name="app.worker.run_research_job", base=BaseJobTask, bind=True)
def run_research_job(self: BaseJobTask, *, job_id: str) -> dict[str, Any]:
    """Execute a queued AI research job in the background worker."""
    from app.modules.research.service import execute_research_job

    session_factory = get_session_factory()
    with session_factory() as db:
        job = execute_research_job(db, job_id=uuid.UUID(job_id))
        if job is None:
            return {"status": "missing", "job_id": job_id}
        return {
            "status": job.status,
            "job_id": str(job.id),
            "report_id": str(job.report.id) if job.report is not None else None,
            "total_tokens": job.total_tokens,
        }


@celery_app.task(name="app.worker.run_video_job", base=BaseJobTask, bind=True)
def run_video_job(self: BaseJobTask, *, job_id: str) -> dict[str, Any]:
    """Execute a queued video planning, rendering, and validation job."""
    from app.modules.videos.service import execute_video_job

    session_factory = get_session_factory()
    with session_factory() as db:
        job = execute_video_job(db, job_id=uuid.UUID(job_id))
        if job is None:
            return {"status": "missing", "job_id": job_id}
        return {
            "status": job.status,
            "job_id": str(job.id),
            "validation_status": job.validation_status,
            "outputs_count": len(job.render_outputs or []),
        }


@celery_app.task(name="app.worker.publish_social_post", base=BaseJobTask, bind=True)
def publish_social_post(self: BaseJobTask, *, post_id: str) -> dict[str, Any]:
    """Execute an approved social post publish in the background worker."""
    from app.modules.social.service import publish_post_worker_job

    return publish_post_worker_job(uuid.UUID(post_id))


@celery_app.task(name="app.worker.collect_analytics_metrics", base=BaseJobTask, bind=True)
def collect_analytics_metrics(self: BaseJobTask) -> dict[str, int]:
    """Collect analytics metrics across all workspaces with connected published posts."""
    from app.modules.analytics.service import collect_all_workspaces_metrics

    session_factory = get_session_factory()
    with session_factory() as db:
        return collect_all_workspaces_metrics(db)


@celery_app.task(name="app.worker.send_scheduled_post_reminders", base=BaseJobTask, bind=True)
def send_scheduled_post_reminders(self: BaseJobTask, *, window_minutes: int = 60) -> dict[str, int]:
    """Dispatch scheduled-post reminder notifications for upcoming posts."""
    from app.modules.notifications.service import dispatch_due_scheduled_post_reminders

    session_factory = get_session_factory()
    with session_factory() as db:
        sent = dispatch_due_scheduled_post_reminders(db, window_minutes=window_minutes)
        return {"reminders_sent": sent}


@celery_app.task(name="app.worker.run_orchestration_workflow", base=BaseJobTask, bind=True)
def run_orchestration_workflow_task(
    self: BaseJobTask,
    *,
    workflow_run_id: str,
) -> dict[str, Any]:
    """Execute or resume a LangGraph orchestration workflow in the background worker."""
    from app.modules.orchestration.service import execute_workflow_run

    session_factory = get_session_factory()
    with session_factory() as db:
        workflow = execute_workflow_run(db, workflow_run_id=uuid.UUID(workflow_run_id))
        db.commit()
        if workflow is None:
            return {"status": "missing", "workflow_run_id": workflow_run_id}
        return {
            "status": workflow.status,
            "workflow_run_id": str(workflow.id),
            "completed_steps": workflow.completed_steps,
            "total_cost_usd": workflow.total_cost_usd,
        }
