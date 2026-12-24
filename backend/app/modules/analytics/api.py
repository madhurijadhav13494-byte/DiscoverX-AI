from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.analytics.ingest import (
    IngestPlatformMetricsResponse,
    ingest_platform_metrics,
)
from app.modules.analytics.schemas import (
    AnalyticsContentResponse,
    AnalyticsOverviewResponse,
    AnalyticsPlatformsResponse,
    AnalyticsTrendsResponse,
    CollectMetricsRequest,
    CollectMetricsResponse,
    TimeRange,
)
from app.modules.analytics.service import (
    collect_workspace_metrics,
    get_analytics_content,
    get_analytics_overview,
    get_analytics_platforms,
    get_analytics_trends,
)
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.post("/collect", response_model=CollectMetricsResponse)
def collect_metrics_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[CollectMetricsRequest | None, Body()] = None,
) -> CollectMetricsResponse:
    """Collect and persist metrics from connected platforms for published posts."""
    return collect_workspace_metrics(
        db,
        workspace_id=context.workspace_id,
        payload=payload,
    )


@router.post("/ingest", response_model=IngestPlatformMetricsResponse)
def ingest_platform_metrics_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[CollectMetricsRequest | None, Body()] = None,
) -> IngestPlatformMetricsResponse:
    """Ingest metrics from connected platform APIs into platform_metrics."""
    return ingest_platform_metrics(
        db,
        workspace_id=context.workspace_id,
        post_id=payload.post_id if payload is not None else None,
    )


@router.get("/overview", response_model=AnalyticsOverviewResponse)
def analytics_overview_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    time_range: Annotated[TimeRange, Query()] = "30d",
) -> AnalyticsOverviewResponse:
    """Return analytics overview, historical comparison, top topics, and best performers."""
    return get_analytics_overview(
        db,
        workspace_id=context.workspace_id,
        time_range=time_range,
    )


@router.get("/platforms", response_model=AnalyticsPlatformsResponse)
def analytics_platforms_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    time_range: Annotated[TimeRange, Query()] = "30d",
) -> AnalyticsPlatformsResponse:
    """Return per-platform performance breakdown with historical comparison."""
    return get_analytics_platforms(
        db,
        workspace_id=context.workspace_id,
        time_range=time_range,
    )


@router.get("/content", response_model=AnalyticsContentResponse)
def analytics_content_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    time_range: Annotated[TimeRange, Query()] = "30d",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AnalyticsContentResponse:
    """Return best-performing published videos ranked by real metrics."""
    return get_analytics_content(
        db,
        workspace_id=context.workspace_id,
        time_range=time_range,
        limit=limit,
    )


@router.get("/trends", response_model=AnalyticsTrendsResponse)
def analytics_trends_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    time_range: Annotated[TimeRange, Query()] = "30d",
) -> AnalyticsTrendsResponse:
    """Return time-series trends, topic performance, and real-data recommendations."""
    return get_analytics_trends(
        db,
        workspace_id=context.workspace_id,
        time_range=time_range,
    )
