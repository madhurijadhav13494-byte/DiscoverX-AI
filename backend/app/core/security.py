from __future__ import annotations

import math
import threading
import time
from typing import Any

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import Settings, get_settings
from app.core.errors import CORRELATION_ID_HEADER, build_error_payload, get_correlation_id
from app.core.redis import redis_session

_RATE_LIMIT_KEY_PREFIX = "discoverx:ratelimit:"
_EXEMPT_PATHS = frozenset({"/health", "/ready", "/metrics"})

_memory_lock = threading.Lock()
_memory_counters: dict[str, tuple[int, float]] = {}


def clear_rate_limit_memory_store() -> None:
    """Clear the in-memory rate limit counters (intended for unit tests)."""
    with _memory_lock:
        _memory_counters.clear()


def _client_identifier(request: Request) -> str:
    forwarded_for = request.headers.get("X-Forwarded-For", "").strip()
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline HTTP security headers to every response."""

    def __init__(self, app: Any, settings: Settings | None = None) -> None:
        super().__init__(app)
        self._settings = settings or get_settings()

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-XSS-Protection", "0")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if self._settings.environment == "production":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window rate limiter backed by Redis with an in-memory fallback."""

    def __init__(
        self,
        app: Any,
        settings: Settings | None = None,
        *,
        use_redis: bool | None = None,
    ) -> None:
        super().__init__(app)
        self._settings = settings or get_settings()
        self._use_redis = (
            use_redis if use_redis is not None else self._settings.environment != "test"
        )

    def _increment_counter(self, bucket_key: str, window_seconds: int) -> tuple[int, int]:
        if self._use_redis:
            try:
                with redis_session(self._settings) as client:
                    count = int(client.incr(bucket_key))
                    if count == 1:
                        client.expire(bucket_key, window_seconds)
                    ttl = int(client.ttl(bucket_key))
                    return count, max(1, ttl if ttl > 0 else window_seconds)
            except Exception:
                pass

        now = time.monotonic()
        with _memory_lock:
            existing = _memory_counters.get(bucket_key)
            if existing is None or now >= existing[1]:
                expires_at = now + window_seconds
                _memory_counters[bucket_key] = (1, expires_at)
                return 1, window_seconds
            count = existing[0] + 1
            _memory_counters[bucket_key] = (count, existing[1])
            remaining_seconds = max(1, math.ceil(existing[1] - now))
            return count, remaining_seconds

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not self._settings.rate_limit_enabled or request.url.path in _EXEMPT_PATHS:
            return await call_next(request)

        limit = self._settings.rate_limit_requests
        window_seconds = self._settings.rate_limit_window_seconds
        client_id = _client_identifier(request)
        window_slot = int(time.time() // window_seconds)
        bucket_key = f"{_RATE_LIMIT_KEY_PREFIX}{client_id}:{window_slot}"

        count, reset_seconds = self._increment_counter(bucket_key, window_seconds)
        remaining = max(0, limit - count)

        if count > limit:
            correlation_id = (
                getattr(request.state, "correlation_id", None)
                or request.headers.get(CORRELATION_ID_HEADER)
                or get_correlation_id()
            )
            payload = build_error_payload(
                code="RATE_LIMIT_EXCEEDED",
                message="Rate limit exceeded. Please retry later.",
                correlation_id=correlation_id,
                details={"limit": limit, "window_seconds": window_seconds},
            )
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content=payload,
                headers={
                    "Retry-After": str(reset_seconds),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(reset_seconds),
                    **(
                        {CORRELATION_ID_HEADER: correlation_id}
                        if correlation_id is not None
                        else {}
                    ),
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(reset_seconds)
        return response
