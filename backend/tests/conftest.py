from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings, get_settings
from app.core.security import clear_rate_limit_memory_store
from app.db.session import get_db, get_session_factory
from app.main import create_app
from app.modules.identity import (
    Role,
    User,
    Workspace,
    WorkspaceMember,
    create_access_token,
    hash_password,
    seed_default_roles,
)
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture
def anyio_backend() -> str:
    """Use asyncio backend for all anyio-marked async tests."""
    return "asyncio"


def run_alembic_upgrade(db_url: str) -> Config:
    """Apply all Alembic migrations up to head for an isolated test database."""
    backend_root = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "alembic"))
    with patch("app.core.config.get_settings") as mock_settings:
        mock_settings.return_value.database_url = db_url
        command.upgrade(alembic_cfg, "head")
    return alembic_cfg


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test settings with deterministic JWT secret."""
    return Settings(
        environment="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes",
        rate_limit_enabled=True,
        rate_limit_requests=120,
        rate_limit_window_seconds=60,
    )


@pytest.fixture
def seeded_db(tmp_path: Path) -> Iterator[tuple[sessionmaker[Session], dict[str, object]]]:
    """Create a migrated SQLite database seeded with realistic users, workspaces, and roles."""
    db_url = f"sqlite:///{tmp_path / 'harness.db'}"
    run_alembic_upgrade(db_url)
    session_factory = get_session_factory(db_url)

    with session_factory() as db:
        roles: dict[str, Role] = seed_default_roles(db)
        owner = User(
            email="owner@discoverx.ai",
            full_name="Owner User",
            hashed_password=hash_password("owner-secret-123"),
        )
        editor = User(
            email="editor@discoverx.ai",
            full_name="Editor User",
            hashed_password=hash_password("editor-secret-123"),
        )
        db.add_all([owner, editor])
        db.flush()

        ws_primary = Workspace(
            name="Acme Studio",
            slug=f"acme-{uuid.uuid4().hex[:6]}",
            owner_id=owner.id,
        )
        ws_other = Workspace(
            name="Other Studio",
            slug=f"other-{uuid.uuid4().hex[:6]}",
            owner_id=editor.id,
        )
        db.add_all([ws_primary, ws_other])
        db.flush()

        db.add_all(
            [
                WorkspaceMember(
                    workspace_id=ws_primary.id,
                    user_id=owner.id,
                    role_id=roles["owner"].id,
                ),
                WorkspaceMember(
                    workspace_id=ws_other.id,
                    user_id=editor.id,
                    role_id=roles["editor"].id,
                ),
            ]
        )
        db.commit()

        seed_info: dict[str, object] = {
            "db_url": db_url,
            "owner_id": owner.id,
            "owner_email": owner.email,
            "editor_id": editor.id,
            "editor_email": editor.email,
            "workspace_primary_id": ws_primary.id,
            "workspace_other_id": ws_other.id,
        }

    yield session_factory, seed_info


@pytest.fixture
def app_instance(
    test_settings: Settings,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> Iterator[FastAPI]:
    """Build a FastAPI app wired to the seeded test database."""
    clear_rate_limit_memory_store()
    session_factory, _ = seeded_db
    application = create_app(test_settings)

    def _override_get_db() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    application.dependency_overrides[get_db] = _override_get_db
    application.dependency_overrides[get_settings] = lambda: test_settings
    try:
        yield application
    finally:
        application.dependency_overrides.clear()


@pytest.fixture
async def async_client(app_instance: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Provide an httpx.AsyncClient bound to the ASGI app via ASGITransport."""
    transport = httpx.ASGITransport(app=app_instance)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        yield client


@pytest.fixture
def owner_auth_headers(
    test_settings: Settings,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> dict[str, str]:
    """Return Bearer + workspace headers for the seeded workspace owner."""
    _, seed_info = seeded_db
    owner_id = seed_info["owner_id"]
    ws_id = seed_info["workspace_primary_id"]
    assert isinstance(owner_id, uuid.UUID)
    assert isinstance(ws_id, uuid.UUID)
    token = create_access_token(owner_id, workspace_id=ws_id, settings=test_settings)
    return {
        "Authorization": f"Bearer {token}",
        "X-Workspace-ID": str(ws_id),
    }
