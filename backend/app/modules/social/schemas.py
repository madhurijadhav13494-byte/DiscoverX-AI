from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

SocialPlatformType = Literal["youtube", "instagram", "linkedin"]
SocialAccountStatusType = Literal["connected", "disconnected"]
PostStatusType = Literal[
    "pending_approval",
    "scheduled",
    "publishing",
    "published",
    "failed",
    "cancelled",
]
ApprovalStatusType = Literal["pending_approval", "approved", "rejected"]


class SocialAccountConnectRequest(BaseModel):
    platform: SocialPlatformType
    account_handle: str = Field(min_length=2, max_length=256)
    display_name: str = Field(min_length=2, max_length=256)
    external_account_id: str | None = Field(default=None, max_length=256)
    access_token: str = Field(min_length=8, max_length=2048)
    refresh_token: str | None = Field(default=None, max_length=2048)
    client_secret: str | None = Field(default=None, max_length=2048)
    scopes: list[str] = Field(default_factory=list)
    token_expires_in_seconds: int = Field(default=3600, ge=60, le=31536000)


class SocialAccountResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    platform: SocialPlatformType
    external_account_id: str
    account_handle: str
    display_name: str
    status: SocialAccountStatusType
    granted_scopes: list[str]
    official_api_name: str
    supported_capabilities: list[str]
    has_access_token: bool
    has_refresh_token: bool
    token_expires_at: datetime | None
    last_refreshed_at: datetime | None
    disconnected_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SocialAccountDisconnectResponse(BaseModel):
    account_id: uuid.UUID
    platform: SocialPlatformType
    status: SocialAccountStatusType
    tokens_removed: bool
    stopped_post_count: int
    disconnected_at: datetime


class PostScheduleRequest(BaseModel):
    video_job_id: uuid.UUID
    social_account_id: uuid.UUID
    scheduled_for: datetime | None = None
    caption_override: str | None = Field(default=None, max_length=5000)
    hashtags_override: list[str] | None = None
    thumbnail_title: str | None = Field(default=None, max_length=200)
    simulate_publish_failure: bool = False


class PostApprovePublishRequest(BaseModel):
    approved: bool = True
    publish_immediately: bool = True
    caption: str | None = Field(default=None, max_length=5000)
    hashtags: list[str] | None = None


class PostRescheduleRequest(BaseModel):
    scheduled_for: datetime


class PostRetryRequest(BaseModel):
    simulate_publish_failure: bool = False


class PostResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    video_job_id: uuid.UUID
    social_account_id: uuid.UUID
    account_handle: str | None = None
    account_display_name: str | None = None
    platform: SocialPlatformType
    status: PostStatusType
    approval_status: ApprovalStatusType
    requires_approval: bool
    retry_available: bool
    scheduled_for: datetime | None
    approved_at: datetime | None
    published_at: datetime | None
    prepared_caption: str
    prepared_hashtags: list[str]
    prepared_thumbnail: dict[str, Any]
    compatibility_report: dict[str, Any]
    capabilities_used: list[str]
    attempt_count: int
    last_attempt_at: datetime | None
    platform_post_id: str | None
    platform_post_url: str | None
    platform_response: dict[str, Any]
    error_message: str | None
    created_at: datetime
    updated_at: datetime
