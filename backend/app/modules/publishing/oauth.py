from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.social.schemas import (
    SocialAccountConnectRequest,
    SocialAccountDisconnectResponse,
    SocialAccountResponse,
    SocialPlatformType,
)
from app.modules.social.service import (
    connect_social_account,
    disconnect_social_account,
    list_social_accounts,
    refresh_social_account_token,
)

oauth_router = APIRouter(prefix="/api/v1/publishing/oauth", tags=["publishing-oauth"])


@dataclass(frozen=True)
class OAuthProviderConfig:
    """Official OAuth 2.0 configuration for a supported publishing platform."""

    platform: SocialPlatformType
    display_name: str
    official_api_name: str
    authorize_url: str
    token_url: str
    default_scopes: tuple[str, ...]
    supported_capabilities: tuple[str, ...]


OAUTH_PROVIDER_CONFIGS: dict[SocialPlatformType, OAuthProviderConfig] = {
    "youtube": OAuthProviderConfig(
        platform="youtube",
        display_name="YouTube",
        official_api_name="YouTube Data API v3",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        default_scopes=(
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.readonly",
        ),
        supported_capabilities=("video_upload", "thumbnail_upload", "caption_update"),
    ),
    "instagram": OAuthProviderConfig(
        platform="instagram",
        display_name="Instagram",
        official_api_name="Instagram Graph API",
        authorize_url="https://www.facebook.com/v20.0/dialog/oauth",
        token_url="https://graph.facebook.com/v20.0/oauth/access_token",
        default_scopes=(
            "instagram_basic",
            "instagram_content_publish",
            "pages_show_list",
        ),
        supported_capabilities=("reels_publish", "caption_publish", "media_container"),
    ),
    "linkedin": OAuthProviderConfig(
        platform="linkedin",
        display_name="LinkedIn",
        official_api_name="LinkedIn Marketing & Share API",
        authorize_url="https://www.linkedin.com/oauth/v2/authorization",
        token_url="https://www.linkedin.com/oauth/v2/accessToken",
        default_scopes=("openid", "profile", "w_member_social"),
        supported_capabilities=("video_post", "share_update", "ugc_post"),
    ),
}


class OAuthProviderSummary(BaseModel):
    """Public OAuth provider metadata (no client secrets)."""

    platform: SocialPlatformType
    display_name: str
    official_api_name: str
    authorize_url: str
    default_scopes: list[str]
    supported_capabilities: list[str]


class OAuthAuthorizeRequest(BaseModel):
    """Request to build an OAuth authorization URL for YouTube, Instagram, or LinkedIn."""

    platform: SocialPlatformType
    redirect_uri: str = Field(min_length=8, max_length=512)
    scopes: list[str] = Field(default_factory=list)
    state: str | None = Field(default=None, max_length=128)


class OAuthAuthorizeResponse(BaseModel):
    """OAuth authorization URL and CSRF state token (no secrets)."""

    platform: SocialPlatformType
    authorize_url: str
    state: str
    scopes: list[str]


def list_oauth_providers() -> list[OAuthProviderSummary]:
    """Return supported OAuth providers without any secret configuration."""
    return [
        OAuthProviderSummary(
            platform=cfg.platform,
            display_name=cfg.display_name,
            official_api_name=cfg.official_api_name,
            authorize_url=cfg.authorize_url,
            default_scopes=list(cfg.default_scopes),
            supported_capabilities=list(cfg.supported_capabilities),
        )
        for cfg in OAUTH_PROVIDER_CONFIGS.values()
    ]


def build_oauth_authorization_url(payload: OAuthAuthorizeRequest) -> OAuthAuthorizeResponse:
    """Construct an OAuth 2.0 authorization URL for YouTube, Instagram, or LinkedIn."""
    cfg = OAUTH_PROVIDER_CONFIGS.get(payload.platform)
    if cfg is None:
        raise AppError(
            f"Unsupported OAuth platform: {payload.platform}",
            code="unsupported_oauth_platform",
            status_code=422,
        )
    scopes = list(dict.fromkeys(payload.scopes or cfg.default_scopes))
    state = payload.state or secrets.token_urlsafe(24)
    query = urlencode(
        {
            "response_type": "code",
            "redirect_uri": payload.redirect_uri,
            "scope": " ".join(scopes),
            "state": state,
        }
    )
    return OAuthAuthorizeResponse(
        platform=cfg.platform,
        authorize_url=f"{cfg.authorize_url}?{query}",
        state=state,
        scopes=scopes,
    )


def connect_oauth_account(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    payload: SocialAccountConnectRequest,
    settings: Settings | None = None,
) -> SocialAccountResponse:
    """Connect YouTube, Instagram, or LinkedIn with encrypted token storage and no secret return."""
    if payload.platform not in OAUTH_PROVIDER_CONFIGS:
        raise AppError(
            f"Unsupported OAuth platform: {payload.platform}",
            code="unsupported_oauth_platform",
            status_code=422,
        )
    return connect_social_account(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        payload=payload,
        settings=settings,
    )


def refresh_oauth_account(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    settings: Settings | None = None,
) -> SocialAccountResponse:
    """Refresh stored encrypted OAuth token and return sanitized account state."""
    return refresh_social_account_token(
        db,
        workspace_id=workspace_id,
        account_id=account_id,
        settings=settings,
    )


def disconnect_oauth_account(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
) -> SocialAccountDisconnectResponse:
    """Disconnect an OAuth social account and purge encrypted tokens."""
    return disconnect_social_account(
        db,
        workspace_id=workspace_id,
        account_id=account_id,
    )


def list_oauth_accounts(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    include_disconnected: bool = False,
) -> list[SocialAccountResponse]:
    """List workspace OAuth accounts without exposing any token material."""
    return list_social_accounts(
        db,
        workspace_id=workspace_id,
        include_disconnected=include_disconnected,
    )


@oauth_router.get("/providers", response_model=list[OAuthProviderSummary])
def list_oauth_providers_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
) -> list[OAuthProviderSummary]:
    """List supported OAuth publishing providers."""
    _ = context
    return list_oauth_providers()


@oauth_router.post("/authorize", response_model=OAuthAuthorizeResponse)
def build_oauth_authorize_url_endpoint(
    payload: OAuthAuthorizeRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
) -> OAuthAuthorizeResponse:
    """Build an OAuth 2.0 authorization URL for YouTube, Instagram, or LinkedIn."""
    _ = context
    return build_oauth_authorization_url(payload)


@oauth_router.post(
    "/connect",
    response_model=SocialAccountResponse,
    status_code=status.HTTP_201_CREATED,
)
def connect_oauth_account_endpoint(
    payload: SocialAccountConnectRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SocialAccountResponse:
    """Connect an OAuth social account with encrypted token storage and no secrets in response."""
    return connect_oauth_account(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        payload=payload,
        settings=settings,
    )


@oauth_router.get("/accounts", response_model=list[SocialAccountResponse])
def list_oauth_accounts_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    include_disconnected: Annotated[bool, Query()] = False,
) -> list[SocialAccountResponse]:
    """List connected OAuth accounts without exposing tokens or secrets."""
    return list_oauth_accounts(
        db,
        workspace_id=context.workspace_id,
        include_disconnected=include_disconnected,
    )


@oauth_router.post("/accounts/{account_id}/refresh", response_model=SocialAccountResponse)
def refresh_oauth_account_endpoint(
    account_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SocialAccountResponse:
    """Refresh an OAuth social account's encrypted access token."""
    return refresh_oauth_account(
        db,
        workspace_id=context.workspace_id,
        account_id=account_id,
        settings=settings,
    )


@oauth_router.delete("/accounts/{account_id}", response_model=SocialAccountDisconnectResponse)
def disconnect_oauth_account_endpoint(
    account_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> SocialAccountDisconnectResponse:
    """Disconnect an OAuth social account and remove encrypted tokens."""
    return disconnect_oauth_account(
        db,
        workspace_id=context.workspace_id,
        account_id=account_id,
    )
