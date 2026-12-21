"use client";

import { useCallback, useEffect, useState } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

type TimeRange = "7d" | "30d" | "90d" | "all";

interface MetricTotals {
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  watch_time_seconds: number | null;
  engagement_rate: number | null;
  unavailable_metrics: string[];
}

interface MetricComparison {
  views_delta: number | null;
  views_delta_pct: number | null;
  likes_delta: number | null;
  likes_delta_pct: number | null;
  comments_delta: number | null;
  comments_delta_pct: number | null;
  shares_delta: number | null;
  shares_delta_pct: number | null;
  watch_time_seconds_delta: number | null;
  watch_time_seconds_delta_pct: number | null;
  engagement_rate_delta: number | null;
}

interface TopicPerformanceItem {
  topic: string;
  posts_count: number;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  watch_time_seconds: number | null;
  engagement_rate: number | null;
  unavailable_metrics: string[];
}

interface ContentPerformanceItem {
  social_post_id: string;
  video_job_id: string;
  title: string;
  topic: string | null;
  platform: string;
  published_at: string | null;
  collected_at: string;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  watch_time_seconds: number | null;
  engagement_rate: number | null;
  unavailable_metrics: string[];
}

interface AnalyticsRecommendation {
  id: string;
  category: "platform" | "topic" | "engagement" | "trend";
  title: string;
  rationale: string;
  priority: "high" | "medium" | "low";
  data_points: Record<string, unknown>;
}

interface OverviewResponse {
  time_range: TimeRange;
  has_data: boolean;
  published_posts_count: number;
  tracked_posts_count: number;
  totals: MetricTotals;
  previous_period: MetricTotals | null;
  comparison: MetricComparison | null;
  top_topics: TopicPerformanceItem[];
  best_videos: ContentPerformanceItem[];
  recommendations: AnalyticsRecommendation[];
}

interface PlatformPerformanceItem {
  platform: string;
  official_api_name: string;
  posts_count: number;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  watch_time_seconds: number | null;
  engagement_rate: number | null;
  unavailable_metrics: string[];
  previous_views: number | null;
  views_delta_pct: number | null;
}

interface PlatformsResponse {
  time_range: TimeRange;
  has_data: boolean;
  platforms: PlatformPerformanceItem[];
}

interface ContentResponse {
  time_range: TimeRange;
  has_data: boolean;
  items: ContentPerformanceItem[];
}

interface TrendPointItem {
  date: string;
  posts_count: number;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  watch_time_seconds: number | null;
  engagement_rate: number | null;
  unavailable_metrics: string[];
}

interface TrendsResponse {
  time_range: TimeRange;
  has_data: boolean;
  points: TrendPointItem[];
  topics: TopicPerformanceItem[];
  recommendations: AnalyticsRecommendation[];
}

const TIME_RANGES: readonly { value: TimeRange; label: string }[] = [
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
  { value: "90d", label: "Last 90 days" },
  { value: "all", label: "All time" },
];

function formatMetric(value: number | null | undefined, suffix = ""): string {
  if (value === null || value === undefined) {
    return "Unavailable";
  }
  return `${value}${suffix}`;
}

function formatDelta(delta: number | null | undefined, pct: number | null | undefined): string {
  if (delta === null || delta === undefined) {
    return "No prior period data";
  }
  const sign = delta > 0 ? "+" : "";
  if (pct !== null && pct !== undefined) {
    return `${sign}${delta} (${sign}${pct}%) vs prior period`;
  }
  return `${sign}${delta} vs prior period`;
}

export function AnalyticsDashboard() {
  const [token, setToken] = useState<string | null>(null);
  const [timeRange, setTimeRange] = useState<TimeRange>("30d");
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [platforms, setPlatforms] = useState<PlatformsResponse | null>(null);
  const [content, setContent] = useState<ContentResponse | null>(null);
  const [trends, setTrends] = useState<TrendsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [collecting, setCollecting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      setToken(window.localStorage.getItem(TOKEN_STORAGE_KEY));
    }
  }, []);

  const loadAnalytics = useCallback(async () => {
    if (!token) {
      setOverview(null);
      setPlatforms(null);
      setContent(null);
      setTrends(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const qs = `?time_range=${encodeURIComponent(timeRange)}`;
      const [ovRes, plRes, coRes, trRes] = await Promise.all([
        fetch(`/api/v1/analytics/overview${qs}`, { headers }),
        fetch(`/api/v1/analytics/platforms${qs}`, { headers }),
        fetch(`/api/v1/analytics/content${qs}`, { headers }),
        fetch(`/api/v1/analytics/trends${qs}`, { headers }),
      ]);
      if (!ovRes.ok || !plRes.ok || !coRes.ok || !trRes.ok) {
        throw new Error("Failed to load analytics data");
      }
      const [ovJson, plJson, coJson, trJson] = await Promise.all([
        ovRes.json() as Promise<OverviewResponse>,
        plRes.json() as Promise<PlatformsResponse>,
        coRes.json() as Promise<ContentResponse>,
        trRes.json() as Promise<TrendsResponse>,
      ]);
      setOverview(ovJson);
      setPlatforms(plJson);
      setContent(coJson);
      setTrends(trJson);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analytics");
    } finally {
      setLoading(false);
    }
  }, [token, timeRange]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics]);

  const handleCollectMetrics = async () => {
    if (!token) return;
    setCollecting(true);
    setError(null);
    setMessage(null);
    try {
      const res = await fetch("/api/v1/analytics/collect", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({}),
      });
      if (!res.ok) {
        throw new Error("Failed to collect platform metrics");
      }
      const data = (await res.json()) as { collected_count: number };
      setMessage(`Collected ${data.collected_count} metric snapshot(s) from connected platforms.`);
      await loadAnalytics();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Metrics collection failed");
    } finally {
      setCollecting(false);
    }
  };

  if (!token) {
    return (
      <div data-testid="analytics-dashboard">
        <p data-testid="analytics-auth-notice" style={{ color: theme.colors.textMuted }}>
          Sign in from Settings to view workspace analytics and collect platform metrics.
        </p>
      </div>
    );
  }

  return (
    <div
      data-testid="analytics-dashboard"
      style={{ display: "flex", flexDirection: "column", gap: "24px" }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "12px",
        }}
      >
        <div
          role="group"
          aria-label="Analytics time range"
          style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}
        >
          {TIME_RANGES.map((range) => {
            const active = timeRange === range.value;
            return (
              <button
                key={range.value}
                type="button"
                data-testid={`analytics-range-${range.value}`}
                aria-pressed={active}
                onClick={() => setTimeRange(range.value)}
                style={{
                  padding: "6px 12px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${active ? theme.colors.accent : theme.colors.border}`,
                  backgroundColor: active ? theme.colors.accent : theme.colors.surface,
                  color: active ? "#FFFFFF" : theme.colors.text,
                  fontSize: "0.85rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {range.label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          data-testid="collect-metrics-button"
          onClick={() => void handleCollectMetrics()}
          disabled={collecting}
          style={{
            padding: "8px 14px",
            borderRadius: theme.radii.sm,
            border: "none",
            backgroundColor: theme.colors.primary,
            color: "#FFFFFF",
            fontSize: "0.85rem",
            fontWeight: 600,
            cursor: collecting ? "not-allowed" : "pointer",
          }}
        >
          {collecting ? "Collecting..." : "Collect Metrics"}
        </button>
      </div>

      {message ? (
        <p data-testid="analytics-message" style={{ margin: 0, color: theme.colors.accent }}>
          {message}
        </p>
      ) : null}
      {error ? (
        <p data-testid="analytics-error" style={{ margin: 0, color: "#B91C1C" }}>
          {error}
        </p>
      ) : null}
      {loading && !overview ? (
        <p style={{ margin: 0, color: theme.colors.textMuted }}>Loading analytics...</p>
      ) : null}

      {overview && !overview.has_data ? (
        <div
          data-testid="analytics-empty-state"
          style={{
            padding: "20px",
            borderRadius: theme.radii.sm,
            border: `1px dashed ${theme.colors.border}`,
            backgroundColor: theme.colors.surfaceMuted,
          }}
        >
          <h2 style={{ margin: "0 0 8px 0", fontSize: "1.05rem" }}>No collected metrics yet</h2>
          <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.9rem" }}>
            Published posts: {overview.published_posts_count}. Connect a social account, publish
            content, and run Collect Metrics to populate real analytics.
          </p>
        </div>
      ) : null}

      {overview && overview.has_data ? (
        <>
          <section data-testid="analytics-overview-cards">
            <h2 style={{ margin: "0 0 12px 0", fontSize: "1.1rem" }}>Performance Overview</h2>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))",
                gap: "12px",
              }}
            >
              {[
                {
                  id: "views",
                  label: "Views",
                  value: formatMetric(overview.totals.views),
                  delta: formatDelta(
                    overview.comparison?.views_delta,
                    overview.comparison?.views_delta_pct,
                  ),
                },
                {
                  id: "likes",
                  label: "Likes",
                  value: formatMetric(overview.totals.likes),
                  delta: formatDelta(
                    overview.comparison?.likes_delta,
                    overview.comparison?.likes_delta_pct,
                  ),
                },
                {
                  id: "comments",
                  label: "Comments",
                  value: formatMetric(overview.totals.comments),
                  delta: formatDelta(
                    overview.comparison?.comments_delta,
                    overview.comparison?.comments_delta_pct,
                  ),
                },
                {
                  id: "shares",
                  label: "Shares",
                  value: formatMetric(overview.totals.shares),
                  delta: formatDelta(
                    overview.comparison?.shares_delta,
                    overview.comparison?.shares_delta_pct,
                  ),
                },
                {
                  id: "watch-time",
                  label: "Watch Time",
                  value: formatMetric(overview.totals.watch_time_seconds, "s"),
                  delta: formatDelta(
                    overview.comparison?.watch_time_seconds_delta,
                    overview.comparison?.watch_time_seconds_delta_pct,
                  ),
                },
                {
                  id: "engagement-rate",
                  label: "Engagement Rate",
                  value: formatMetric(overview.totals.engagement_rate, "%"),
                  delta:
                    overview.comparison?.engagement_rate_delta !== null &&
                    overview.comparison?.engagement_rate_delta !== undefined
                      ? `${overview.comparison.engagement_rate_delta > 0 ? "+" : ""}${overview.comparison.engagement_rate_delta}% vs prior`
                      : "No prior period data",
                },
              ].map((card) => (
                <div
                  key={card.id}
                  data-testid={`overview-card-${card.id}`}
                  style={{
                    padding: "14px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: theme.colors.surfaceMuted,
                  }}
                >
                  <div style={{ fontSize: "0.78rem", color: theme.colors.textMuted }}>
                    {card.label}
                  </div>
                  <div
                    data-testid={`overview-${card.id}`}
                    style={{ fontSize: "1.3rem", fontWeight: 700, marginTop: "4px" }}
                  >
                    {card.value}
                  </div>
                  <div
                    data-testid={`overview-${card.id}-delta`}
                    style={{ fontSize: "0.75rem", color: theme.colors.textMuted, marginTop: "4px" }}
                  >
                    {card.delta}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section data-testid="analytics-platforms-section">
            <h2 style={{ margin: "0 0 12px 0", fontSize: "1.1rem" }}>Platform Performance</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
              {(platforms?.platforms ?? []).map((plat) => (
                <div
                  key={plat.platform}
                  data-testid={`platform-row-${plat.platform}`}
                  style={{
                    padding: "14px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    display: "flex",
                    flexWrap: "wrap",
                    justifyContent: "space-between",
                    gap: "12px",
                  }}
                >
                  <div>
                    <strong style={{ textTransform: "capitalize" }}>{plat.platform}</strong>
                    <div style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
                      {plat.official_api_name} · {plat.posts_count} post(s)
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: "16px", flexWrap: "wrap", fontSize: "0.85rem" }}>
                    <span>Views: {formatMetric(plat.views)}</span>
                    <span>Likes: {formatMetric(plat.likes)}</span>
                    <span>Comments: {formatMetric(plat.comments)}</span>
                    <span>Shares: {formatMetric(plat.shares)}</span>
                    <span data-testid={`platform-watch-time-${plat.platform}`}>
                      Watch Time: {formatMetric(plat.watch_time_seconds, "s")}
                    </span>
                    <span>Engagement: {formatMetric(plat.engagement_rate, "%")}</span>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section data-testid="analytics-topics-section">
            <h2 style={{ margin: "0 0 12px 0", fontSize: "1.1rem" }}>Topic Performance</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
              {(overview.top_topics ?? []).map((topicItem, idx) => (
                <div
                  key={topicItem.topic}
                  data-testid={`topic-row-${idx}`}
                  style={{
                    padding: "12px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    display: "flex",
                    justifyContent: "space-between",
                    flexWrap: "wrap",
                    gap: "8px",
                    fontSize: "0.88rem",
                  }}
                >
                  <strong>{topicItem.topic}</strong>
                  <span>
                    {topicItem.posts_count} post(s) · Views: {formatMetric(topicItem.views)} ·
                    Engagement: {formatMetric(topicItem.engagement_rate, "%")}
                  </span>
                </div>
              ))}
            </div>
          </section>

          <section data-testid="analytics-content-section">
            <h2 style={{ margin: "0 0 12px 0", fontSize: "1.1rem" }}>Best-Performing Videos</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
              {(content?.items ?? []).map((item) => (
                <div
                  key={item.social_post_id}
                  data-testid={`content-row-${item.social_post_id}`}
                  style={{
                    padding: "12px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    display: "flex",
                    justifyContent: "space-between",
                    flexWrap: "wrap",
                    gap: "8px",
                    fontSize: "0.88rem",
                  }}
                >
                  <div>
                    <strong>{item.title}</strong>
                    <div style={{ fontSize: "0.78rem", color: theme.colors.textMuted }}>
                      {item.platform} · Topic: {item.topic ?? "Uncategorized"}
                    </div>
                  </div>
                  <div>
                    Views: {formatMetric(item.views)} · Likes: {formatMetric(item.likes)} ·
                    Watch Time: {formatMetric(item.watch_time_seconds, "s")} · Engagement:{" "}
                    {formatMetric(item.engagement_rate, "%")}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section data-testid="analytics-trends-section">
            <h2 style={{ margin: "0 0 12px 0", fontSize: "1.1rem" }}>Historical Trends</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
              {(trends?.points ?? []).map((pt) => (
                <div
                  key={pt.date}
                  data-testid={`trend-point-${pt.date}`}
                  style={{
                    padding: "10px 12px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    display: "flex",
                    justifyContent: "space-between",
                    flexWrap: "wrap",
                    fontSize: "0.85rem",
                  }}
                >
                  <strong>{pt.date}</strong>
                  <span>
                    Posts: {pt.posts_count} · Views: {formatMetric(pt.views)} · Likes:{" "}
                    {formatMetric(pt.likes)} · Engagement: {formatMetric(pt.engagement_rate, "%")}
                  </span>
                </div>
              ))}
            </div>
          </section>

          <section data-testid="analytics-recommendations-section">
            <h2 style={{ margin: "0 0 12px 0", fontSize: "1.1rem" }}>Content Recommendations</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
              {(overview.recommendations ?? []).map((rec) => (
                <div
                  key={rec.id}
                  data-testid={`recommendation-card-${rec.id}`}
                  style={{
                    padding: "14px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: theme.colors.surfaceMuted,
                  }}
                >
                  <div style={{ fontWeight: 700, fontSize: "0.95rem" }}>{rec.title}</div>
                  <p style={{ margin: "4px 0 0 0", fontSize: "0.85rem", color: theme.colors.textMuted }}>
                    {rec.rationale}
                  </p>
                </div>
              ))}
            </div>
          </section>
        </>
      ) : null}
    </div>
  );
}
