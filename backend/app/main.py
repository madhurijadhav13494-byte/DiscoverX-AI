from typing import Any

import psycopg
from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.errors import CorrelationIdMiddleware, register_exception_handlers
from app.core.logging import RequestLoggingMiddleware, configure_logging
from app.core.redis import ping_redis
from app.core.s3 import ping_s3
from app.core.security import RateLimitMiddleware, SecurityHeadersMiddleware
from app.core.telemetry import configure_telemetry
from app.db.session import get_alembic_status
from app.modules.admin.router import router as admin_router
from app.modules.ai_providers.router import router as ai_providers_router
from app.modules.analytics.router import router as analytics_router
from app.modules.billing.router import router as billing_router
from app.modules.content.router import router as content_router
from app.modules.discoveries.router import router as discoveries_router
from app.modules.discovery.api import router as discovery_api_router
from app.modules.discovery.personalization import router as discovery_personalization_router
from app.modules.discovery.search import search_router as discoveries_search_router
from app.modules.identity.auth_router import auth_router
from app.modules.identity.router import router as identity_router
from app.modules.identity.tenant import TenantContextMiddleware
from app.modules.identity.users import users_router
from app.modules.identity.workspaces import workspaces_router
from app.modules.jobs.router import router as jobs_router
from app.modules.media import media_project_router, media_router
from app.modules.notifications.router import router as notifications_router
from app.modules.orchestration.router import router as orchestration_router
from app.modules.publishing import (
    calendar_router as publishing_calendar_router,
)
from app.modules.publishing import (
    oauth_router as publishing_oauth_router,
)
from app.modules.publishing import (
    publishing_router,
)
from app.modules.research.router import router as research_router
from app.modules.social.router import posts_router, social_router
from app.modules.sources.router import router as sources_router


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


def check_redis(redis_url: str, *, timeout_seconds: float = 2.0) -> bool:
    """Verify Redis connectivity with a short timeout."""
    cfg = get_settings().model_copy(
        update={
            "redis_url": redis_url,
            "redis_connect_timeout_seconds": timeout_seconds,
            "redis_socket_timeout_seconds": timeout_seconds,
        }
    )
    return ping_redis(cfg)


def check_minio(endpoint: str, secure: bool = False, *, timeout_seconds: float = 2.0) -> bool:
    """Verify MinIO/S3 object storage liveness with a short timeout."""
    cfg = get_settings().model_copy(
        update={
            "minio_endpoint": endpoint,
            "minio_secure": secure,
            "s3_timeout_seconds": timeout_seconds,
        }
    )
    return ping_s3(cfg)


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
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Correlation-ID",
            "X-Request-ID",
            "X-Workspace-ID",
            "Idempotency-Key",
        ],
        expose_headers=[
            "X-Correlation-ID",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "Retry-After",
        ],
    )
    application.add_middleware(RateLimitMiddleware, settings=cfg)
    application.add_middleware(SecurityHeadersMiddleware, settings=cfg)
    application.add_middleware(TenantContextMiddleware, settings=cfg)
    application.add_middleware(RequestLoggingMiddleware)
    configure_telemetry(application, cfg)
    application.add_middleware(CorrelationIdMiddleware)

    application.include_router(auth_router)
    application.include_router(identity_router)
    application.include_router(users_router)
    application.include_router(workspaces_router)
    application.include_router(sources_router)
    application.include_router(discoveries_router)
    application.include_router(discovery_api_router)
    application.include_router(discovery_personalization_router)
    application.include_router(discoveries_search_router)
    application.include_router(research_router)
    application.include_router(content_router)
    application.include_router(media_router)
    application.include_router(media_project_router)
    application.include_router(social_router)
    application.include_router(posts_router)
    application.include_router(publishing_oauth_router)
    application.include_router(publishing_router)
    application.include_router(publishing_calendar_router)
    application.include_router(analytics_router)
    application.include_router(billing_router)
    application.include_router(notifications_router)
    application.include_router(admin_router)
    application.include_router(ai_providers_router)
    application.include_router(jobs_router)
    application.include_router(orchestration_router)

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
        minio_ok = check_minio(cfg.minio_endpoint, cfg.minio_secure)
        all_ready = pg_ok and redis_ok and minio_ok

        if not all_ready:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

        return {
            "status": "ready" if all_ready else "not_ready",
            "checks": {
                "postgres": "ok" if pg_ok else "unavailable",
                "redis": "ok" if redis_ok else "unavailable",
                "minio": "ok" if minio_ok else "unavailable",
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
