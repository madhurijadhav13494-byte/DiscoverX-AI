from __future__ import annotations

from app.core.config import get_settings
from app.workers.base import BaseJobTask
from app.workers.celery_app import celery_app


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
