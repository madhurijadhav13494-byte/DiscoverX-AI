from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from app.core.config import Settings
from app.db import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    create_db_engine,
    get_alembic_head_revision,
    get_alembic_status,
    get_session_factory,
    normalize_database_url,
)
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column


class SampleEntity(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "sample_entities"

    name: Mapped[str] = mapped_column(String(100), nullable=False)


def test_sqlalchemy_base_mixins_lifecycle(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'mixins.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = get_session_factory(db_url)

    with session_factory() as session:
        entity = SampleEntity(name="Alpha")
        session.add(entity)
        session.commit()
        session.refresh(entity)

        assert isinstance(entity.id, uuid.UUID)
        assert isinstance(entity.created_at, datetime)
        assert isinstance(entity.updated_at, datetime)
        assert entity.deleted_at is None
        assert entity.is_deleted is False

        deleted_at = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        entity.soft_delete(at=deleted_at)
        session.commit()
        session.refresh(entity)

        assert entity.is_deleted is True
        assert entity.deleted_at is not None

        entity.restore()
        session.commit()
        session.refresh(entity)

        assert entity.is_deleted is False
        assert entity.deleted_at is None

    engine.dispose()


def test_normalize_database_url() -> None:
    assert (
        normalize_database_url("postgres://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql+psycopg://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert normalize_database_url("sqlite:///test.db") == "sqlite:///test.db"


def test_alembic_baseline_upgrade_and_status(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_file}"
    backend_root = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "alembic"))

    monkeypatch.setenv("DATABASE_URL", "postgresql://discoverx:discoverx@localhost:5432/discoverx")
    with patch(
        "app.db.session.get_settings",
        return_value=Settings(database_url="postgresql://x:y@h:5432/d"),
    ):
        assert get_alembic_head_revision() == "0014_billing_subscriptions_usage"

    with patch("app.core.config.get_settings") as mock_settings:
        mock_settings.return_value.database_url = db_url
        command.upgrade(alembic_cfg, "head")

    status_info = get_alembic_status(db_url)
    assert status_info == {
        "alembic_revision": "0014_billing_subscriptions_usage",
        "alembic_head": "0014_billing_subscriptions_usage",
        "migration_current": True,
    }


def test_system_status_endpoint_returns_ok_and_alembic_baseline() -> None:
    app = create_app(Settings(environment="test"))
    client = TestClient(app)

    with (
        patch("app.main.check_postgres", return_value=True),
        patch("app.main.check_redis", return_value=True),
        patch("app.main.check_minio", return_value=True),
        patch(
            "app.main.get_alembic_status",
            return_value={
                "alembic_revision": "0001_baseline",
                "alembic_head": "0001_baseline",
                "migration_current": True,
            },
        ),
    ):
        response = client.get("/system/status")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "DiscoverX AI",
        "environment": "test",
        "checks": {"postgres": "ok", "redis": "ok", "minio": "ok"},
        "database": {
            "alembic_revision": "0001_baseline",
            "alembic_head": "0001_baseline",
            "migration_current": True,
        },
    }


def test_system_status_endpoint_returns_503_when_minio_unavailable() -> None:
    app = create_app(Settings(environment="test"))
    client = TestClient(app)

    with (
        patch("app.main.check_postgres", return_value=True),
        patch("app.main.check_redis", return_value=True),
        patch("app.main.check_minio", return_value=False),
        patch(
            "app.main.get_alembic_status",
            return_value={
                "alembic_revision": "0001_baseline",
                "alembic_head": "0001_baseline",
                "migration_current": True,
            },
        ),
    ):
        response = client.get("/system/status")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"]["minio"] == "unavailable"
