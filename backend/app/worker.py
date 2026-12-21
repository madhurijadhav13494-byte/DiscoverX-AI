from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "discoverx_ai",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "system-heartbeat-every-minute": {
            "task": "app.worker.heartbeat",
            "schedule": 60.0,
        },
    },
)


@celery_app.task(name="app.worker.heartbeat")
def heartbeat() -> dict[str, str]:
    """Periodic worker heartbeat task."""
    return {"status": "alive", "service": settings.app_name}
