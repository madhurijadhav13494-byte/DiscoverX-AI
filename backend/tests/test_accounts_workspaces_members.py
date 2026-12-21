from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from app.modules.identity.email import clear_email_outbox, get_email_outbox


@pytest.mark.anyio
async def test_register_verify_login_and_password_reset_flow(
    async_client: httpx.AsyncClient,
) -> None:
    clear_email_outbox()

    # 1. Register as unverified user
    reg_res = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "visitor@discoverx.ai",
            "password": "StrongPassword123!",
            "full_name": "Visitor Creator",
        },
    )
    assert reg_res.status_code == 201
    reg_data = reg_res.json()
    assert reg_data["email"] == "visitor@discoverx.ai"
    assert reg_data["is_verified"] is False
    assert reg_data["verification_token"]

    outbox = get_email_outbox()
    assert len(outbox) == 1
    assert outbox[0].template == "email_verification"
    assert outbox[0].to_email == "visitor@discoverx.ai"

    # 2. Unverified login is blocked
    unverified_login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "visitor@discoverx.ai", "password": "StrongPassword123!"},
    )
    assert unverified_login.status_code == 403

    # 3. Verify email -> provisions default workspace
    verify_res = await async_client.post(
        "/api/v1/auth/verify-email",
        json={"token": reg_data["verification_token"]},
    )
    assert verify_res.status_code == 200
    verify_data = verify_res.json()
    assert verify_data["verified"] is True
    assert verify_data["default_workspace_id"]
    assert "Workspace" in verify_data["default_workspace_name"]

    # 4. Login succeeds and returns default workspace
    login_res = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "visitor@discoverx.ai", "password": "StrongPassword123!"},
    )
    assert login_res.status_code == 200
    login_data = login_res.json()
    assert login_data["workspace_id"] == verify_data["default_workspace_id"]
    assert len(login_data["workspaces"]) == 1
    old_token = login_data["access_token"]

    # 5. Request password reset & confirm
    reset_req_res = await async_client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "visitor@discoverx.ai"},
    )
    assert reset_req_res.status_code == 200
    reset_token = reset_req_res.json()["reset_token"]
    assert reset_token

    reset_confirm_res = await async_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": "NewStrongPassword456!"},
    )
    assert reset_confirm_res.status_code == 200

    # Old session was revoked on password reset
    me_after_reset = await async_client.get(
        "/api/v1/identity/me",
        headers={"Authorization": f"Bearer {old_token}"},
    )
    assert me_after_reset.status_code == 401

    # Old password fails, new password succeeds
    bad_login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "visitor@discoverx.ai", "password": "StrongPassword123!"},
    )
    assert bad_login.status_code == 401

    new_login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "visitor@discoverx.ai", "password": "NewStrongPassword456!"},
    )
    assert new_login.status_code == 200


@pytest.mark.anyio
async def test_profile_preferences_validation_and_session_management(
    async_client: httpx.AsyncClient,
) -> None:
    reg_res = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "profile@discoverx.ai",
            "password": "ProfilePassword123!",
            "full_name": "Profile User",
        },
    )
    assert reg_res.status_code == 201
    await async_client.post(
        "/api/v1/auth/verify-email",
        json={"token": reg_res.json()["verification_token"]},
    )

    login_one = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "profile@discoverx.ai", "password": "ProfilePassword123!"},
        headers={"User-Agent": "TestBrowser/1.0"},
    )
    assert login_one.status_code == 200
    token_one = login_one.json()["access_token"]
    session_one = login_one.json()["session_id"]

    login_two = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "profile@discoverx.ai", "password": "ProfilePassword123!"},
        headers={"User-Agent": "SecondDevice/2.0"},
    )
    assert login_two.status_code == 200
    token_two = login_two.json()["access_token"]

    headers_one = {"Authorization": f"Bearer {token_one}"}

    # Edge validation rejects invalid profile & preferences
    invalid_profile = await async_client.patch(
        "/api/v1/identity/me/profile",
        headers=headers_one,
        json={"full_name": "   "},
    )
    assert invalid_profile.status_code == 422

    invalid_prefs = await async_client.patch(
        "/api/v1/identity/me/preferences",
        headers=headers_one,
        json={"theme": "neon-invalid", "digest_frequency": "hourly"},
    )
    assert invalid_prefs.status_code == 422

    # Valid profile & preferences persist
    prof_res = await async_client.patch(
        "/api/v1/identity/me/profile",
        headers=headers_one,
        json={"full_name": "Updated Creator", "bio": "Video strategist", "timezone": "UTC+5"},
    )
    assert prof_res.status_code == 200
    assert prof_res.json()["full_name"] == "Updated Creator"
    assert prof_res.json()["bio"] == "Video strategist"
    assert prof_res.json()["timezone"] == "UTC+5"

    prefs_res = await async_client.patch(
        "/api/v1/identity/me/preferences",
        headers=headers_one,
        json={"theme": "dark", "email_notifications": False, "digest_frequency": "weekly"},
    )
    assert prefs_res.status_code == 200
    assert prefs_res.json()["preferences"]["theme"] == "dark"
    assert prefs_res.json()["preferences"]["email_notifications"] is False
    assert prefs_res.json()["preferences"]["digest_frequency"] == "weekly"

    # Session listing shows both active sessions
    sessions_res = await async_client.get("/api/v1/identity/sessions", headers=headers_one)
    assert sessions_res.status_code == 200
    sessions = sessions_res.json()
    assert len(sessions) == 2
    current_flags = {s["id"]: s["is_current"] for s in sessions}
    assert current_flags[session_one] is True

    # Logout revokes session_one
    logout_res = await async_client.post("/api/v1/auth/logout", headers=headers_one)
    assert logout_res.status_code == 200
    assert logout_res.json()["logged_out"] is True

    revoked_me = await async_client.get("/api/v1/identity/me", headers=headers_one)
    assert revoked_me.status_code == 401

    # Session two remains active
    active_me = await async_client.get(
        "/api/v1/identity/me",
        headers={"Authorization": f"Bearer {token_two}"},
    )
    assert active_me.status_code == 200


@pytest.mark.anyio
async def test_workspace_creation_invitations_and_tenant_isolation_with_seeded_data(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[Any, dict[str, object]],
) -> None:
    _, seed_info = seeded_db
    other_ws_id = str(seed_info["workspace_other_id"])

    # Owner creates a new workspace on top of existing seeded workspaces/users
    ws_res = await async_client.post(
        "/api/v1/identity/workspaces",
        headers=owner_auth_headers,
        json={"name": "Team Alpha Studio"},
    )
    assert ws_res.status_code == 201
    ws_data = ws_res.json()
    team_ws_id = ws_data["id"]
    assert ws_data["role"] == "owner"

    # Register & verify a new teammate
    reg_res = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "teammate@discoverx.ai",
            "password": "TeamPassword123!",
            "full_name": "Team Member",
        },
    )
    assert reg_res.status_code == 201
    await async_client.post(
        "/api/v1/auth/verify-email",
        json={"token": reg_res.json()["verification_token"]},
    )

    # Owner invites teammate with "member" role
    invite_res = await async_client.post(
        f"/api/v1/identity/workspaces/{team_ws_id}/invitations",
        headers=owner_auth_headers,
        json={"email": "teammate@discoverx.ai", "role": "member"},
    )
    assert invite_res.status_code == 201
    inv_token = invite_res.json()["invitation_token"]
    assert inv_token

    # Teammate logs in
    member_login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "teammate@discoverx.ai", "password": "TeamPassword123!"},
    )
    assert member_login.status_code == 200
    member_headers = {"Authorization": f"Bearer {member_login.json()['access_token']}"}

    # Teammate accepts invitation
    accept_res = await async_client.post(
        "/api/v1/identity/invitations/accept",
        headers=member_headers,
        json={"token": inv_token},
    )
    assert accept_res.status_code == 200
    assert accept_res.json()["id"] == team_ws_id
    assert accept_res.json()["role"] == "member"

    # Teammate can read Team Alpha Studio members
    members_res = await async_client.get(
        f"/api/v1/identity/workspaces/{team_ws_id}/members",
        headers=member_headers,
    )
    assert members_res.status_code == 200
    member_emails = {m["email"] for m in members_res.json()}
    assert {"owner@discoverx.ai", "teammate@discoverx.ai"}.issubset(member_emails)

    # Teammate is denied access to another workspace (seeded other_ws_id)
    cross_ws_res = await async_client.get(
        f"/api/v1/identity/workspaces/{other_ws_id}/members",
        headers=member_headers,
    )
    assert cross_ws_res.status_code == 403

    # Teammate is also denied access to an unknown workspace UUID
    unknown_ws_res = await async_client.get(
        f"/api/v1/identity/workspaces/{uuid.uuid4()}",
        headers=member_headers,
    )
    assert unknown_ws_res.status_code == 403


@pytest.mark.anyio
async def test_workspace_subscription_and_feature_access_with_seeded_data(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[Any, dict[str, object]],
) -> None:
    _, seed_info = seeded_db
    ws_id = str(seed_info["workspace_primary_id"])

    # Default workspace starts on free/active
    sub_res = await async_client.get(
        f"/api/v1/identity/workspaces/{ws_id}/subscription",
        headers=owner_auth_headers,
    )
    assert sub_res.status_code == 200
    assert sub_res.json()["plan"] == "free"
    assert sub_res.json()["status"] == "active"

    # Basic feature is allowed on free, paid feature is locked
    basic_res = await async_client.get(
        f"/api/v1/identity/workspaces/{ws_id}/features/discovery_basic",
        headers=owner_auth_headers,
    )
    assert basic_res.status_code == 200
    assert basic_res.json()["allowed"] is True

    locked_res = await async_client.get(
        f"/api/v1/identity/workspaces/{ws_id}/features/video_studio",
        headers=owner_auth_headers,
    )
    assert locked_res.status_code == 403

    # Upgrade workspace to pro/active
    upgrade_res = await async_client.patch(
        f"/api/v1/identity/workspaces/{ws_id}/subscription",
        headers=owner_auth_headers,
        json={"plan": "pro", "status": "active"},
    )
    assert upgrade_res.status_code == 200
    assert upgrade_res.json()["plan"] == "pro"
    assert "video_studio" in upgrade_res.json()["entitled_features"]

    unlocked_res = await async_client.get(
        f"/api/v1/identity/workspaces/{ws_id}/features/video_studio",
        headers=owner_auth_headers,
    )
    assert unlocked_res.status_code == 200
    assert unlocked_res.json()["allowed"] is True

    # Marking subscription past_due restricts paid features and member invitations
    past_due_res = await async_client.patch(
        f"/api/v1/identity/workspaces/{ws_id}/subscription",
        headers=owner_auth_headers,
        json={"status": "past_due"},
    )
    assert past_due_res.status_code == 200
    assert past_due_res.json()["status"] == "past_due"

    restricted_res = await async_client.get(
        f"/api/v1/identity/workspaces/{ws_id}/features/video_studio",
        headers=owner_auth_headers,
    )
    assert restricted_res.status_code == 403

    blocked_invite_res = await async_client.post(
        f"/api/v1/identity/workspaces/{ws_id}/invitations",
        headers=owner_auth_headers,
        json={"email": "blocked-invite@discoverx.ai", "role": "member"},
    )
    assert blocked_invite_res.status_code == 403


@pytest.mark.anyio
async def test_secure_account_deletion_and_data_export_flow(
    async_client: httpx.AsyncClient,
) -> None:
    clear_email_outbox()
    email = "delete-me@discoverx.ai"
    password = "DeletePass123!"

    reg_res = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Delete Candidate"},
    )
    assert reg_res.status_code == 201
    await async_client.post(
        "/api/v1/auth/verify-email",
        json={"token": reg_res.json()["verification_token"]},
    )

    login_res = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    # Create an extra workspace so content/workspace removal is exercised
    ws_res = await async_client.post(
        "/api/v1/identity/workspaces",
        headers=headers,
        json={"name": "Disposable Studio"},
    )
    assert ws_res.status_code == 201

    # 1. Data export returns user, workspaces, and sessions without secrets
    export_res = await async_client.get("/api/v1/identity/me/export", headers=headers)
    assert export_res.status_code == 200
    export_data = export_res.json()
    assert export_data["user"]["email"] == email
    assert "hashed_password" not in export_data["user"]
    assert len(export_data["workspaces"]) == 2
    assert len(export_data["sessions"]) >= 1

    # 2. Request account deletion
    del_req_res = await async_client.post(
        "/api/v1/identity/me/delete-request",
        headers=headers,
    )
    assert del_req_res.status_code == 200
    del_req_data = del_req_res.json()
    assert del_req_data["export_url"] == "/api/v1/identity/me/export"
    confirm_token = del_req_data["confirmation_token"]
    assert confirm_token

    outbox = get_email_outbox()
    assert any(m.template == "account_deletion_confirmation" for m in outbox)

    # Wrong confirmation phrase is rejected
    bad_phrase = await async_client.post(
        "/api/v1/identity/me/delete-confirm",
        headers=headers,
        json={"confirmation_token": confirm_token, "confirmation_phrase": "NOPE"},
    )
    assert bad_phrase.status_code == 422

    # 3. Confirm account deletion -> removes account/content and offers final export
    del_confirm_res = await async_client.post(
        "/api/v1/identity/me/delete-confirm",
        headers=headers,
        json={"confirmation_token": confirm_token, "confirmation_phrase": "DELETE"},
    )
    assert del_confirm_res.status_code == 200
    confirm_data = del_confirm_res.json()
    assert confirm_data["deleted"] is True
    assert confirm_data["removed_workspaces_count"] == 2
    assert confirm_data["revoked_sessions_count"] >= 1
    assert confirm_data["data_export"]["user"]["email"] == email

    # 4. Old JWT and login are permanently rejected
    me_after_delete = await async_client.get("/api/v1/identity/me", headers=headers)
    assert me_after_delete.status_code == 401

    login_after_delete = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login_after_delete.status_code == 401
