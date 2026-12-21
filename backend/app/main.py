from typing import Any

import psycopg
import redis
from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings


def check_postgres(database_url: str) -> bool:
    """Verify PostgreSQL connectivity with a short timeout."""
    try:
        with psycopg.connect(database_url, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return True
    except Exception:
        return False


def check_redis(redis_url: str) -> bool:
    """Verify Redis connectivity with a short timeout."""
    try:
        client = redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
        return bool(client.ping())
    except Exception:
        return False


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or get_settings()

    application = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        debug=cfg.debug,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "service": cfg.app_name,
            "environment": cfg.environment,
        }

    @application.get("/ready", tags=["system"])
    def ready(response: Response) -> dict[str, Any]:
        pg_ok = check_postgres(cfg.database_url)
        redis_ok = check_redis(cfg.redis_url)
        all_ready = pg_ok and redis_ok

        if not all_ready:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

        return {
            "status": "ready" if all_ready else "not_ready",
            "checks": {
                "postgres": "ok" if pg_ok else "unavailable",
                "redis": "ok" if redis_ok else "unavailable",
            },
        }

    return application


app = create_app()
