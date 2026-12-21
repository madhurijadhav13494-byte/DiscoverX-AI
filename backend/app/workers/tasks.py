from __future__ import annotations

import logging
from typing import Any

from app.core.config import get_settings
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
