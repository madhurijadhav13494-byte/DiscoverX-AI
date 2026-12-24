from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.analytics.models import PlatformMetric
from app.modules.analytics.service import (
    _compute_engagement_rate,
    _create_snapshot_from_values,
    _resolve_post_topics_and_titles,
)
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.social.platform_adapters import PLATFORM_SPECS

PlatformMetricsFetcher = Callable[[SocialPost, SocialAccount], dict[str, Any]]


class PlatformMetricRecordResponse(BaseModel):
    """Serialized row from the platform_metrics table."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    social_post_id: uuid.UUID
    social_account_id: uuid.UUID
    platform: str
    external_post_id: str | None
    metric_date: datetime
    views: int | None
    likes: int | None
    comments: int | None
    shares: int | None
    impressions: int | None
    watch_time_seconds: int | None
    engagement_rate: float | None
    api_source: str


class IngestPlatformMetricsResponse(BaseModel):
    """Summary of a platform_metrics ingestion run."""

    ingested_count: int
    skipped_count: int
    records: list[PlatformMetricRecordResponse] = Field(default_factory=list)


def fetch_connected_platform_metrics(
    post: SocialPost,
    account: SocialAccount,
) -> dict[str, Any]:
    """Read metrics reported by the connected platform API response payload."""
    spec = PLATFORM_SPECS.get(post.platform)
    api_source = spec.official_api_name if spec is not None else f"{post.platform}_api"
    resp_metrics = (post.platform_response or {}).get("metrics")
    if isinstance(resp_metrics, dict):
        return {
            "views": resp_metrics.get("views"),
            "likes": resp_metrics.get("likes"),
            "comments": resp_metrics.get("comments"),
            "shares": resp_metrics.get("shares"),
            "impressions": resp_metrics.get("impressions"),
            "watch_time_seconds": (
                resp_metrics.get("watch_time_seconds") if post.platform == "youtube" else None
            ),
            "engagement_rate": resp_metrics.get("engagement_rate"),
            "api_source": api_source,
            "raw_payload": {
                "account_handle": account.account_handle,
                "external_post_id": post.platform_post_id,
                **resp_metrics,
            },
        }

    return {
        "views": 0,
        "likes": 0,
        "comments": 0,
        "shares": 0,
        "impressions": None,
        "watch_time_seconds": 0 if post.platform == "youtube" else None,
        "engagement_rate": None,
        "api_source": api_source,
        "raw_payload": {
            "account_handle": account.account_handle,
            "external_post_id": post.platform_post_id,
        },
    }


def _to_record_response(record: PlatformMetric) -> PlatformMetricRecordResponse:
    metric_date = (
        record.metric_date.replace(tzinfo=UTC)
        if record.metric_date.tzinfo is None
        else record.metric_date.astimezone(UTC)
    )
    return PlatformMetricRecordResponse(
        id=record.id,
        workspace_id=record.workspace_id,
        social_post_id=record.social_post_id,
        social_account_id=record.social_account_id,
        platform=record.platform,
        external_post_id=record.external_post_id,
        metric_date=metric_date,
        views=record.views,
        likes=record.likes,
        comments=record.comments,
        shares=record.shares,
        impressions=record.impressions,
        watch_time_seconds=record.watch_time_seconds,
        engagement_rate=record.engagement_rate,
        api_source=record.api_source,
    )


def ingest_platform_metrics(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID | None = None,
    fetcher: PlatformMetricsFetcher | None = None,
) -> IngestPlatformMetricsResponse:
    """Ingest metrics from connected platform APIs into platform_metrics and snapshots."""
    fetch_fn = fetcher or fetch_connected_platform_metrics
    now = datetime.now(UTC)

    stmt = (
        select(SocialPost, SocialAccount)
        .join(SocialAccount, SocialPost.social_account_id == SocialAccount.id)
        .where(SocialPost.workspace_id == workspace_id)
    )
    if post_id is not None:
        stmt = stmt.where(SocialPost.id == post_id)

    rows = db.execute(stmt).all()
    eligible: list[tuple[SocialPost, SocialAccount]] = []
    skipped_count = 0
    for post, account in rows:
        if post.status != "published" or account.status != "connected":
            skipped_count += 1
            continue
        eligible.append((post, account))

    _, topics_by_job = _resolve_post_topics_and_titles(
        db, video_job_ids={post.video_job_id for post, _ in eligible}
    )

    records: list[PlatformMetric] = []
    for post, account in eligible:
        payload = fetch_fn(post, account)
        engagement = _compute_engagement_rate(
            views=payload.get("views"),
            likes=payload.get("likes"),
            comments=payload.get("comments"),
            shares=payload.get("shares"),
            explicit_rate=payload.get("engagement_rate"),
        )
        record = PlatformMetric(
            workspace_id=post.workspace_id,
            social_post_id=post.id,
            social_account_id=account.id,
            platform=post.platform,
            external_post_id=post.platform_post_id,
            metric_date=now,
            views=payload.get("views"),
            likes=payload.get("likes"),
            comments=payload.get("comments"),
            shares=payload.get("shares"),
            impressions=payload.get("impressions"),
            watch_time_seconds=payload.get("watch_time_seconds"),
            engagement_rate=engagement,
            api_source=str(payload.get("api_source") or "platform_api"),
            raw_payload=dict(payload.get("raw_payload") or {}),
        )
        db.add(record)
        records.append(record)

        _create_snapshot_from_values(
            db,
            post=post,
            topic=topics_by_job.get(post.video_job_id),
            collected_at=now,
            views=record.views,
            likes=record.likes,
            comments=record.comments,
            shares=record.shares,
            watch_time_seconds=record.watch_time_seconds,
            engagement_rate=record.engagement_rate,
            raw_payload=record.raw_payload,
            source=record.api_source,
        )

    db.commit()
    for record in records:
        db.refresh(record)

    return IngestPlatformMetricsResponse(
        ingested_count=len(records),
        skipped_count=skipped_count,
        records=[_to_record_response(r) for r in records],
    )


def ingest_all_workspaces_platform_metrics(db: Session) -> dict[str, int]:
    """Worker helper to ingest platform_metrics across all workspaces."""
    workspace_ids = db.scalars(
        select(SocialPost.workspace_id)
        .join(SocialAccount, SocialPost.social_account_id == SocialAccount.id)
        .where(SocialPost.status == "published", SocialAccount.status == "connected")
        .distinct()
    ).all()
    total_ingested = 0
    for ws_id in workspace_ids:
        result = ingest_platform_metrics(db, workspace_id=ws_id)
        total_ingested += result.ingested_count
    return {"workspaces": len(workspace_ids), "ingested": total_ingested}
