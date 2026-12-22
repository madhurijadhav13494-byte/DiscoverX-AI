from __future__ import annotations

import uuid

import httpx
import pytest
from app.modules.admin.audit import (
    list_admin_audit_logs,
    query_audit_logs,
    record_admin_audit,
    record_audit_event,
)
from app.modules.identity.models import User
from app.modules.identity.security import hash_password
from sqlalchemy.orm import Session, sessionmaker


async def _register_verify_login(
    async_client: httpx.AsyncClient,
    *,
    email: str,
    password: str = "StrongPassword123!",
    full_name: str = "Test User",
) -> dict[str, str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert reg.status_code == 201
    verify_token = reg.json()["verification_token"]
    ver = await async_client.post(
        "/api/v1/auth/verify-email",
        json={"token": verify_token},
    )
    assert ver.status_code == 200

    login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    body = login.json()
    return {
        "access_token": body["access_token"],
        "workspace_id": body["workspace_id"],
    }


@pytest.mark.anyio
async def test_identity_registration_verification_and_password_reset(
    async_client: httpx.AsyncClient,
) -> None:
    email = f"reg-{uuid.uuid4().hex[:8]}@discoverx.ai"
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "InitPassword123!", "full_name": "Reg User"},
    )
    assert reg.status_code == 201
    assert reg.json()["is_verified"] is False

    # Unverified login rejected
    blocked = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "InitPassword123!"},
    )
    assert blocked.status_code == 403

    # Verify email
    ver = await async_client.post(
        "/api/v1/auth/verify-email",
        json={"token": reg.json()["verification_token"]},
    )
    assert ver.status_code == 200
    assert ver.json()["verified"] is True

    # Password reset request + confirm
    reset_req = await async_client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": email},
    )
    assert reset_req.status_code == 200
    reset_token = reset_req.json()["reset_token"]
    assert reset_token

    reset_confirm = await async_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": "NewPassword456!"},
    )
    assert reset_confirm.status_code == 200

    # Old password fails, new password succeeds
    old_login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "InitPassword123!"},
    )
    assert old_login.status_code == 401

    new_login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "NewPassword456!"},
    )
    assert new_login.status_code == 200


@pytest.mark.anyio
async def test_workspace_invitation_and_tenant_isolation(
    async_client: httpx.AsyncClient,
) -> None:
    owner = await _register_verify_login(
        async_client,
        email=f"owner-{uuid.uuid4().hex[:8]}@discoverx.ai",
        full_name="Owner User",
    )
    invitee_email = f"invitee-{uuid.uuid4().hex[:8]}@discoverx.ai"
    invitee = await _register_verify_login(
        async_client,
        email=invitee_email,
        full_name="Invitee User",
    )
    outsider = await _register_verify_login(
        async_client,
        email=f"outsider-{uuid.uuid4().hex[:8]}@discoverx.ai",
        full_name="Outsider User",
    )

    owner_headers = {
        "Authorization": f"Bearer {owner['access_token']}",
        "X-Workspace-ID": owner["workspace_id"],
    }
    invite_res = await async_client.post(
        f"/api/v1/identity/workspaces/{owner['workspace_id']}/invitations",
        headers=owner_headers,
        json={"email": invitee_email, "role": "editor"},
    )
    assert invite_res.status_code == 201
    invite_token = invite_res.json()["invitation_token"]

    # Invitee accepts invitation
    accept_res = await async_client.post(
        "/api/v1/identity/invitations/accept",
        headers={"Authorization": f"Bearer {invitee['access_token']}"},
        json={"token": invite_token},
    )
    assert accept_res.status_code == 200
    assert accept_res.json()["role"] == "editor"

    # Outsider is isolated from owner's workspace
    outsider_res = await async_client.get(
        f"/api/v1/identity/workspaces/{owner['workspace_id']}/members",
        headers={
            "Authorization": f"Bearer {outsider['access_token']}",
            "X-Workspace-ID": owner["workspace_id"],
        },
    )
    assert outsider_res.status_code == 403


@pytest.mark.anyio
async def test_confirmed_account_deletion_with_data_export(
    async_client: httpx.AsyncClient,
) -> None:
    email = f"delete-{uuid.uuid4().hex[:8]}@discoverx.ai"
    session = await _register_verify_login(async_client, email=email, full_name="Delete Me")
    headers = {"Authorization": f"Bearer {session['access_token']}"}

    export_res = await async_client.get("/api/v1/identity/me/export", headers=headers)
    assert export_res.status_code == 200
    assert export_res.json()["user"]["email"] == email

    req_res = await async_client.post("/api/v1/identity/me/delete-request", headers=headers)
    assert req_res.status_code == 200
    confirm_token = req_res.json()["confirmation_token"]
    assert confirm_token

    confirm_res = await async_client.post(
        "/api/v1/identity/me/delete-confirm",
        headers=headers,
        json={"confirmation_token": confirm_token, "confirmation_phrase": "DELETE"},
    )
    assert confirm_res.status_code == 200
    body = confirm_res.json()
    assert body["deleted"] is True
    assert body["data_export"]["user"]["email"] == email
    assert body["revoked_sessions_count"] >= 1

    # Token is now invalid
    me_after = await async_client.get("/api/v1/identity/me", headers=headers)
    assert me_after.status_code == 401


def test_admin_audit_log_foundation(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, _ = seeded_db
    with session_factory() as db_session:
        actor = User(
            email=f"audit-admin-{uuid.uuid4().hex[:8]}@discoverx.ai",
            full_name="Audit Admin",
            hashed_password=hash_password("AdminPass123!"),
            is_active=True,
            is_verified=True,
            is_superuser=True,
        )
        db_session.add(actor)
        db_session.flush()

        record_admin_audit(
            db_session,
            actor=actor,
            action="user.update",
            target_type="user",
            target_id=str(actor.id),
            summary="Updated user flags",
            details={"is_active": True},
        )
        record_audit_event(
            db_session,
            actor=actor,
            action="workspace.suspend",
            target_type="workspace",
            target_id="ws-123",
            summary="Suspended workspace",
        )
        db_session.commit()

        all_logs = list_admin_audit_logs(db_session, limit=50)
        assert len(all_logs) >= 2

        filtered = query_audit_logs(
            db_session,
            action="workspace.suspend",
            target_type="workspace",
            actor_user_id=actor.id,
        )
        assert len(filtered) == 1
        assert filtered[0].target_id == "ws-123"
