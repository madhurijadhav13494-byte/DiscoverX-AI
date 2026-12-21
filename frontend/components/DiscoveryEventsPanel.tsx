"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

export const DISCOVERY_CATEGORIES = [
  "AI",
  "Machine Learning",
  "Generative AI",
  "Agentic AI",
  "LLMs",
  "Developer Tools",
  "Open Source",
  "Data Engineering",
  "Cloud",
  "Cybersecurity",
  "Research",
  "Technology Startups",
] as const;

export interface EventAttributionItem {
  id: string;
  article_id: string;
  source_id: string;
  source_url: string;
  publisher: string;
  published_at: string | null;
  source_identity: string;
  verification_status: string;
  match_type: string;
  match_score: number;
}

export interface DiscoveryEventItem {
  id: string;
  title: string;
  summary: string;
  categories: string[];
  entities: string[];
  earliest_published_at: string | null;
  latest_published_at: string | null;
  source_count: number;
  article_count: number;
  attributions: EventAttributionItem[];
}

export interface DiscoveryCardItem extends DiscoveryEventItem {
  primary_category: string;
  importance_score: number;
  trending_score: number;
  content_opportunity_score: number;
  score_breakdown: Record<
    string,
    {
      factors?: Record<string, number>;
      total?: number;
      explanation?: string;
    }
  >;
  classified_at: string | null;
  source_url: string | null;
  publisher: string | null;
  published_at: string | null;
  source_identity: string | null;
  verification_status: string | null;
  user_interaction?: "saved" | "dismissed" | null;
  recommendation_score?: number | null;
  recommendation_reasons?: string[];
}

export interface SearchSuggestionItem {
  text: string;
  kind: "topic" | "entity" | "category" | "discovery";
  discovery_id: string | null;
}

export interface DiscoveryFeedResponse {
  items: DiscoveryCardItem[];
  next_cursor: string | null;
  has_more: boolean;
  total_count: number;
}

export interface DiscoveryEventHistoryItem {
  id: string;
  event_type: string;
  actor: string;
  summary: string;
  metadata_json: Record<string, unknown>;
  occurred_at: string;
}

export interface AgentRunItem {
  id: string;
  agent_name: string;
  status: string;
  model_name: string;
  tools_used: string[];
  steps_taken: number;
  max_steps: number;
  input_tokens: number;
  output_tokens: number;
  duration_ms: number;
  estimated_cost_usd: number;
}

export interface DiscoveryDetailData {
  discovery: DiscoveryCardItem;
  related_announcements: DiscoveryCardItem[];
  event_history: DiscoveryEventHistoryItem[];
  latest_agent_run: AgentRunItem | null;
}

export interface FollowedTopicItem {
  id: string;
  topic: string;
  created_at: string;
}

type SortMode = "latest" | "trending" | "important" | "recommended";

export function DiscoveryEventsList({ events }: { events: DiscoveryEventItem[] }) {
  return (
    <div style={{ display: "grid", gap: "10px" }} data-testid="discovery-events-list">
      {events.length === 0 ? (
        <p style={{ margin: 0, fontSize: "0.875rem", color: theme.colors.textMuted }}>
          No clustered discovery events yet.
        </p>
      ) : (
        events.map((ev) => (
          <div
            key={ev.id}
            data-testid={`discovery-event-${ev.id}`}
            style={{
              padding: "12px 14px",
              borderRadius: theme.radii.sm,
              border: `1px solid ${theme.colors.border}`,
              backgroundColor: theme.colors.surface,
              display: "grid",
              gap: "8px",
            }}
          >
            <div style={{ fontWeight: 600, color: theme.colors.primary }}>{ev.title}</div>
            {ev.summary && (
              <p style={{ margin: 0, fontSize: "0.85rem", color: theme.colors.text }}>
                {ev.summary}
              </p>
            )}
            <div style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
              Categories: {ev.categories.join(", ") || "Uncategorized"}
              {ev.entities.length > 0 ? ` · Entities: ${ev.entities.join(", ")}` : ""}
              {ev.earliest_published_at
                ? ` · Earliest published: ${ev.earliest_published_at}`
                : " · Publication date: Not provided by source"}
            </div>
            <div style={{ display: "grid", gap: "4px" }}>
              <div style={{ fontSize: "0.78rem", fontWeight: 600, color: theme.colors.textMuted }}>
                Attributed Sources ({ev.attributions.length})
              </div>
              {ev.attributions.map((attr) => (
                <div
                  key={attr.id}
                  data-testid={`event-attribution-${attr.id}`}
                  style={{
                    fontSize: "0.8rem",
                    color: theme.colors.text,
                    padding: "4px 8px",
                    borderRadius: theme.radii.sm,
                    backgroundColor: theme.colors.surfaceMuted,
                  }}
                >
                  <strong>{attr.publisher}</strong> ({attr.source_identity} ·{" "}
                  {attr.verification_status}) · {attr.source_url}
                  {attr.published_at ? ` · ${attr.published_at}` : ""}
                </div>
              ))}
            </div>
          </div>
        ))
      )}
    </div>
  );
}

export function DiscoveryEventsPanel() {
  const [token, setToken] = useState<string | null>(null);
  const [items, setItems] = useState<DiscoveryCardItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);

  const [sort, setSort] = useState<SortMode>("latest");
  const [category, setCategory] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [minImportance, setMinImportance] = useState("");
  const [followedOnly, setFollowedOnly] = useState(false);
  const [savedOnly, setSavedOnly] = useState(false);
  const [topicInput, setTopicInput] = useState("");
  const [followedTopics, setFollowedTopics] = useState<FollowedTopicItem[]>([]);

  const [searchInput, setSearchInput] = useState("");
  const [activeSearchQuery, setActiveSearchQuery] = useState("");
  const [suggestions, setSuggestions] = useState<SearchSuggestionItem[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);

  const [detail, setDetail] = useState<DiscoveryDetailData | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const buildFeedUrl = useCallback(
    (cursorValue?: string | null) => {
      const params = new URLSearchParams();
      params.set("limit", "10");
      if (cursorValue) params.set("cursor", cursorValue);
      if (category) params.set("category", category);

      if (activeSearchQuery.trim()) {
        params.set("q", activeSearchQuery.trim());
        return `/api/v1/search?${params.toString()}`;
      }

      const endpoint =
        sort === "latest"
          ? "/api/v1/discoveries/latest"
          : sort === "trending"
            ? "/api/v1/discoveries/trending"
            : sort === "important"
              ? "/api/v1/discoveries/important"
              : "/api/v1/discoveries/recommended";

      if (sourceFilter.trim()) params.set("source", sourceFilter.trim());
      if (dateFrom) params.set("date_from", new Date(dateFrom).toISOString());
      if (dateTo) params.set("date_to", new Date(dateTo).toISOString());
      if (minImportance) params.set("min_importance", minImportance);
      if (followedOnly) params.set("followed_only", "true");
      if (savedOnly) params.set("saved_only", "true");
      return `${endpoint}?${params.toString()}`;
    },
    [
      sort,
      category,
      sourceFilter,
      dateFrom,
      dateTo,
      minImportance,
      followedOnly,
      savedOnly,
      activeSearchQuery,
    ]
  );

  const loadFeed = useCallback(
    async (authToken: string, cursorValue?: string | null, append = false) => {
      setLoading(true);
      setErrorMessage(null);
      try {
        const res = await fetch(buildFeedUrl(cursorValue), {
          headers: { Authorization: `Bearer ${authToken}` },
          cache: "no-store",
        });
        if (!res.ok) {
          setErrorMessage("Failed to load discoveries feed");
          return;
        }
        const data = (await res.json()) as DiscoveryFeedResponse;
        setItems((prev) => (append ? [...prev, ...data.items] : data.items));
        setNextCursor(data.next_cursor);
        setHasMore(data.has_more);
        setTotalCount(data.total_count);
      } catch {
        setErrorMessage("Backend API is unreachable");
      } finally {
        setLoading(false);
      }
    },
    [buildFeedUrl]
  );

  const loadFollowedTopics = useCallback(async (authToken: string) => {
    try {
      const res = await fetch("/api/v1/discoveries/topics/followed", {
        headers: { Authorization: `Bearer ${authToken}` },
        cache: "no-store",
      });
      if (res.ok) {
        const data = (await res.json()) as FollowedTopicItem[];
        setFollowedTopics(data);
      }
    } catch {
      // ignore non-critical topic fetch errors
    }
  }, []);

  const openDetail = useCallback(async (authToken: string, discoveryId: string) => {
    setDetailLoading(true);
    setErrorMessage(null);
    try {
      const res = await fetch(`/api/v1/discoveries/${discoveryId}`, {
        headers: { Authorization: `Bearer ${authToken}` },
        cache: "no-store",
      });
      if (!res.ok) {
        setErrorMessage("Failed to load discovery detail");
        return;
      }
      const data = (await res.json()) as DiscoveryDetailData;
      setDetail(data);
    } catch {
      setErrorMessage("Backend API is unreachable");
    } finally {
      setDetailLoading(false);
    }
  }, []);

  const runAgentAnalyze = useCallback(
    async (authToken: string, discoveryId: string) => {
      setDetailLoading(true);
      setErrorMessage(null);
      try {
        const res = await fetch(`/api/v1/discoveries/${discoveryId}/analyze`, {
          method: "POST",
          headers: { Authorization: `Bearer ${authToken}` },
        });
        if (!res.ok) {
          setErrorMessage("Failed to run Discovery Agent");
          return;
        }
        const data = (await res.json()) as DiscoveryDetailData;
        setDetail(data);
        void loadFeed(authToken);
      } catch {
        setErrorMessage("Backend API is unreachable");
      } finally {
        setDetailLoading(false);
      }
    },
    [loadFeed]
  );

  const handleFollowTopic = async () => {
    if (!token || !topicInput.trim()) return;
    const res = await fetch("/api/v1/discoveries/topics/followed", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ topic: topicInput.trim() }),
    });
    if (res.ok) {
      setTopicInput("");
      await loadFollowedTopics(token);
      if (followedOnly) {
        await loadFeed(token);
      }
    }
  };

  const handleUnfollowTopic = async (topic: string) => {
    if (!token) return;
    const res = await fetch(
      `/api/v1/discoveries/topics/followed/${encodeURIComponent(topic)}`,
      {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      }
    );
    if (res.ok) {
      await loadFollowedTopics(token);
      if (followedOnly) {
        await loadFeed(token);
      }
    }
  };

  const handleSearchInputChange = async (value: string) => {
    setSearchInput(value);
    if (!token || !value.trim()) {
      setSuggestions([]);
      setShowSuggestions(false);
      if (!value.trim() && activeSearchQuery) {
        setActiveSearchQuery("");
      }
      return;
    }
    try {
      const res = await fetch(
        `/api/v1/search/suggestions?q=${encodeURIComponent(value.trim())}&limit=6`,
        {
          headers: { Authorization: `Bearer ${token}` },
          cache: "no-store",
        }
      );
      if (res.ok) {
        const data = (await res.json()) as { suggestions: SearchSuggestionItem[] };
        setSuggestions(data.suggestions);
        setShowSuggestions(data.suggestions.length > 0);
      }
    } catch {
      // ignore suggestion fetch errors
    }
  };

  const handleExecuteSearch = (queryText?: string) => {
    const nextQuery = (queryText ?? searchInput).trim();
    setSearchInput(nextQuery);
    setActiveSearchQuery(nextQuery);
    setShowSuggestions(false);
  };

  const handleInteraction = async (
    discoveryId: string,
    action: "save" | "dismiss"
  ) => {
    if (!token) return;
    try {
      const res = await fetch(`/api/v1/discoveries/${discoveryId}/${action}`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        setErrorMessage(`Failed to ${action} discovery`);
        return;
      }
      if (action === "dismiss") {
        setItems((prev) => prev.filter((item) => item.id !== discoveryId));
        setTotalCount((prev) => Math.max(0, prev - 1));
      } else {
        setItems((prev) =>
          prev.map((item) =>
            item.id === discoveryId ? { ...item, user_interaction: "saved" } : item
          )
        );
      }
      if (sort === "recommended") {
        void loadFeed(token);
      }
    } catch {
      setErrorMessage("Backend API is unreachable");
    }
  };

  useEffect(() => {
    const saved =
      typeof window !== "undefined" ? window.localStorage.getItem(TOKEN_STORAGE_KEY) : null;
    if (saved) {
      setToken(saved);
      void loadFollowedTopics(saved);
    }
  }, [loadFollowedTopics]);

  useEffect(() => {
    if (token) {
      void loadFeed(token);
    }
  }, [token, loadFeed]);

  return (
    <div data-testid="discovery-events-panel" style={{ display: "grid", gap: "16px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "10px" }}>
        <h2
          style={{
            margin: 0,
            fontFamily: theme.typography.headingFont,
            fontSize: "1.25rem",
            color: theme.colors.primary,
          }}
        >
          Discovery Feed &amp; Scoring
        </h2>
        {token && (
          <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
            {(["latest", "trending", "important", "recommended"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                data-testid={`discover-sort-${mode}`}
                onClick={() => setSort(mode)}
                style={{
                  padding: "6px 12px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor:
                    sort === mode ? theme.colors.primary : theme.colors.surfaceMuted,
                  color: sort === mode ? theme.colors.surface : theme.colors.primary,
                  fontSize: "0.825rem",
                  fontWeight: 600,
                  cursor: "pointer",
                  textTransform: "capitalize",
                }}
              >
                {mode}
              </button>
            ))}
            <button
              type="button"
              onClick={() => void loadFeed(token)}
              disabled={loading}
              style={{
                padding: "6px 12px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surfaceMuted,
                color: theme.colors.primary,
                fontSize: "0.825rem",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              {loading ? "Refreshing..." : "Refresh"}
            </button>
          </div>
        )}
      </div>

      {errorMessage && (
        <p style={{ margin: 0, color: "#991b1b", fontSize: "0.875rem" }}>{errorMessage}</p>
      )}

      {!token ? (
        <div
          data-testid="discover-auth-required"
          style={{
            padding: "16px",
            borderRadius: theme.radii.sm,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.surfaceMuted,
          }}
        >
          <p style={{ margin: 0, fontSize: "0.9rem", color: theme.colors.text }}>
            Sign in from{" "}
            <Link href="/settings" style={{ color: theme.colors.accent, fontWeight: 600 }}>
              Settings
            </Link>{" "}
            to browse, filter, and inspect scored discovery events.
          </p>
        </div>
      ) : detail ? (
        <div
          data-testid="discovery-detail-panel"
          style={{
            display: "grid",
            gap: "16px",
            padding: "16px",
            borderRadius: theme.radii.md,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.surface,
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
            <button
              type="button"
              data-testid="close-discovery-detail"
              onClick={() => setDetail(null)}
              style={{
                padding: "6px 12px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surfaceMuted,
                color: theme.colors.primary,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Back to feed
            </button>
            <button
              type="button"
              data-testid="analyze-discovery-btn"
              disabled={detailLoading}
              onClick={() => void runAgentAnalyze(token, detail.discovery.id)}
              style={{
                padding: "6px 12px",
                borderRadius: theme.radii.sm,
                border: "none",
                backgroundColor: theme.colors.primary,
                color: theme.colors.surface,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              {detailLoading ? "Running Agent..." : "Run Discovery Agent"}
            </button>
          </div>

          <div>
            <div style={{ fontSize: "0.8rem", fontWeight: 600, color: theme.colors.accent }}>
              {detail.discovery.primary_category} · Categories: {detail.discovery.categories.join(", ")}
            </div>
            <h3 style={{ margin: "4px 0 8px", color: theme.colors.primary }}>
              {detail.discovery.title}
            </h3>
            <p style={{ margin: 0, fontSize: "0.9rem", color: theme.colors.text }}>
              {detail.discovery.summary}
            </p>
            {detail.discovery.entities.length > 0 && (
              <div style={{ marginTop: "8px", fontSize: "0.82rem", color: theme.colors.textMuted }}>
                Entities: {detail.discovery.entities.join(", ")}
              </div>
            )}
          </div>

          <div
            data-testid="discovery-score-breakdowns"
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
              gap: "10px",
            }}
          >
            {(
              [
                ["Importance", detail.discovery.importance_score, detail.discovery.score_breakdown?.importance],
                ["Trending", detail.discovery.trending_score, detail.discovery.score_breakdown?.trending],
                [
                  "Content Opportunity",
                  detail.discovery.content_opportunity_score,
                  detail.discovery.score_breakdown?.content_opportunity,
                ],
              ] as const
            ).map(([label, score, bd]) => (
              <div
                key={label}
                style={{
                  padding: "10px",
                  borderRadius: theme.radii.sm,
                  backgroundColor: theme.colors.surfaceMuted,
                }}
              >
                <div style={{ fontSize: "0.8rem", fontWeight: 600, color: theme.colors.primary }}>
                  {label}: {(score * 100).toFixed(0)}%
                </div>
                {bd?.explanation && (
                  <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted, marginTop: "4px" }}>
                    {bd.explanation}
                  </div>
                )}
              </div>
            ))}
          </div>

          <div data-testid="discovery-detail-sources" style={{ display: "grid", gap: "6px" }}>
            <h4 style={{ margin: 0, fontSize: "0.95rem", color: theme.colors.primary }}>
              Original Source Links ({detail.discovery.attributions.length})
            </h4>
            {detail.discovery.attributions.map((attr) => (
              <div
                key={attr.id}
                style={{
                  padding: "8px 10px",
                  borderRadius: theme.radii.sm,
                  backgroundColor: theme.colors.surfaceMuted,
                  fontSize: "0.82rem",
                }}
              >
                <strong>{attr.publisher}</strong> ({attr.source_identity} ·{" "}
                {attr.verification_status} · {attr.match_type}) —{" "}
                <a
                  href={attr.source_url}
                  target="_blank"
                  rel="noreferrer"
                  style={{ color: theme.colors.accent }}
                >
                  {attr.source_url}
                </a>
                {attr.published_at ? ` · Published: ${attr.published_at}` : ""}
              </div>
            ))}
          </div>

          <div data-testid="discovery-related-announcements" style={{ display: "grid", gap: "6px" }}>
            <h4 style={{ margin: 0, fontSize: "0.95rem", color: theme.colors.primary }}>
              Related Announcements ({detail.related_announcements.length})
            </h4>
            {detail.related_announcements.length === 0 ? (
              <p style={{ margin: 0, fontSize: "0.82rem", color: theme.colors.textMuted }}>
                No related announcements yet.
              </p>
            ) : (
              detail.related_announcements.map((rel) => (
                <button
                  key={rel.id}
                  type="button"
                  onClick={() => void openDetail(token, rel.id)}
                  style={{
                    textAlign: "left",
                    padding: "8px 10px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: theme.colors.surface,
                    cursor: "pointer",
                  }}
                >
                  <div style={{ fontWeight: 600, fontSize: "0.85rem", color: theme.colors.primary }}>
                    {rel.title}
                  </div>
                  <div style={{ fontSize: "0.78rem", color: theme.colors.textMuted }}>
                    {rel.primary_category} · Importance {(rel.importance_score * 100).toFixed(0)}%
                  </div>
                </button>
              ))
            )}
          </div>

          <div data-testid="discovery-event-history" style={{ display: "grid", gap: "6px" }}>
            <h4 style={{ margin: 0, fontSize: "0.95rem", color: theme.colors.primary }}>
              Event History ({detail.event_history.length})
            </h4>
            {detail.event_history.map((h) => (
              <div
                key={h.id}
                style={{
                  padding: "6px 10px",
                  borderRadius: theme.radii.sm,
                  backgroundColor: theme.colors.surfaceMuted,
                  fontSize: "0.8rem",
                }}
              >
                <strong>{h.event_type}</strong> by {h.actor} — {h.summary} ({h.occurred_at})
              </div>
            ))}
          </div>

          {detail.latest_agent_run && (
            <div style={{ fontSize: "0.78rem", color: theme.colors.textMuted }}>
              Agent Run: {detail.latest_agent_run.model_name} · {detail.latest_agent_run.steps_taken}/
              {detail.latest_agent_run.max_steps} steps ·{" "}
              {detail.latest_agent_run.input_tokens + detail.latest_agent_run.output_tokens} tokens · $
              {detail.latest_agent_run.estimated_cost_usd.toFixed(6)}
            </div>
          )}
        </div>
      ) : (
        <>
          <div style={{ position: "relative", display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
            <input
              type="text"
              aria-label="Search discoveries"
              data-testid="discover-search-input"
              placeholder="Search discoveries, topics, or entities..."
              value={searchInput}
              onChange={(e) => void handleSearchInputChange(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  handleExecuteSearch();
                }
              }}
              style={{
                flex: "1 1 260px",
                padding: "8px 10px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
              }}
            />
            <button
              type="button"
              data-testid="discover-search-btn"
              onClick={() => handleExecuteSearch()}
              style={{
                padding: "8px 14px",
                borderRadius: theme.radii.sm,
                border: "none",
                backgroundColor: theme.colors.primary,
                color: theme.colors.surface,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Search
            </button>
            {activeSearchQuery && (
              <button
                type="button"
                data-testid="discover-search-clear"
                onClick={() => {
                  setSearchInput("");
                  setActiveSearchQuery("");
                  setSuggestions([]);
                  setShowSuggestions(false);
                }}
                style={{
                  padding: "8px 12px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surfaceMuted,
                  color: theme.colors.primary,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Clear
              </button>
            )}

            {showSuggestions && suggestions.length > 0 && (
              <div
                data-testid="discover-search-suggestions"
                style={{
                  position: "absolute",
                  top: "100%",
                  left: 0,
                  right: 0,
                  zIndex: 20,
                  marginTop: "4px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                  boxShadow: "0 4px 12px rgba(0, 0, 0, 0.08)",
                  display: "grid",
                }}
              >
                {suggestions.map((sug, idx) => (
                  <button
                    key={`${sug.kind}-${sug.text}-${idx}`}
                    type="button"
                    data-testid={`discover-suggestion-${idx}`}
                    onClick={() => handleExecuteSearch(sug.text)}
                    style={{
                      textAlign: "left",
                      padding: "8px 12px",
                      border: "none",
                      borderBottom: `1px solid ${theme.colors.border}`,
                      backgroundColor: "transparent",
                      cursor: "pointer",
                      display: "flex",
                      justifyContent: "space-between",
                      fontSize: "0.85rem",
                      color: theme.colors.text,
                    }}
                  >
                    <span>{sug.text}</span>
                    <span style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>
                      {sug.kind}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div
            data-testid="discover-filters"
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
              gap: "10px",
              padding: "12px",
              borderRadius: theme.radii.sm,
              border: `1px solid ${theme.colors.border}`,
              backgroundColor: theme.colors.surfaceMuted,
            }}
          >
            <select
              aria-label="Filter by category"
              data-testid="filter-category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              style={{ padding: "6px 8px", borderRadius: theme.radii.sm }}
            >
              <option value="">All categories</option>
              {DISCOVERY_CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>

            <input
              type="text"
              aria-label="Filter by source"
              data-testid="filter-source"
              placeholder="Source or publisher..."
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
              style={{ padding: "6px 8px", borderRadius: theme.radii.sm }}
            />

            <input
              type="date"
              aria-label="Date from"
              data-testid="filter-date-from"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              style={{ padding: "6px 8px", borderRadius: theme.radii.sm }}
            />

            <input
              type="date"
              aria-label="Date to"
              data-testid="filter-date-to"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              style={{ padding: "6px 8px", borderRadius: theme.radii.sm }}
            />

            <select
              aria-label="Minimum importance"
              data-testid="filter-importance"
              value={minImportance}
              onChange={(e) => setMinImportance(e.target.value)}
              style={{ padding: "6px 8px", borderRadius: theme.radii.sm }}
            >
              <option value="">Any importance</option>
              <option value="0.3">Importance &ge; 30%</option>
              <option value="0.5">Importance &ge; 50%</option>
              <option value="0.7">Importance &ge; 70%</option>
              <option value="0.8">Importance &ge; 80%</option>
            </select>

            <label
              style={{
                display: "flex",
                alignItems: "center",
                gap: "6px",
                fontSize: "0.85rem",
                color: theme.colors.text,
              }}
            >
              <input
                type="checkbox"
                data-testid="filter-followed-only"
                checked={followedOnly}
                onChange={(e) => setFollowedOnly(e.target.checked)}
              />
              Followed topics only
            </label>

            <label
              style={{
                display: "flex",
                alignItems: "center",
                gap: "6px",
                fontSize: "0.85rem",
                color: theme.colors.text,
              }}
            >
              <input
                type="checkbox"
                data-testid="filter-saved-only"
                checked={savedOnly}
                onChange={(e) => setSavedOnly(e.target.checked)}
              />
              Saved only
            </label>
          </div>

          <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
            <input
              type="text"
              data-testid="follow-topic-input"
              placeholder="Follow topic (e.g. Agentic AI, Kubernetes)"
              value={topicInput}
              onChange={(e) => setTopicInput(e.target.value)}
              style={{ padding: "6px 8px", borderRadius: theme.radii.sm, minWidth: "240px" }}
            />
            <button
              type="button"
              data-testid="follow-topic-btn"
              onClick={() => void handleFollowTopic()}
              style={{
                padding: "6px 12px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surface,
                color: theme.colors.primary,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Follow Topic
            </button>
            {followedTopics.map((ft) => (
              <button
                key={ft.id}
                type="button"
                onClick={() => void handleUnfollowTopic(ft.topic)}
                title="Click to unfollow"
                style={{
                  padding: "4px 10px",
                  borderRadius: "999px",
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surfaceMuted,
                  fontSize: "0.78rem",
                  cursor: "pointer",
                }}
              >
                {ft.topic} ×
              </button>
            ))}
          </div>

          <div style={{ fontSize: "0.82rem", color: theme.colors.textMuted }}>
            Showing {items.length} of {totalCount} discoveries
          </div>

          <div style={{ display: "grid", gap: "10px" }} data-testid="discovery-feed-list">
            {items.length === 0 ? (
              <p style={{ margin: 0, fontSize: "0.875rem", color: theme.colors.textMuted }}>
                No discoveries match the current filters.
              </p>
            ) : (
              items.map((card) => (
                <div
                  key={card.id}
                  data-testid={`discovery-card-${card.id}`}
                  style={{
                    padding: "14px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: theme.colors.surface,
                    display: "grid",
                    gap: "8px",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "12px", flexWrap: "wrap" }}>
                    <div>
                      <span
                        style={{
                          display: "inline-block",
                          padding: "2px 8px",
                          borderRadius: "999px",
                          backgroundColor: theme.colors.surfaceMuted,
                          fontSize: "0.75rem",
                          fontWeight: 600,
                          color: theme.colors.primary,
                          marginBottom: "4px",
                        }}
                      >
                        {card.primary_category}
                      </span>
                      <div style={{ fontWeight: 600, color: theme.colors.primary }}>
                        {card.title}
                      </div>
                    </div>
                    <div style={{ display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" }}>
                      <Link
                        href={`/research?discoveryId=${card.id}`}
                        data-testid={`research-discovery-${card.id}`}
                        style={{
                          padding: "6px 10px",
                          borderRadius: theme.radii.sm,
                          border: `1px solid ${theme.colors.border}`,
                          backgroundColor: theme.colors.surfaceMuted,
                          color: theme.colors.primary,
                          fontSize: "0.8rem",
                          fontWeight: 600,
                          textDecoration: "none",
                        }}
                      >
                        Research
                      </Link>
                      <button
                        type="button"
                        data-testid={`save-discovery-${card.id}`}
                        onClick={() => void handleInteraction(card.id, "save")}
                        style={{
                          padding: "6px 10px",
                          borderRadius: theme.radii.sm,
                          border: `1px solid ${theme.colors.border}`,
                          backgroundColor:
                            card.user_interaction === "saved"
                              ? theme.colors.primary
                              : theme.colors.surface,
                          color:
                            card.user_interaction === "saved"
                              ? theme.colors.surface
                              : theme.colors.primary,
                          fontSize: "0.8rem",
                          fontWeight: 600,
                          cursor: "pointer",
                        }}
                      >
                        {card.user_interaction === "saved" ? "Saved" : "Save"}
                      </button>
                      <button
                        type="button"
                        data-testid={`dismiss-discovery-${card.id}`}
                        onClick={() => void handleInteraction(card.id, "dismiss")}
                        style={{
                          padding: "6px 10px",
                          borderRadius: theme.radii.sm,
                          border: `1px solid ${theme.colors.border}`,
                          backgroundColor: theme.colors.surfaceMuted,
                          color: theme.colors.textMuted,
                          fontSize: "0.8rem",
                          fontWeight: 600,
                          cursor: "pointer",
                        }}
                      >
                        Dismiss
                      </button>
                      <button
                        type="button"
                        data-testid={`open-discovery-detail-${card.id}`}
                        onClick={() => void openDetail(token, card.id)}
                        style={{
                          padding: "6px 12px",
                          borderRadius: theme.radii.sm,
                          border: `1px solid ${theme.colors.border}`,
                          backgroundColor: theme.colors.surfaceMuted,
                          color: theme.colors.primary,
                          fontSize: "0.8rem",
                          fontWeight: 600,
                          cursor: "pointer",
                        }}
                      >
                        Inspect detail
                      </button>
                    </div>
                  </div>

                  {card.recommendation_reasons && card.recommendation_reasons.length > 0 && sort === "recommended" && (
                    <div
                      data-testid={`recommendation-reason-${card.id}`}
                      style={{ fontSize: "0.78rem", color: theme.colors.accent, fontWeight: 500 }}
                    >
                      Recommended: {card.recommendation_reasons.join(" · ")}
                    </div>
                  )}

                  {card.summary && (
                    <p style={{ margin: 0, fontSize: "0.85rem", color: theme.colors.text }}>
                      {card.summary}
                    </p>
                  )}

                  <div style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
                    Importance: {(card.importance_score * 100).toFixed(0)}% · Trending:{" "}
                    {(card.trending_score * 100).toFixed(0)}% · Opportunity:{" "}
                    {(card.content_opportunity_score * 100).toFixed(0)}%
                    {card.entities.length > 0 ? ` · Entities: ${card.entities.join(", ")}` : ""}
                  </div>

                  <div
                    data-testid={`discovery-card-attribution-${card.id}`}
                    style={{
                      fontSize: "0.8rem",
                      color: theme.colors.text,
                      padding: "6px 8px",
                      borderRadius: theme.radii.sm,
                      backgroundColor: theme.colors.surfaceMuted,
                    }}
                  >
                    <strong>{card.publisher || "Unknown publisher"}</strong> (
                    {card.source_identity || "source"} ·{" "}
                    {card.verification_status || "unverified"}) ·{" "}
                    {card.source_url ? (
                      <a
                        href={card.source_url}
                        target="_blank"
                        rel="noreferrer"
                        style={{ color: theme.colors.accent }}
                      >
                        {card.source_url}
                      </a>
                    ) : (
                      "No URL"
                    )}
                    {card.published_at
                      ? ` · Published: ${card.published_at}`
                      : " · Publication date: Not provided by source"}
                  </div>
                </div>
              ))
            )}
          </div>

          {hasMore && nextCursor && (
            <div>
              <button
                type="button"
                data-testid="discover-load-more"
                disabled={loading}
                onClick={() => void loadFeed(token, nextCursor, true)}
                style={{
                  padding: "8px 16px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                  color: theme.colors.primary,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {loading ? "Loading..." : "Load more"}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
