from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import redis

from app.core.config import Settings, get_settings


def create_redis_client(
    settings: Settings | None = None,
    *,
    decode_responses: bool = True,
) -> redis.Redis:
    """Create a Redis client configured with explicit connect and socket timeouts."""
    cfg = settings or get_settings()
    return redis.from_url(
        cfg.redis_url,
        socket_connect_timeout=cfg.redis_connect_timeout_seconds,
        socket_timeout=cfg.redis_socket_timeout_seconds,
        health_check_interval=30,
        decode_responses=decode_responses,
    )


@contextmanager
def redis_session(
    settings: Settings | None = None,
    *,
    decode_responses: bool = True,
) -> Iterator[redis.Redis]:
    """Yield a Redis client with explicit timeouts and close it on exit."""
    client = create_redis_client(settings, decode_responses=decode_responses)
    try:
        yield client
    finally:
        client.close()


def ping_redis(settings: Settings | None = None) -> bool:
    """Verify Redis connectivity using a bounded context-managed session."""
    try:
        with redis_session(settings) as client:
            return bool(client.ping())
    except Exception:
        return False
