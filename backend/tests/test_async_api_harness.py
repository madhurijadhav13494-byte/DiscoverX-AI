from __future__ import annotations

from unittest.mock import patch

import httpx
import pytest


@pytest.mark.anyio
async def test_async_client_health_and_ready(async_client: httpx.AsyncClient) -> None:
    health_resp = await async_client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "ok"

    with (
        patch("app.main.check_postgres", return_value=True),
        patch("app.main.check_redis", return_value=True),
        patch("app.main.check_minio", return_value=True),
    ):
        ready_resp = await async_client.get("/ready")

    assert ready_resp.status_code == 200
    assert ready_resp.json()["status"] == "ready"


@pytest.mark.anyio
async def test_async_client_identity_with_seeded_data(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[object, dict[str, object]],
) -> None:
    _, seed_info = seeded_db

    unauth_resp = await async_client.get("/api/v1/identity/me")
    assert unauth_resp.status_code == 401

    me_resp = await async_client.get("/api/v1/identity/me", headers=owner_auth_headers)
    assert me_resp.status_code == 200
    payload = me_resp.json()
    assert payload["email"] == seed_info["owner_email"]
    assert payload["workspace_id"] == str(seed_info["workspace_primary_id"])
    assert payload["role"] == "owner"


@pytest.mark.anyio
async def test_async_client_enforces_tenant_isolation_on_seeded_workspaces(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[object, dict[str, object]],
) -> None:
    _, seed_info = seeded_db
    primary_ws_id = str(seed_info["workspace_primary_id"])
    other_ws_id = str(seed_info["workspace_other_id"])

    own_members = await async_client.get(
        f"/api/v1/identity/workspaces/{primary_ws_id}/members",
        headers=owner_auth_headers,
    )
    assert own_members.status_code == 200
    assert [m["email"] for m in own_members.json()] == [seed_info["owner_email"]]

    cross_tenant = await async_client.get(
        f"/api/v1/identity/workspaces/{other_ws_id}/members",
        headers=owner_auth_headers,
    )
    assert cross_tenant.status_code == 403
