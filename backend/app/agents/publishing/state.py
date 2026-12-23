from __future__ import annotations

from datetime import datetime
from typing import Any, TypedDict

from app.modules.social.models import SocialAccount
from app.modules.videos.models import VideoJob


class PublishingGraphState(TypedDict, total=False):
    """State passed through the Publishing Agent pipeline."""

    video_job: VideoJob
    account: SocialAccount
    scheduled_for: datetime | None
    caption_override: str | None
    hashtags_override: list[str] | None
    thumbnail_title: str | None

    compatibility_report: dict[str, Any]
    capabilities_used: list[str]
    selected_ratio: str | None
    compatible: bool
    failed_checks: list[str]

    prepared_caption: str
    prepared_hashtags: list[str]
    prepared_thumbnail: dict[str, Any]

    approval_status: str
    status: str
    requires_approval: bool
