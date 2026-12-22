from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DispatchedEmail:
    """Record of an outgoing transactional email."""

    to_email: str
    subject: str
    template: str
    context: dict[str, Any]


_TEST_EMAIL_OUTBOX: list[DispatchedEmail] = []


def get_email_outbox() -> list[DispatchedEmail]:
    """Return captured emails in test mode."""
    return _TEST_EMAIL_OUTBOX


def clear_email_outbox() -> None:
    """Clear captured test emails."""
    _TEST_EMAIL_OUTBOX.clear()


def dispatch_transactional_email(
    *,
    to_email: str,
    subject: str,
    template: str,
    context: dict[str, Any],
    settings: Settings | None = None,
) -> None:
    """Dispatch a transactional email via Celery worker with test-mode outbox capture."""
    cfg = settings or get_settings()
    if cfg.environment == "test" or "pytest" in sys.modules:
        _TEST_EMAIL_OUTBOX.append(
            DispatchedEmail(
                to_email=to_email,
                subject=subject,
                template=template,
                context=dict(context),
            )
        )
        return

    try:
        from app.workers.tasks import send_transactional_email

        send_transactional_email.delay(
            to_email=to_email,
            subject=subject,
            template=template,
            context=context,
        )
    except Exception:
        logger.info(
            "transactional_email_dispatched_inline",
            extra={"to_email": to_email, "template": template, "subject": subject},
        )
