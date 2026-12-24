from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from app.agents import models as _agent_models  # noqa: F401
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import normalize_database_url
from app.modules.analytics import models as _analytics_models  # noqa: F401
from app.modules.content import models as _content_models  # noqa: F401
from app.modules.discoveries import models as _discoveries_models  # noqa: F401
from app.modules.discovery import models as _discovery_models  # noqa: F401
from app.modules.identity import models as _identity_models  # noqa: F401
from app.modules.jobs import models as _jobs_models  # noqa: F401
from app.modules.orchestration import models as _orchestration_models  # noqa: F401
from app.modules.research import models as _research_models  # noqa: F401
from app.modules.sources import models as _sources_models  # noqa: F401
from sqlalchemy import engine_from_config, pool

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    """Resolve the database URL from Alembic config or application settings."""
    configured = config.get_main_option("sqlalchemy.url")
    # Prefer runtime application settings when available.
    try:
        settings_url = get_settings().database_url
    except Exception:
        settings_url = configured or ""
    return normalize_database_url(settings_url)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = get_url()

    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
