from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

TimeRange = Literal["7d", "30d", "90d", "all"]


class MetricEntryInput(BaseModel):
    """Explicit collected metrics payload for a published social post."""

    social_post_id: uuid.UUID
    collected_at: datetime | None = None
    views: int | None = Field(default=None, ge=0)
    likes: int | None = Field(default=None, ge=0)
    comments: int | None = Field(default=None, ge=0)
    shares: int | None = Field(default=None, ge=0)
    watch_time_seconds: int | None = Field(default=None, ge=0)
    engagement_rate: float | None = Field(default=None, ge=0.0)
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class CollectMetricsRequest(BaseModel):
    """Trigger metrics collection for connected accounts with published posts."""

    post_id: uuid.UUID | None = None
    entries: list[MetricEntryInput] | None = None


class PostMetricSnapshotResponse(BaseModel):
    """Persisted point-in-time metrics snapshot for a published post."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    social_post_id: uuid.UUID
    social_account_id: uuid.UUID
    video_job_id: uuid.UUID
    platform: str
    topic: str | None
    collected_at: datetime
    views: int | None
    likes: int | None
    comments: int | None
    shares: int | None
    watch_time_seconds: int | None
    engagement_rate: float | None
    unavailable_metrics: list[str]
    source: str


class CollectMetricsResponse(BaseModel):
    """Result of a metrics collection run."""

    collected_count: int
    skipped_count: int
    snapshots: list[PostMetricSnapshotResponse]


class MetricTotals(BaseModel):
    """Aggregated metric totals where None explicitly means unavailable (distinct from 0)."""

    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    watch_time_seconds: int | None = None
    engagement_rate: float | None = None
    unavailable_metrics: list[str] = Field(default_factory=list)


class MetricComparison(BaseModel):
    """Historical comparison deltas against the previous equivalent time period."""

    views_delta: int | None = None
    views_delta_pct: float | None = None
    likes_delta: int | None = None
    likes_delta_pct: float | None = None
    comments_delta: int | None = None
    comments_delta_pct: float | None = None
    shares_delta: int | None = None
    shares_delta_pct: float | None = None
    watch_time_seconds_delta: int | None = None
    watch_time_seconds_delta_pct: float | None = None
    engagement_rate_delta: float | None = None


class TopicPerformanceItem(BaseModel):
    """Aggregated performance grouped by content topic."""

    topic: str
    posts_count: int
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    watch_time_seconds: int | None = None
    engagement_rate: float | None = None
    unavailable_metrics: list[str] = Field(default_factory=list)


class ContentPerformanceItem(BaseModel):
    """Ranked performance for a published video/post."""

    social_post_id: uuid.UUID
    video_job_id: uuid.UUID
    title: str
    topic: str | None
    platform: str
    published_at: datetime | None
    collected_at: datetime
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    watch_time_seconds: int | None = None
    engagement_rate: float | None = None
    unavailable_metrics: list[str] = Field(default_factory=list)


class AnalyticsRecommendation(BaseModel):
    """Data-grounded content recommendation derived strictly from real collected metrics."""

    id: str
    category: Literal["platform", "topic", "engagement", "trend"]
    title: str
    rationale: str
    priority: Literal["high", "medium", "low"]
    data_points: dict[str, Any] = Field(default_factory=dict)


class AnalyticsOverviewResponse(BaseModel):
    """Analytics overview with totals, historical comparison, top content, and recommendations."""

    time_range: TimeRange
    has_data: bool
    published_posts_count: int
    tracked_posts_count: int
    totals: MetricTotals
    previous_period: MetricTotals | None = None
    comparison: MetricComparison | None = None
    top_topics: list[TopicPerformanceItem] = Field(default_factory=list)
    best_videos: list[ContentPerformanceItem] = Field(default_factory=list)
    recommendations: list[AnalyticsRecommendation] = Field(default_factory=list)


class PlatformPerformanceItem(BaseModel):
    """Per-platform aggregated performance and historical delta."""

    platform: str
    official_api_name: str
    posts_count: int
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    watch_time_seconds: int | None = None
    engagement_rate: float | None = None
    unavailable_metrics: list[str] = Field(default_factory=list)
    previous_views: int | None = None
    views_delta_pct: float | None = None


class AnalyticsPlatformsResponse(BaseModel):
    """Per-platform performance breakdown."""

    time_range: TimeRange
    has_data: bool
    platforms: list[PlatformPerformanceItem] = Field(default_factory=list)


class AnalyticsContentResponse(BaseModel):
    """Best-performing published videos ranked by real collected metrics."""

    time_range: TimeRange
    has_data: bool
    items: list[ContentPerformanceItem] = Field(default_factory=list)


class TrendPointItem(BaseModel):
    """Daily aggregated metrics trend point."""

    date: str
    posts_count: int
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    watch_time_seconds: int | None = None
    engagement_rate: float | None = None
    unavailable_metrics: list[str] = Field(default_factory=list)


class AnalyticsTrendsResponse(BaseModel):
    """Time-series trends, topic performance, and recommendations."""

    time_range: TimeRange
    has_data: bool
    points: list[TrendPointItem] = Field(default_factory=list)
    topics: list[TopicPerformanceItem] = Field(default_factory=list)
    recommendations: list[AnalyticsRecommendation] = Field(default_factory=list)
