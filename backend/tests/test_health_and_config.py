from unittest.mock import patch

import pytest
from app.core.config import Settings
from app.main import create_app
from app.worker import heartbeat
from fastapi.testclient import TestClient
from pydantic import ValidationError


def test_health_returns_ok() -> None:
    settings = Settings(environment="test")
    app = create_app(settings)
    client = TestClient(app)

    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "DiscoverX AI",
        "environment": "test",
    }


def test_ready_returns_200_when_dependencies_are_healthy() -> None:
    settings = Settings(environment="test")
    app = create_app(settings)
    client = TestClient(app)

    with (
        patch("app.main.check_postgres", return_value=True),
        patch("app.main.check_redis", return_value=True),
        patch("app.main.check_minio", return_value=True),
    ):
        response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"postgres": "ok", "redis": "ok", "minio": "ok"},
    }


def test_ready_returns_503_when_dependency_is_unavailable() -> None:
    settings = Settings(environment="test")
    app = create_app(settings)
    client = TestClient(app)

    with (
        patch("app.main.check_postgres", return_value=True),
        patch("app.main.check_redis", return_value=False),
        patch("app.main.check_minio", return_value=True),
    ):
        response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"postgres": "ok", "redis": "unavailable", "minio": "ok"},
    }


def test_ready_returns_503_when_object_storage_is_unavailable() -> None:
    settings = Settings(environment="test")
    app = create_app(settings)
    client = TestClient(app)

    with (
        patch("app.main.check_postgres", return_value=True),
        patch("app.main.check_redis", return_value=True),
        patch("app.main.check_minio", return_value=False),
    ):
        response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"postgres": "ok", "redis": "ok", "minio": "unavailable"},
    }


def test_settings_loads_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "DiscoverX Custom")
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@db:5432/custom")
    monkeypatch.setenv("REDIS_URL", "redis://cache:6379/2")

    settings = Settings()
    assert settings.app_name == "DiscoverX Custom"
    assert settings.environment == "staging"
    assert settings.database_url == "postgresql://user:pass@db:5432/custom"
    assert settings.redis_url == "redis://cache:6379/2"


def test_settings_rejects_invalid_database_url() -> None:
    with pytest.raises(ValidationError):
        Settings(database_url="mysql://localhost/bad")


def test_settings_rejects_invalid_redis_url() -> None:
    with pytest.raises(ValidationError):
        Settings(redis_url="http://localhost:6379")


def test_worker_heartbeat_task() -> None:
    result = heartbeat()
    assert result["status"] == "alive"
    assert result["service"] == "DiscoverX AI"
