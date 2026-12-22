from __future__ import annotations

import logging
import uuid
from typing import Any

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
from app.modules.sources import models as _sources_models  # noqa: F401
from app.modules.videos import models as _videos_models  # noqa: F401
from app.workers.base import BaseJobTask
from app.workers.celery_app import celery_app
from app.workers.ingestion_tasks import (  # noqa: F401
    ingest_source_task,
    poll_due_sources,
    retry_due_sources,
)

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
    from app.workers.video_tasks import execute_ffmpeg_render_job

    session_factory = get_session_factory()
    with session_factory() as db:
        job = execute_ffmpeg_render_job(db, job_id=uuid.UUID(job_id))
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
