from __future__ import annotations

from app.modules.analytics.api import (
    analytics_content_endpoint,
    analytics_overview_endpoint,
    analytics_platforms_endpoint,
    analytics_trends_endpoint,
    collect_metrics_endpoint,
    ingest_platform_metrics_endpoint,
    router,
)

__all__ = [
    "router",
    "collect_metrics_endpoint",
    "ingest_platform_metrics_endpoint",
    "analytics_overview_endpoint",
    "analytics_platforms_endpoint",
    "analytics_content_endpoint",
    "analytics_trends_endpoint",
]
