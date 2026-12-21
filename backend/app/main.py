import urllib.request
from typing import Any

import psycopg
import redis
from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.errors import CorrelationIdMiddleware, register_exception_handlers
from app.core.logging import RequestLoggingMiddleware, configure_logging
from app.core.telemetry import configure_telemetry
from app.db.session import get_alembic_status
from app.modules.identity.router import router as identity_router
from app.modules.identity.tenant import TenantContextMiddleware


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


def check_minio(endpoint: str, secure: bool = False) -> bool:
    """Verify MinIO object storage liveness with a short timeout."""
    scheme = "https" if secure else "http"
    url = f"{scheme}://{endpoint}/minio/health/live"
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:  # noqa: S310
            return 200 <= resp.status < 300
    except Exception:
        return False


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(level=cfg.log_level, json_format=cfg.log_json)

    application = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        debug=cfg.debug,
    )

    register_exception_handlers(application)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(TenantContextMiddleware, settings=cfg)
    application.add_middleware(RequestLoggingMiddleware)
    configure_telemetry(application, cfg)
    application.add_middleware(CorrelationIdMiddleware)

    application.include_router(identity_router)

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

    @application.get("/system/status", tags=["system"])
    def system_status(response: Response) -> dict[str, Any]:
        pg_ok = check_postgres(cfg.database_url)
        redis_ok = check_redis(cfg.redis_url)
        minio_ok = check_minio(cfg.minio_endpoint, cfg.minio_secure)
        alembic_info = (
            get_alembic_status(cfg.database_url)
            if pg_ok
            else {
                "alembic_revision": None,
                "alembic_head": None,
                "migration_current": False,
            }
        )
        all_ok = pg_ok and redis_ok and minio_ok

        if not all_ok:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

        return {
            "status": "ok" if all_ok else "degraded",
            "service": cfg.app_name,
            "environment": cfg.environment,
            "checks": {
                "postgres": "ok" if pg_ok else "unavailable",
                "redis": "ok" if redis_ok else "unavailable",
                "minio": "ok" if minio_ok else "unavailable",
            },
            "database": alembic_info,
        }

    return application


app = create_app()
