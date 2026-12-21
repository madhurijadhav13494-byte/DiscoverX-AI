from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.analytics.models import PostMetricSnapshot
from app.modules.analytics.schemas import (
    AnalyticsContentResponse,
    AnalyticsOverviewResponse,
    AnalyticsPlatformsResponse,
    AnalyticsRecommendation,
    AnalyticsTrendsResponse,
    CollectMetricsRequest,
    CollectMetricsResponse,
    ContentPerformanceItem,
    MetricComparison,
    MetricTotals,
    PlatformPerformanceItem,
    PostMetricSnapshotResponse,
    TimeRange,
    TopicPerformanceItem,
    TrendPointItem,
)
from app.modules.content.models import ContentProject
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.social.platform_adapters import PLATFORM_SPECS
from app.modules.videos.models import VideoJob

METRIC_FIELDS = ("views", "likes", "comments", "shares", "watch_time_seconds", "engagement_rate")

# Platform API metric availability: YouTube exposes watch time; Instagram/LinkedIn do not.
PLATFORM_SUPPORTED_METRICS: dict[str, frozenset[str]] = {
    "youtube": frozenset(
        {"views", "likes", "comments", "shares", "watch_time_seconds", "engagement_rate"}
    ),
    "instagram": frozenset({"views", "likes", "comments", "shares", "engagement_rate"}),
    "linkedin": frozenset({"views", "likes", "comments", "shares", "engagement_rate"}),
}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _compute_engagement_rate(
    *,
    views: int | None,
    likes: int | None,
    comments: int | None,
    shares: int | None,
    explicit_rate: float | None,
) -> float | None:
    if explicit_rate is not None:
        return round(float(explicit_rate), 2)
    if views is None:
        return None
    available_interactions = [v for v in (likes, comments, shares) if v is not None]
    if not available_interactions:
        return None
    if views == 0:
        return 0.0
    return round((sum(available_interactions) / views) * 100.0, 2)


def _resolve_post_topics_and_titles(
    db: Session,
    *,
    video_job_ids: set[uuid.UUID],
) -> tuple[dict[uuid.UUID, str], dict[uuid.UUID, str]]:
    if not video_job_ids:
        return {}, {}
    jobs = db.scalars(select(VideoJob).where(VideoJob.id.in_(video_job_ids))).all()
    project_ids = {j.content_project_id for j in jobs if j.content_project_id is not None}
    projects_by_id: dict[uuid.UUID, ContentProject] = {}
    if project_ids:
        projects = db.scalars(
            select(ContentProject).where(ContentProject.id.in_(project_ids))
        ).all()
        projects_by_id = {p.id: p for p in projects}

    titles: dict[uuid.UUID, str] = {}
    topics: dict[uuid.UUID, str] = {}
    for job in jobs:
        titles[job.id] = job.title
        project = projects_by_id.get(job.content_project_id) if job.content_project_id else None
        topics[job.id] = project.topic if project is not None and project.topic else job.title
    return titles, topics


def _to_snapshot_response(snapshot: PostMetricSnapshot) -> PostMetricSnapshotResponse:
    return PostMetricSnapshotResponse(
        id=snapshot.id,
        workspace_id=snapshot.workspace_id,
        social_post_id=snapshot.social_post_id,
        social_account_id=snapshot.social_account_id,
        video_job_id=snapshot.video_job_id,
        platform=snapshot.platform,
        topic=snapshot.topic,
        collected_at=_ensure_utc(snapshot.collected_at),
        views=snapshot.views,
        likes=snapshot.likes,
        comments=snapshot.comments,
        shares=snapshot.shares,
        watch_time_seconds=snapshot.watch_time_seconds,
        engagement_rate=snapshot.engagement_rate,
        unavailable_metrics=list(snapshot.unavailable_metrics or []),
        source=snapshot.source,
    )


def _create_snapshot_from_values(
    db: Session,
    *,
    post: SocialPost,
    topic: str | None,
    collected_at: datetime,
    views: int | None,
    likes: int | None,
    comments: int | None,
    shares: int | None,
    watch_time_seconds: int | None,
    engagement_rate: float | None,
    raw_payload: dict[str, Any],
    source: str,
) -> PostMetricSnapshot:
    supported = PLATFORM_SUPPORTED_METRICS.get(post.platform, frozenset(METRIC_FIELDS))
    if "watch_time_seconds" not in supported and watch_time_seconds is None:
        watch_val = None
    else:
        watch_val = watch_time_seconds

    computed_engagement = _compute_engagement_rate(
        views=views,
        likes=likes,
        comments=comments,
        shares=shares,
        explicit_rate=engagement_rate,
    )

    values_map: dict[str, int | float | None] = {
        "views": views,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "watch_time_seconds": watch_val,
        "engagement_rate": computed_engagement,
    }
    unavailable = [field for field in METRIC_FIELDS if values_map[field] is None]

    snapshot = PostMetricSnapshot(
        workspace_id=post.workspace_id,
        social_post_id=post.id,
        social_account_id=post.social_account_id,
        video_job_id=post.video_job_id,
        platform=post.platform,
        topic=topic,
        collected_at=_ensure_utc(collected_at),
        views=views,
        likes=likes,
        comments=comments,
        shares=shares,
        watch_time_seconds=watch_val,
        engagement_rate=computed_engagement,
        unavailable_metrics=unavailable,
        raw_payload=raw_payload,
        source=source,
    )
    db.add(snapshot)
    return snapshot


def _extract_platform_metrics(post: SocialPost) -> tuple[dict[str, Any], str]:
    """Read real metrics if present, else baseline 0s for supported metrics."""
    supported = PLATFORM_SUPPORTED_METRICS.get(post.platform, frozenset(METRIC_FIELDS))
    resp_metrics = (post.platform_response or {}).get("metrics")
    if isinstance(resp_metrics, dict):
        return (
            {
                "views": resp_metrics.get("views"),
                "likes": resp_metrics.get("likes"),
                "comments": resp_metrics.get("comments"),
                "shares": resp_metrics.get("shares"),
                "watch_time_seconds": resp_metrics.get("watch_time_seconds"),
                "engagement_rate": resp_metrics.get("engagement_rate"),
                "raw_payload": dict(resp_metrics),
            },
            "platform_api",
        )

    # No fake/random numbers: newly published posts start at 0 for supported metrics
    # and None (unavailable) for metrics the platform API does not expose.
    return (
        {
            "views": 0 if "views" in supported else None,
            "likes": 0 if "likes" in supported else None,
            "comments": 0 if "comments" in supported else None,
            "shares": 0 if "shares" in supported else None,
            "watch_time_seconds": 0 if "watch_time_seconds" in supported else None,
            "engagement_rate": None,
            "raw_payload": {
                "official_api": (
                    PLATFORM_SPECS[post.platform].official_api_name
                    if post.platform in PLATFORM_SPECS
                    else post.platform
                )
            },
        },
        "platform_api",
    )


def collect_workspace_metrics(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    payload: CollectMetricsRequest | None = None,
) -> CollectMetricsResponse:
    """Collect and persist metrics snapshots for connected accounts' published posts."""
    req = payload or CollectMetricsRequest()
    now = datetime.now(UTC)
    snapshots: list[PostMetricSnapshot] = []
    skipped = 0

    if req.entries:
        post_ids = {entry.social_post_id for entry in req.entries}
        posts = db.scalars(
            select(SocialPost).where(
                SocialPost.workspace_id == workspace_id,
                SocialPost.id.in_(post_ids),
            )
        ).all()
        posts_by_id = {p.id: p for p in posts}
        account_ids = {p.social_account_id for p in posts}
        accounts = (
            db.scalars(select(SocialAccount).where(SocialAccount.id.in_(account_ids))).all()
            if account_ids
            else []
        )
        accounts_by_id = {a.id: a for a in accounts}
        _, topics_by_job = _resolve_post_topics_and_titles(
            db, video_job_ids={p.video_job_id for p in posts}
        )

        for entry in req.entries:
            post = posts_by_id.get(entry.social_post_id)
            if post is None:
                raise AppError(
                    code="social_post_not_found",
                    message=f"Social post {entry.social_post_id} not found in workspace",
                    status_code=404,
                )
            account = accounts_by_id.get(post.social_account_id)
            if post.status != "published" or account is None or account.status != "connected":
                raise AppError(
                    code="social_post_not_eligible",
                    message=(
                        "Metrics can only be collected for published posts on connected accounts"
                    ),
                    status_code=422,
                )
            snap = _create_snapshot_from_values(
                db,
                post=post,
                topic=topics_by_job.get(post.video_job_id),
                collected_at=entry.collected_at or now,
                views=entry.views,
                likes=entry.likes,
                comments=entry.comments,
                shares=entry.shares,
                watch_time_seconds=entry.watch_time_seconds,
                engagement_rate=entry.engagement_rate,
                raw_payload=entry.raw_payload,
                source="ingestion_payload",
            )
            snapshots.append(snap)
    else:
        stmt = (
            select(SocialPost)
            .join(SocialAccount, SocialPost.social_account_id == SocialAccount.id)
            .where(
                SocialPost.workspace_id == workspace_id,
                SocialPost.status == "published",
                SocialAccount.status == "connected",
            )
        )
        if req.post_id is not None:
            stmt = stmt.where(SocialPost.id == req.post_id)
        eligible_posts = db.scalars(stmt).all()
        _, topics_by_job = _resolve_post_topics_and_titles(
            db, video_job_ids={p.video_job_id for p in eligible_posts}
        )

        for post in eligible_posts:
            extracted, source = _extract_platform_metrics(post)
            snap = _create_snapshot_from_values(
                db,
                post=post,
                topic=topics_by_job.get(post.video_job_id),
                collected_at=now,
                views=extracted["views"],
                likes=extracted["likes"],
                comments=extracted["comments"],
                shares=extracted["shares"],
                watch_time_seconds=extracted["watch_time_seconds"],
                engagement_rate=extracted["engagement_rate"],
                raw_payload=extracted["raw_payload"],
                source=source,
            )
            snapshots.append(snap)

    db.commit()
    for snap in snapshots:
        db.refresh(snap)

    return CollectMetricsResponse(
        collected_count=len(snapshots),
        skipped_count=skipped,
        snapshots=[_to_snapshot_response(s) for s in snapshots],
    )


def collect_all_workspaces_metrics(db: Session) -> dict[str, int]:
    """Worker helper to collect metrics across all workspaces with connected published posts."""
    workspace_ids = db.scalars(
        select(SocialPost.workspace_id)
        .join(SocialAccount, SocialPost.social_account_id == SocialAccount.id)
        .where(SocialPost.status == "published", SocialAccount.status == "connected")
        .distinct()
    ).all()
    total_collected = 0
    for ws_id in workspace_ids:
        res = collect_workspace_metrics(db, workspace_id=ws_id)
        total_collected += res.collected_count
    return {"workspaces": len(workspace_ids), "collected": total_collected}


def _time_window_bounds(
    time_range: TimeRange, *, now: datetime
) -> tuple[datetime | None, datetime | None, datetime | None]:
    if time_range == "all":
        return None, None, None
    days = {"7d": 7, "30d": 30, "90d": 90}[time_range]
    current_start = now - timedelta(days=days)
    prev_start = current_start - timedelta(days=days)
    return current_start, prev_start, current_start


def _latest_snapshots_in_window(
    snapshots: list[PostMetricSnapshot],
    *,
    start: datetime | None,
    end: datetime | None,
) -> list[PostMetricSnapshot]:
    latest_by_post: dict[uuid.UUID, PostMetricSnapshot] = {}
    for snap in snapshots:
        ts = _ensure_utc(snap.collected_at)
        if start is not None and ts < start:
            continue
        if end is not None and ts >= end:
            continue
        existing = latest_by_post.get(snap.social_post_id)
        if existing is None or ts > _ensure_utc(existing.collected_at):
            latest_by_post[snap.social_post_id] = snap
    return list(latest_by_post.values())


def _sum_optional(values: list[int | None]) -> int | None:
    non_null = [v for v in values if v is not None]
    if not non_null:
        return None
    return sum(non_null)


def _aggregate_totals(snapshots: list[PostMetricSnapshot]) -> MetricTotals:
    if not snapshots:
        return MetricTotals(unavailable_metrics=list(METRIC_FIELDS))

    views = _sum_optional([s.views for s in snapshots])
    likes = _sum_optional([s.likes for s in snapshots])
    comments = _sum_optional([s.comments for s in snapshots])
    shares = _sum_optional([s.shares for s in snapshots])
    watch_time = _sum_optional([s.watch_time_seconds for s in snapshots])
    engagement = _compute_engagement_rate(
        views=views,
        likes=likes,
        comments=comments,
        shares=shares,
        explicit_rate=None,
    )
    if engagement is None:
        rates = [s.engagement_rate for s in snapshots if s.engagement_rate is not None]
        if rates:
            engagement = round(sum(rates) / len(rates), 2)

    fields_map: dict[str, int | float | None] = {
        "views": views,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "watch_time_seconds": watch_time,
        "engagement_rate": engagement,
    }
    unavailable = [name for name in METRIC_FIELDS if fields_map[name] is None]
    return MetricTotals(
        views=views,
        likes=likes,
        comments=comments,
        shares=shares,
        watch_time_seconds=watch_time,
        engagement_rate=engagement,
        unavailable_metrics=unavailable,
    )


def _delta_int(current: int | None, previous: int | None) -> tuple[int | None, float | None]:
    if current is None or previous is None:
        return None, None
    diff = current - previous
    if previous == 0:
        return diff, None
    return diff, round((diff / previous) * 100.0, 2)


def _compute_comparison(
    current: MetricTotals, previous: MetricTotals | None
) -> MetricComparison | None:
    if previous is None:
        return None
    v_d, v_pct = _delta_int(current.views, previous.views)
    l_d, l_pct = _delta_int(current.likes, previous.likes)
    c_d, c_pct = _delta_int(current.comments, previous.comments)
    s_d, s_pct = _delta_int(current.shares, previous.shares)
    w_d, w_pct = _delta_int(current.watch_time_seconds, previous.watch_time_seconds)
    e_d = (
        round(current.engagement_rate - previous.engagement_rate, 2)
        if current.engagement_rate is not None and previous.engagement_rate is not None
        else None
    )
    return MetricComparison(
        views_delta=v_d,
        views_delta_pct=v_pct,
        likes_delta=l_d,
        likes_delta_pct=l_pct,
        comments_delta=c_d,
        comments_delta_pct=c_pct,
        shares_delta=s_d,
        shares_delta_pct=s_pct,
        watch_time_seconds_delta=w_d,
        watch_time_seconds_delta_pct=w_pct,
        engagement_rate_delta=e_d,
    )


def _build_topic_performance(snapshots: list[PostMetricSnapshot]) -> list[TopicPerformanceItem]:
    grouped: dict[str, list[PostMetricSnapshot]] = defaultdict(list)
    for snap in snapshots:
        topic_name = snap.topic or "Uncategorized"
        grouped[topic_name].append(snap)

    items: list[TopicPerformanceItem] = []
    for topic_name, group in grouped.items():
        totals = _aggregate_totals(group)
        items.append(
            TopicPerformanceItem(
                topic=topic_name,
                posts_count=len(group),
                views=totals.views,
                likes=totals.likes,
                comments=totals.comments,
                shares=totals.shares,
                watch_time_seconds=totals.watch_time_seconds,
                engagement_rate=totals.engagement_rate,
                unavailable_metrics=totals.unavailable_metrics,
            )
        )
    items.sort(
        key=lambda item: (
            item.views if item.views is not None else -1,
            item.engagement_rate if item.engagement_rate is not None else -1.0,
        ),
        reverse=True,
    )
    return items


def _build_content_items(
    db: Session,
    *,
    snapshots: list[PostMetricSnapshot],
    limit: int = 20,
) -> list[ContentPerformanceItem]:
    if not snapshots:
        return []
    post_ids = {s.social_post_id for s in snapshots}
    posts = db.scalars(select(SocialPost).where(SocialPost.id.in_(post_ids))).all()
    posts_by_id = {p.id: p for p in posts}
    titles_by_job, topics_by_job = _resolve_post_topics_and_titles(
        db, video_job_ids={s.video_job_id for s in snapshots}
    )

    items: list[ContentPerformanceItem] = []
    for snap in snapshots:
        post = posts_by_id.get(snap.social_post_id)
        items.append(
            ContentPerformanceItem(
                social_post_id=snap.social_post_id,
                video_job_id=snap.video_job_id,
                title=titles_by_job.get(snap.video_job_id, "Untitled Video"),
                topic=snap.topic or topics_by_job.get(snap.video_job_id),
                platform=snap.platform,
                published_at=_ensure_utc(post.published_at) if post and post.published_at else None,
                collected_at=_ensure_utc(snap.collected_at),
                views=snap.views,
                likes=snap.likes,
                comments=snap.comments,
                shares=snap.shares,
                watch_time_seconds=snap.watch_time_seconds,
                engagement_rate=snap.engagement_rate,
                unavailable_metrics=list(snap.unavailable_metrics or []),
            )
        )
    items.sort(
        key=lambda item: (
            item.views if item.views is not None else -1,
            item.engagement_rate if item.engagement_rate is not None else -1.0,
        ),
        reverse=True,
    )
    return items[:limit]


def _build_platform_items(
    current_snaps: list[PostMetricSnapshot],
    previous_snaps: list[PostMetricSnapshot],
) -> list[PlatformPerformanceItem]:
    current_by_platform: dict[str, list[PostMetricSnapshot]] = defaultdict(list)
    prev_by_platform: dict[str, list[PostMetricSnapshot]] = defaultdict(list)
    for snap in current_snaps:
        current_by_platform[snap.platform].append(snap)
    for snap in previous_snaps:
        prev_by_platform[snap.platform].append(snap)

    items: list[PlatformPerformanceItem] = []
    for platform, group in current_by_platform.items():
        totals = _aggregate_totals(group)
        prev_group = prev_by_platform.get(platform, [])
        prev_totals = _aggregate_totals(prev_group) if prev_group else None
        _, views_delta_pct = _delta_int(
            totals.views, prev_totals.views if prev_totals is not None else None
        )
        spec = PLATFORM_SPECS.get(platform)
        items.append(
            PlatformPerformanceItem(
                platform=platform,
                official_api_name=spec.official_api_name if spec else platform,
                posts_count=len(group),
                views=totals.views,
                likes=totals.likes,
                comments=totals.comments,
                shares=totals.shares,
                watch_time_seconds=totals.watch_time_seconds,
                engagement_rate=totals.engagement_rate,
                unavailable_metrics=totals.unavailable_metrics,
                previous_views=prev_totals.views if prev_totals is not None else None,
                views_delta_pct=views_delta_pct,
            )
        )
    items.sort(
        key=lambda item: (
            item.views if item.views is not None else -1,
            item.engagement_rate if item.engagement_rate is not None else -1.0,
        ),
        reverse=True,
    )
    return items


def _build_recommendations(
    *,
    time_range: TimeRange,
    totals: MetricTotals,
    comparison: MetricComparison | None,
    platforms: list[PlatformPerformanceItem],
    topics: list[TopicPerformanceItem],
) -> list[AnalyticsRecommendation]:
    if not platforms and not topics:
        return []

    recs: list[AnalyticsRecommendation] = []
    if platforms:
        top_platform = max(
            platforms,
            key=lambda p: (
                p.engagement_rate if p.engagement_rate is not None else -1.0,
                p.views if p.views is not None else -1,
            ),
        )
        recs.append(
            AnalyticsRecommendation(
                id="rec-top-platform",
                category="platform",
                title=f"Prioritize {top_platform.platform.capitalize()} distribution",
                rationale=(
                    f"{top_platform.platform.capitalize()} leads in the {time_range} window with "
                    f"{top_platform.views if top_platform.views is not None else 'unavailable'} "
                    f"views across {top_platform.posts_count} post(s)"
                    + (
                        f" and {top_platform.engagement_rate}% engagement."
                        if top_platform.engagement_rate is not None
                        else "."
                    )
                ),
                priority="high",
                data_points={
                    "platform": top_platform.platform,
                    "views": top_platform.views,
                    "engagement_rate": top_platform.engagement_rate,
                    "posts_count": top_platform.posts_count,
                },
            )
        )

    if topics:
        top_topic = topics[0]
        recs.append(
            AnalyticsRecommendation(
                id="rec-top-topic",
                category="topic",
                title=f"Double down on '{top_topic.topic}'",
                rationale=(
                    f"Topic '{top_topic.topic}' achieved "
                    f"{top_topic.views if top_topic.views is not None else 'unavailable'} views "
                    f"in {time_range}"
                    + (
                        f" ({top_topic.engagement_rate}% engagement)."
                        if top_topic.engagement_rate is not None
                        else "."
                    )
                ),
                priority="high",
                data_points={
                    "topic": top_topic.topic,
                    "views": top_topic.views,
                    "engagement_rate": top_topic.engagement_rate,
                    "posts_count": top_topic.posts_count,
                },
            )
        )

    if comparison is not None and comparison.views_delta_pct is not None:
        direction = "up" if comparison.views_delta_pct >= 0 else "down"
        recs.append(
            AnalyticsRecommendation(
                id="rec-historical-trend",
                category="trend",
                title=(
                    f"Reach is {direction} {abs(comparison.views_delta_pct)}% "
                    f"vs prior {time_range}"
                ),
                rationale=(
                    f"Total views changed by {comparison.views_delta} "
                    f"({comparison.views_delta_pct}%) compared to the previous {time_range} period."
                ),
                priority="medium" if comparison.views_delta_pct >= 0 else "high",
                data_points={
                    "views_delta": comparison.views_delta,
                    "views_delta_pct": comparison.views_delta_pct,
                },
            )
        )

    if totals.watch_time_seconds is not None:
        recs.append(
            AnalyticsRecommendation(
                id="rec-watch-time",
                category="engagement",
                title="Optimize retention from watch-time signals",
                rationale=(
                    f"Collected {totals.watch_time_seconds}s of total watch time in {time_range}; "
                    "review top-performing videos to replicate pacing."
                ),
                priority="medium",
                data_points={"watch_time_seconds": totals.watch_time_seconds},
            )
        )

    return recs


def _load_workspace_snapshots(db: Session, *, workspace_id: uuid.UUID) -> list[PostMetricSnapshot]:
    return list(
        db.scalars(
            select(PostMetricSnapshot)
            .where(PostMetricSnapshot.workspace_id == workspace_id)
            .order_by(PostMetricSnapshot.collected_at.asc())
        ).all()
    )


def _count_published_posts(db: Session, *, workspace_id: uuid.UUID) -> int:
    posts = db.scalars(
        select(SocialPost.id).where(
            SocialPost.workspace_id == workspace_id,
            SocialPost.status == "published",
        )
    ).all()
    return len(posts)


def get_analytics_overview(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    time_range: TimeRange = "30d",
) -> AnalyticsOverviewResponse:
    now = datetime.now(UTC)
    current_start, prev_start, prev_end = _time_window_bounds(time_range, now=now)
    all_snapshots = _load_workspace_snapshots(db, workspace_id=workspace_id)

    current_snaps = _latest_snapshots_in_window(all_snapshots, start=current_start, end=None)
    previous_snaps = (
        _latest_snapshots_in_window(all_snapshots, start=prev_start, end=prev_end)
        if prev_start is not None
        else []
    )

    totals = _aggregate_totals(current_snaps)
    previous_totals = _aggregate_totals(previous_snaps) if previous_snaps else None
    comparison = _compute_comparison(totals, previous_totals)
    platforms = _build_platform_items(current_snaps, previous_snaps)
    topics = _build_topic_performance(current_snaps)
    best_videos = _build_content_items(db, snapshots=current_snaps, limit=10)
    recommendations = _build_recommendations(
        time_range=time_range,
        totals=totals,
        comparison=comparison,
        platforms=platforms,
        topics=topics,
    )

    return AnalyticsOverviewResponse(
        time_range=time_range,
        has_data=len(current_snaps) > 0,
        published_posts_count=_count_published_posts(db, workspace_id=workspace_id),
        tracked_posts_count=len(current_snaps),
        totals=totals,
        previous_period=previous_totals,
        comparison=comparison,
        top_topics=topics,
        best_videos=best_videos,
        recommendations=recommendations,
    )


def get_analytics_platforms(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    time_range: TimeRange = "30d",
) -> AnalyticsPlatformsResponse:
    now = datetime.now(UTC)
    current_start, prev_start, prev_end = _time_window_bounds(time_range, now=now)
    all_snapshots = _load_workspace_snapshots(db, workspace_id=workspace_id)

    current_snaps = _latest_snapshots_in_window(all_snapshots, start=current_start, end=None)
    previous_snaps = (
        _latest_snapshots_in_window(all_snapshots, start=prev_start, end=prev_end)
        if prev_start is not None
        else []
    )
    platforms = _build_platform_items(current_snaps, previous_snaps)
    return AnalyticsPlatformsResponse(
        time_range=time_range,
        has_data=len(current_snaps) > 0,
        platforms=platforms,
    )


def get_analytics_content(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    time_range: TimeRange = "30d",
    limit: int = 20,
) -> AnalyticsContentResponse:
    now = datetime.now(UTC)
    current_start, _, _ = _time_window_bounds(time_range, now=now)
    all_snapshots = _load_workspace_snapshots(db, workspace_id=workspace_id)
    current_snaps = _latest_snapshots_in_window(all_snapshots, start=current_start, end=None)
    items = _build_content_items(db, snapshots=current_snaps, limit=limit)
    return AnalyticsContentResponse(
        time_range=time_range,
        has_data=len(items) > 0,
        items=items,
    )


def get_analytics_trends(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    time_range: TimeRange = "30d",
) -> AnalyticsTrendsResponse:
    now = datetime.now(UTC)
    current_start, prev_start, prev_end = _time_window_bounds(time_range, now=now)
    all_snapshots = _load_workspace_snapshots(db, workspace_id=workspace_id)

    window_snaps = [
        s
        for s in all_snapshots
        if current_start is None or _ensure_utc(s.collected_at) >= current_start
    ]
    by_day: dict[str, dict[uuid.UUID, PostMetricSnapshot]] = defaultdict(dict)
    for snap in window_snaps:
        ts = _ensure_utc(snap.collected_at)
        day_key = ts.date().isoformat()
        existing = by_day[day_key].get(snap.social_post_id)
        if existing is None or ts > _ensure_utc(existing.collected_at):
            by_day[day_key][snap.social_post_id] = snap

    points: list[TrendPointItem] = []
    for day_key in sorted(by_day.keys()):
        day_snaps = list(by_day[day_key].values())
        totals = _aggregate_totals(day_snaps)
        points.append(
            TrendPointItem(
                date=day_key,
                posts_count=len(day_snaps),
                views=totals.views,
                likes=totals.likes,
                comments=totals.comments,
                shares=totals.shares,
                watch_time_seconds=totals.watch_time_seconds,
                engagement_rate=totals.engagement_rate,
                unavailable_metrics=totals.unavailable_metrics,
            )
        )

    current_snaps = _latest_snapshots_in_window(all_snapshots, start=current_start, end=None)
    previous_snaps = (
        _latest_snapshots_in_window(all_snapshots, start=prev_start, end=prev_end)
        if prev_start is not None
        else []
    )
    totals = _aggregate_totals(current_snaps)
    previous_totals = _aggregate_totals(previous_snaps) if previous_snaps else None
    comparison = _compute_comparison(totals, previous_totals)
    platforms = _build_platform_items(current_snaps, previous_snaps)
    topics = _build_topic_performance(current_snaps)
    recommendations = _build_recommendations(
        time_range=time_range,
        totals=totals,
        comparison=comparison,
        platforms=platforms,
        topics=topics,
    )

    return AnalyticsTrendsResponse(
        time_range=time_range,
        has_data=len(points) > 0,
        points=points,
        topics=topics,
        recommendations=recommendations,
    )
