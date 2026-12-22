from __future__ import annotations

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "discoverx_ai",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks", "app.workers.ingestion_tasks", "app.workers.video_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "system-heartbeat-every-minute": {
            "task": "app.worker.heartbeat",
            "schedule": 60.0,
        },
        "poll-due-sources-every-minute": {
            "task": "app.worker.poll_due_sources",
            "schedule": float(settings.ingestion_poll_interval_seconds),
        },
        "retry-due-sources-every-minute": {
            "task": "app.worker.retry_due_sources",
            "schedule": float(settings.ingestion_retry_interval_seconds),
        },
        "collect-analytics-metrics-every-15m": {
            "task": "app.worker.collect_analytics_metrics",
            "schedule": 900.0,
        },
    },
)
