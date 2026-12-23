from __future__ import annotations

import uuid

import httpx
import pytest
from app.core.config import Settings
from app.modules.social.crypto import decrypt_token
from app.modules.social.models import SocialAccount
from sqlalchemy.orm import Session, sessionmaker


@pytest.mark.anyio
async def test_publishing_oauth_connect_refresh_disconnect_youtube_instagram_linkedin(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
) -> None:
    session_factory, _ = seeded_db

    providers_resp = await async_client.get(
        "/api/v1/publishing/oauth/providers",
        headers=owner_auth_headers,
    )
    assert providers_resp.status_code == 200
    platforms = {p["platform"] for p in providers_resp.json()}
    assert platforms == {"youtube", "instagram", "linkedin"}

    secret_substrings = (
        "yt-secret-access",
        "yt-secret-refresh",
        "ig-secret-access",
        "li-secret-access",
        "super-secret-client",
        "enc:v1:",
    )

    account_ids: dict[str, str] = {}
    for platform, access_tok, refresh_tok in (
        ("youtube", "yt-secret-access-token-123", "yt-secret-refresh-token-456"),
        ("instagram", "ig-secret-access-token-123", "ig-secret-refresh-token-456"),
        ("linkedin", "li-secret-access-token-123", "li-secret-refresh-token-456"),
    ):
        auth_resp = await async_client.post(
            "/api/v1/publishing/oauth/authorize",
            headers=owner_auth_headers,
            json={
                "platform": platform,
                "redirect_uri": "https://app.discoverx.ai/integrations/callback",
            },
        )
        assert auth_resp.status_code == 200
        assert "state=" in auth_resp.json()["authorize_url"]

        connect_resp = await async_client.post(
            "/api/v1/publishing/oauth/connect",
            headers=owner_auth_headers,
            json={
                "platform": platform,
                "account_handle": f"@discoverx_{platform}",
                "display_name": f"DiscoverX {platform.title()}",
                "access_token": access_tok,
                "refresh_token": refresh_tok,
                "client_secret": "super-secret-client-value",
            },
        )
        assert connect_resp.status_code == 201
        raw_text = connect_resp.text
        for secret in secret_substrings:
            assert secret not in raw_text
        data = connect_resp.json()
        assert data["platform"] == platform
        assert data["status"] == "connected"
        assert data["has_access_token"] is True
        assert data["has_refresh_token"] is True
        assert "access_token_encrypted" not in data
        assert "refresh_token_encrypted" not in data
        account_ids[platform] = data["id"]

    # Verify encrypted storage at rest
    with session_factory() as db:
        yt_row = db.get(SocialAccount, uuid.UUID(account_ids["youtube"]))
        assert yt_row is not None
        assert yt_row.access_token_encrypted is not None
        assert yt_row.access_token_encrypted.startswith("enc:v1:")
        assert "yt-secret-access-token-123" not in yt_row.access_token_encrypted
        assert (
            decrypt_token(yt_row.access_token_encrypted, test_settings)
            == "yt-secret-access-token-123"
        )

    # Refresh YouTube token and verify no secrets in response
    refresh_resp = await async_client.post(
        f"/api/v1/publishing/oauth/accounts/{account_ids['youtube']}/refresh",
        headers=owner_auth_headers,
    )
    assert refresh_resp.status_code == 200
    assert refresh_resp.json()["last_refreshed_at"] is not None
    for secret in secret_substrings:
        assert secret not in refresh_resp.text

    # List accounts -> no secrets exposed
    list_resp = await async_client.get(
        "/api/v1/publishing/oauth/accounts",
        headers=owner_auth_headers,
    )
    assert list_resp.status_code == 200
    assert len(list_resp.json()) >= 3
    for secret in secret_substrings:
        assert secret not in list_resp.text

    # Disconnect LinkedIn account -> tokens purged
    disc_resp = await async_client.delete(
        f"/api/v1/publishing/oauth/accounts/{account_ids['linkedin']}",
        headers=owner_auth_headers,
    )
    assert disc_resp.status_code == 200
    disc_data = disc_resp.json()
    assert disc_data["status"] == "disconnected"
    assert disc_data["tokens_removed"] is True

    with session_factory() as db:
        li_row = db.get(SocialAccount, uuid.UUID(account_ids["linkedin"]))
        assert li_row is not None
        assert li_row.access_token_encrypted is None
        assert li_row.refresh_token_encrypted is None
