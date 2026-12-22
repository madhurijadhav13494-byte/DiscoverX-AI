from __future__ import annotations

from collections.abc import Generator
from functools import lru_cache
from pathlib import Path
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def normalize_database_url(database_url: str) -> str:
    """Normalize PostgreSQL URLs to use the psycopg3 SQLAlchemy driver."""
    if database_url.startswith("postgres://"):
        return "postgresql+psycopg://" + database_url.removeprefix("postgres://")
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_url.removeprefix("postgresql://")
    return database_url


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy engine for the configured or supplied database URL."""
    raw_url = database_url or get_settings().database_url
    url = normalize_database_url(raw_url)
    kwargs: dict[str, Any] = {}
    if not url.startswith("sqlite"):
        kwargs["pool_pre_ping"] = True
        kwargs["connect_args"] = {"connect_timeout": 2}
    return create_engine(url, **kwargs)


@lru_cache(maxsize=16)
def _cached_session_factory(normalized_url: str) -> sessionmaker[Session]:
    engine = create_db_engine(normalized_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Return a configured SQLAlchemy sessionmaker."""
    raw_url = database_url or get_settings().database_url
    return _cached_session_factory(normalize_database_url(raw_url))


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    session_factory = get_session_factory()
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_alembic_head_revision() -> str | None:
    """Return the head revision ID from the local Alembic script directory."""
    backend_root = Path(__file__).resolve().parents[2]
    alembic_ini = backend_root / "alembic.ini"
    if not alembic_ini.exists():
        return None
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(backend_root / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    return script.get_current_head()


def get_alembic_status(database_url: str | None = None) -> dict[str, Any]:
    """Inspect the current Alembic revision in the database against head."""
    head = get_alembic_head_revision()
    current_revision: str | None = None
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
            row = result.first()
            if row is not None:
                current_revision = str(row[0])
    except Exception:
        current_revision = None
    finally:
        engine.dispose()

    return {
        "alembic_revision": current_revision,
        "alembic_head": head,
        "migration_current": bool(head and current_revision == head),
    }
