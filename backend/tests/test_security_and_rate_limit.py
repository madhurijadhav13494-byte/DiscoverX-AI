from __future__ import annotations

from app.core.config import Settings
from app.core.security import clear_rate_limit_memory_store
from app.main import create_app
from fastapi.testclient import TestClient


def test_security_headers_are_applied() -> None:
    clear_rate_limit_memory_store()
    settings = Settings(environment="test")
    client = TestClient(create_app(settings))

    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert response.headers["X-XSS-Protection"] == "0"
    assert response.headers["Cross-Origin-Opener-Policy"] == "same-origin"
    assert "Strict-Transport-Security" not in response.headers


def test_hsts_header_applied_in_production() -> None:
    clear_rate_limit_memory_store()
    settings = Settings(environment="production", rate_limit_enabled=False)
    client = TestClient(create_app(settings))

    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"


def test_cors_allow_list_allows_configured_origin_and_blocks_unknown() -> None:
    clear_rate_limit_memory_store()
    settings = Settings(
        environment="test",
        cors_origins=["https://app.discoverx.ai"],
    )
    client = TestClient(create_app(settings))

    allowed = client.options(
        "/api/v1/identity/me",
        headers={
            "Origin": "https://app.discoverx.ai",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "https://app.discoverx.ai"

    blocked = client.options(
        "/api/v1/identity/me",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in blocked.headers


def test_rate_limit_enforced_with_structured_429_and_exempts_health() -> None:
    clear_rate_limit_memory_store()
    settings = Settings(
        environment="test",
        rate_limit_enabled=True,
        rate_limit_requests=2,
        rate_limit_window_seconds=60,
    )
    client = TestClient(create_app(settings))

    first = client.get("/api/v1/identity/me")
    assert first.headers["X-RateLimit-Limit"] == "2"
    assert first.headers["X-RateLimit-Remaining"] == "1"

    second = client.get("/api/v1/identity/me")
    assert second.headers["X-RateLimit-Remaining"] == "0"

    third = client.get("/api/v1/identity/me")
    assert third.status_code == 429
    assert int(third.headers["Retry-After"]) >= 1
    assert third.headers["X-RateLimit-Remaining"] == "0"
    assert third.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

    # /health remains exempt from rate limiting
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
