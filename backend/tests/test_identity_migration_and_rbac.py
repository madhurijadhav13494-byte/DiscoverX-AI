from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings
from app.core.errors import AuthenticationError, TenantIsolationError
from app.db.session import create_db_engine, get_db, get_session_factory
from app.main import create_app
from app.modules.identity import (
    Role,
    User,
    Workspace,
    WorkspaceMember,
    create_access_token,
    decode_access_token,
    hash_password,
    scope_query_to_workspace,
    seed_default_roles,
    verify_password,
)
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select


def _run_alembic_upgrade(db_url: str) -> Config:
    backend_root = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "alembic"))
    with patch("app.core.config.get_settings") as mock_settings:
        mock_settings.return_value.database_url = db_url
        command.upgrade(alembic_cfg, "head")
    return alembic_cfg


def test_identity_migration_creates_and_drops_tables(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'identity_mig.db'}"
    alembic_cfg = _run_alembic_upgrade(db_url)

    engine = create_db_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    assert {"users", "workspaces", "roles", "workspace_members"}.issubset(tables)
    engine.dispose()

    with patch("app.core.config.get_settings") as mock_settings:
        mock_settings.return_value.database_url = db_url
        command.downgrade(alembic_cfg, "0001_baseline")

    engine_after = create_db_engine(db_url)
    tables_after = set(inspect(engine_after).get_table_names())
    assert {"users", "workspaces", "roles", "workspace_members"}.isdisjoint(tables_after)
    engine_after.dispose()


def test_password_hashing_and_jwt_roundtrip() -> None:
    hashed = hash_password("s3cret-password!")
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password("s3cret-password!", hashed) is True
    assert verify_password("wrong-password", hashed) is False

    settings = Settings(environment="test", jwt_secret_key="test-secret-key-at-least-32-bytes")
    user_id = uuid.uuid4()
    ws_id = uuid.uuid4()
    token = create_access_token(user_id, workspace_id=ws_id, settings=settings)
    payload = decode_access_token(token, settings=settings)
    assert payload.sub == user_id
    assert payload.workspace_id == ws_id

    expired_token = create_access_token(
        user_id,
        settings=settings,
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(expired_token, settings=settings)


def test_workspace_rbac_and_tenant_isolation_with_seeded_data(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'identity_api.db'}"
    _run_alembic_upgrade(db_url)

    settings = Settings(
        environment="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes",
    )
    session_factory = get_session_factory(db_url)

    with session_factory() as db:
        roles = seed_default_roles(db)
        alice = User(
            email="alice@discoverx.ai",
            full_name="Alice Owner",
            hashed_password=hash_password("alice-pass"),
        )
        bob = User(
            email="bob@discoverx.ai",
            full_name="Bob Viewer",
            hashed_password=hash_password("bob-pass"),
        )
        carol = User(
            email="carol@discoverx.ai",
            full_name="Carol Outsider",
            hashed_password=hash_password("carol-pass"),
        )
        db.add_all([alice, bob, carol])
        db.flush()

        ws_alpha = Workspace(name="Alpha Studio", slug="alpha-studio", owner_id=alice.id)
        ws_beta = Workspace(name="Beta Studio", slug="beta-studio", owner_id=carol.id)
        db.add_all([ws_alpha, ws_beta])
        db.flush()

        db.add_all(
            [
                WorkspaceMember(
                    workspace_id=ws_alpha.id,
                    user_id=alice.id,
                    role_id=roles["owner"].id,
                ),
                WorkspaceMember(
                    workspace_id=ws_alpha.id,
                    user_id=bob.id,
                    role_id=roles["viewer"].id,
                ),
                WorkspaceMember(
                    workspace_id=ws_beta.id,
                    user_id=carol.id,
                    role_id=roles["owner"].id,
                ),
            ]
        )
        db.commit()

        # Verify scope_query_to_workspace isolates queries to the requested workspace.
        with pytest.raises(TenantIsolationError):
            scope_query_to_workspace(select(WorkspaceMember), WorkspaceMember, None)

        alpha_members = db.scalars(
            scope_query_to_workspace(select(WorkspaceMember), WorkspaceMember, ws_alpha.id)
        ).all()
        assert len(alpha_members) == 2
        assert all(m.workspace_id == ws_alpha.id for m in alpha_members)

        alice_id, carol_id = alice.id, carol.id
        ws_alpha_id, ws_beta_id = ws_alpha.id, ws_beta.id

    app = create_app(settings)

    def _override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[type(settings)] = lambda: settings
    from app.core.config import get_settings

    app.dependency_overrides[get_settings] = lambda: settings

    client = TestClient(app)

    # 1. Unauthenticated request returns structured 401
    unauth = client.get("/api/v1/identity/me")
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "AUTH_UNAUTHORIZED"
    assert unauth.headers.get("X-Correlation-ID")

    # 2. Malformed X-Workspace-ID returns structured 400
    alice_token = create_access_token(alice_id, workspace_id=ws_alpha_id, settings=settings)
    bad_ws = client.get(
        "/api/v1/identity/me",
        headers={"Authorization": f"Bearer {alice_token}", "X-Workspace-ID": "not-a-uuid"},
    )
    assert bad_ws.status_code == 400
    assert bad_ws.json()["error"]["code"] == "BAD_REQUEST"

    # 3. Authenticated Alice in Alpha workspace gets her role and permissions
    me_resp = client.get(
        "/api/v1/identity/me",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "alice@discoverx.ai"
    assert me_resp.json()["role"] == "owner"
    assert me_resp.json()["workspace_id"] == str(ws_alpha_id)

    # 4. Alice can list Alpha members (scoped only to Alpha, not Beta)
    members_resp = client.get(
        f"/api/v1/identity/workspaces/{ws_alpha_id}/members",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert members_resp.status_code == 200
    emails = {item["email"] for item in members_resp.json()}
    assert emails == {"alice@discoverx.ai", "bob@discoverx.ai"}

    # 5. Carol (owner of Beta, not a member of Alpha) is blocked from Alpha with 403
    carol_token = create_access_token(carol_id, workspace_id=ws_beta_id, settings=settings)
    cross_tenant = client.get(
        f"/api/v1/identity/workspaces/{ws_alpha_id}/members",
        headers={"Authorization": f"Bearer {carol_token}"},
    )
    assert cross_tenant.status_code == 403
    assert cross_tenant.json()["error"]["code"] == "AUTH_FORBIDDEN"

    # 6. Verify Role table has expected system roles
    with session_factory() as db:
        role_names = set(db.scalars(select(Role.name)).all())
        assert {"owner", "admin", "editor", "viewer"}.issubset(role_names)
