"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  DiscoveryEventsList,
  type DiscoveryEventItem,
} from "@/components/DiscoveryEventsPanel";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

interface SourceItem {
  id: string;
  name: string;
  connector_type: "rss" | "atom" | "api";
  endpoint_url: string;
  poll_interval_seconds: number;
  poll_schedule: string;
  is_active: boolean;
  last_test_status: string | null;
  last_polled_at: string | null;
  last_error: string | null;
  source_identity?: string;
  verification_status?: string;
  health_status?: string;
  consecutive_failures?: number;
  total_failures?: number;
  retry_count?: number;
  max_retries?: number;
}

interface IngestionRunItem {
  id: string;
  source_id: string;
  idempotency_key: string;
  status: string;
  outcome: string;
  retry_count: number;
  fetched_count: number;
  new_count: number;
  duplicate_count: number;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
}

interface SourceHealthItem {
  source_id: string;
  name: string;
  is_active: boolean;
  source_identity: string;
  verification_status: string;
  health_status: string;
  retry_status: string;
  consecutive_failures: number;
  total_failures: number;
  retry_count: number;
  max_retries: number;
  next_retry_at: string | null;
  last_error: string | null;
  recent_runs: IngestionRunItem[];
}

interface NormalizedArticleItem {
  id: string;
  source_id: string;
  canonical_url: string;
  title: string;
  publisher: string;
  published_at: string | null;
  is_duplicate: boolean;
  duplicate_of_id: string | null;
  duplicate_match_type: string | null;
  duplicate_score: number | null;
}

const inputStyle: React.CSSProperties = {
  width: "100%",
  padding: "8px 12px",
  borderRadius: theme.radii.sm,
  border: `1px solid ${theme.colors.border}`,
  backgroundColor: theme.colors.surface,
  color: theme.colors.text,
  fontSize: "0.9rem",
  boxSizing: "border-box",
};

const buttonPrimaryStyle: React.CSSProperties = {
  padding: "8px 16px",
  borderRadius: theme.radii.sm,
  border: "none",
  backgroundColor: theme.colors.primary,
  color: theme.colors.surface,
  fontSize: "0.875rem",
  fontWeight: 600,
  cursor: "pointer",
};

const buttonSecondaryStyle: React.CSSProperties = {
  padding: "6px 12px",
  borderRadius: theme.radii.sm,
  border: `1px solid ${theme.colors.border}`,
  backgroundColor: theme.colors.surfaceMuted,
  color: theme.colors.primary,
  fontSize: "0.825rem",
  fontWeight: 600,
  cursor: "pointer",
};

export function SourceRegistryPanel() {
  const [token, setToken] = useState<string | null>(null);
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [articles, setArticles] = useState<NormalizedArticleItem[]>([]);
  const [events, setEvents] = useState<DiscoveryEventItem[]>([]);
  const [selectedHealth, setSelectedHealth] = useState<SourceHealthItem | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const [name, setName] = useState("");
  const [connectorType, setConnectorType] = useState<"rss" | "atom" | "api">("rss");
  const [endpointUrl, setEndpointUrl] = useState("");
  const [pollSchedule, setPollSchedule] = useState("*/15 * * * *");
  const [pollIntervalSeconds, setPollIntervalSeconds] = useState("900");

  const loadData = useCallback(async (authToken: string) => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const [srcRes, artRes, evRes] = await Promise.all([
        fetch("/api/v1/sources", {
          headers: { Authorization: `Bearer ${authToken}` },
          cache: "no-store",
        }),
        fetch("/api/v1/sources/articles", {
          headers: { Authorization: `Bearer ${authToken}` },
          cache: "no-store",
        }),
        fetch("/api/v1/sources/events", {
          headers: { Authorization: `Bearer ${authToken}` },
          cache: "no-store",
        }),
      ]);
      if (srcRes.ok) {
        const srcData = (await srcRes.json()) as unknown;
        if (Array.isArray(srcData)) {
          setSources(srcData as SourceItem[]);
        }
      } else {
        const err = (await srcRes.json().catch(() => null)) as {
          error?: { message?: string };
        } | null;
        setErrorMessage(err?.error?.message ?? "Failed to load sources");
      }
      if (artRes.ok) {
        const artData = (await artRes.json()) as unknown;
        if (Array.isArray(artData)) {
          setArticles(artData as NormalizedArticleItem[]);
        }
      }
      if (evRes.ok) {
        const evData = (await evRes.json()) as unknown;
        if (Array.isArray(evData)) {
          setEvents(evData as DiscoveryEventItem[]);
        }
      }
    } catch {
      setErrorMessage("Backend API is unreachable");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const saved =
      typeof window !== "undefined" ? window.localStorage.getItem(TOKEN_STORAGE_KEY) : null;
    if (saved) {
      setToken(saved);
      void loadData(saved);
    }
  }, [loadData]);

  async function handleCreateSource(e: FormEvent) {
    e.preventDefault();
    if (!token) return;
    setErrorMessage(null);
    setStatusMessage(null);
    const res = await fetch("/api/v1/sources", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        name,
        connector_type: connectorType,
        endpoint_url: endpointUrl,
        poll_schedule: pollSchedule,
        poll_interval_seconds: Number(pollIntervalSeconds) || 900,
      }),
    });
    if (!res.ok) {
      const err = (await res.json().catch(() => null)) as { error?: { message?: string } } | null;
      setErrorMessage(err?.error?.message ?? "Failed to create source");
      return;
    }
    setName("");
    setEndpointUrl("");
    setStatusMessage("Source registered.");
    await loadData(token);
  }

  async function handleTestSource(id: string) {
    if (!token) return;
    setErrorMessage(null);
    const res = await fetch(`/api/v1/sources/${id}/test`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    const body = (await res.json().catch(() => null)) as {
      status?: string;
      message?: string;
    } | null;
    setStatusMessage(body ? `Test ${body.status}: ${body.message}` : "Test completed");
    await loadData(token);
  }

  async function handleIngestSource(id: string) {
    if (!token) return;
    setErrorMessage(null);
    const res = await fetch(`/api/v1/sources/${id}/ingest`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({}),
    });
    const body = (await res.json().catch(() => null)) as {
      fetched_count?: number;
      new_count?: number;
      duplicate_count?: number;
      error?: { message?: string };
    } | null;
    if (!res.ok) {
      setErrorMessage(body?.error?.message ?? "Ingestion failed");
      return;
    }
    setStatusMessage(
      `Ingested ${body?.fetched_count ?? 0} items (${body?.new_count ?? 0} new, ${body?.duplicate_count ?? 0} duplicate)`
    );
    await loadData(token);
  }

  async function handleToggleActive(source: SourceItem) {
    if (!token) return;
    await fetch(`/api/v1/sources/${source.id}`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ is_active: !source.is_active }),
    });
    await loadData(token);
  }

  async function handleDeleteSource(id: string) {
    if (!token) return;
    await fetch(`/api/v1/sources/${id}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (selectedHealth?.source_id === id) {
      setSelectedHealth(null);
    }
    setStatusMessage("Source removed.");
    await loadData(token);
  }

  async function handleViewHealth(id: string) {
    if (!token) return;
    setErrorMessage(null);
    const res = await fetch(`/api/v1/sources/${id}/health`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!res.ok) {
      const err = (await res.json().catch(() => null)) as { error?: { message?: string } } | null;
      setErrorMessage(err?.error?.message ?? "Failed to load source health");
      return;
    }
    setSelectedHealth((await res.json()) as SourceHealthItem);
  }

  async function handleRetrySource(id: string) {
    if (!token) return;
    setErrorMessage(null);
    const res = await fetch(`/api/v1/sources/${id}/retry`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({}),
    });
    const body = (await res.json().catch(() => null)) as {
      outcome?: string;
      retry_count?: number;
      error?: { message?: string };
    } | null;
    if (!res.ok) {
      setErrorMessage(body?.error?.message ?? "Retry failed");
      return;
    }
    setStatusMessage(
      `Retry #${body?.retry_count ?? 1} recorded with outcome: ${body?.outcome ?? "completed"}`
    );
    await loadData(token);
    await handleViewHealth(id);
  }

  return (
    <div data-testid="source-registry-panel" style={{ display: "grid", gap: "20px" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "12px",
        }}
      >
        <div>
          <h2
            style={{
              margin: 0,
              fontFamily: theme.typography.headingFont,
              fontSize: "1.25rem",
              color: theme.colors.primary,
            }}
          >
            Source Registry &amp; Ingestion
          </h2>
          <p style={{ margin: "4px 0 0", fontSize: "0.875rem", color: theme.colors.textMuted }}>
            Register RSS, Atom, and official JSON API sources with configurable polling schedules.
          </p>
        </div>
        {token && (
          <button
            type="button"
            onClick={() => void loadData(token)}
            style={buttonSecondaryStyle}
            disabled={loading}
          >
            {loading ? "Refreshing..." : "Refresh sources"}
          </button>
        )}
      </div>

      {statusMessage && (
        <p
          data-testid="source-status-message"
          style={{
            margin: 0,
            padding: "10px 12px",
            borderRadius: theme.radii.sm,
            backgroundColor: theme.colors.surfaceMuted,
            color: theme.colors.primary,
            fontSize: "0.875rem",
          }}
        >
          {statusMessage}
        </p>
      )}

      {errorMessage && (
        <p
          data-testid="source-error-message"
          style={{
            margin: 0,
            padding: "10px 12px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#fef2f2",
            color: "#991b1b",
            fontSize: "0.875rem",
          }}
        >
          {errorMessage}
        </p>
      )}

      {!token ? (
        <div
          data-testid="source-auth-required"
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
            to register and manage workspace ingestion sources.
          </p>
        </div>
      ) : (
        <>
          <form
            onSubmit={handleCreateSource}
            data-testid="create-source-form"
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
              gap: "12px",
              padding: "16px",
              borderRadius: theme.radii.sm,
              border: `1px solid ${theme.colors.border}`,
              backgroundColor: theme.colors.surfaceMuted,
            }}
          >
            <input
              type="text"
              placeholder="Source name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              style={inputStyle}
            />
            <select
              aria-label="Connector type"
              value={connectorType}
              onChange={(e) => setConnectorType(e.target.value as "rss" | "atom" | "api")}
              style={inputStyle}
            >
              <option value="rss">RSS</option>
              <option value="atom">Atom</option>
              <option value="api">Official API (JSON)</option>
            </select>
            <input
              type="url"
              placeholder="https://example.com/feed.xml"
              value={endpointUrl}
              onChange={(e) => setEndpointUrl(e.target.value)}
              required
              style={inputStyle}
            />
            <input
              type="text"
              placeholder="Cron schedule (*/15 * * * *)"
              value={pollSchedule}
              onChange={(e) => setPollSchedule(e.target.value)}
              required
              style={inputStyle}
            />
            <input
              type="number"
              min={60}
              max={86400}
              placeholder="Interval (sec)"
              value={pollIntervalSeconds}
              onChange={(e) => setPollIntervalSeconds(e.target.value)}
              required
              style={inputStyle}
            />
            <button type="submit" style={buttonPrimaryStyle}>
              Add Source
            </button>
          </form>

          <div style={{ display: "grid", gap: "10px" }} data-testid="sources-list">
            {sources.length === 0 ? (
              <p style={{ margin: 0, fontSize: "0.875rem", color: theme.colors.textMuted }}>
                No sources registered yet.
              </p>
            ) : (
              sources.map((src) => (
                <div
                  key={src.id}
                  data-testid={`source-row-${src.id}`}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    flexWrap: "wrap",
                    gap: "12px",
                    padding: "12px 14px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: theme.colors.surface,
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600, color: theme.colors.primary }}>
                      {src.name} ({src.connector_type.toUpperCase()})
                    </div>
                    <div style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
                      {src.endpoint_url} · {src.poll_schedule} ({src.poll_interval_seconds}s) ·{" "}
                      {src.is_active ? "Active" : "Paused"}
                      {src.health_status ? ` · Health: ${src.health_status}` : ""}
                      {src.source_identity ? ` · ${src.source_identity}` : ""}
                      {src.last_test_status ? ` · Test: ${src.last_test_status}` : ""}
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      onClick={() => void handleTestSource(src.id)}
                      style={buttonSecondaryStyle}
                    >
                      Test
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleIngestSource(src.id)}
                      style={buttonSecondaryStyle}
                    >
                      Ingest now
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleViewHealth(src.id)}
                      style={buttonSecondaryStyle}
                    >
                      Health &amp; History
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleToggleActive(src)}
                      style={buttonSecondaryStyle}
                    >
                      {src.is_active ? "Pause" : "Resume"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteSource(src.id)}
                      style={buttonSecondaryStyle}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>

          {selectedHealth && (
            <div
              data-testid="source-health-panel"
              style={{
                padding: "14px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surfaceMuted,
                display: "grid",
                gap: "10px",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong style={{ color: theme.colors.primary }}>
                  Health &amp; Ingestion History: {selectedHealth.name}
                </strong>
                <div style={{ display: "flex", gap: "8px" }}>
                  <button
                    type="button"
                    onClick={() => void handleRetrySource(selectedHealth.source_id)}
                    style={buttonSecondaryStyle}
                  >
                    Retry failed run
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedHealth(null)}
                    style={buttonSecondaryStyle}
                  >
                    Close
                  </button>
                </div>
              </div>
              <div style={{ fontSize: "0.85rem", color: theme.colors.text }}>
                Status: <strong>{selectedHealth.health_status}</strong> · Retry status:{" "}
                <strong>{selectedHealth.retry_status}</strong> · Consecutive failures:{" "}
                {selectedHealth.consecutive_failures} · Total failures:{" "}
                {selectedHealth.total_failures} · Retries: {selectedHealth.retry_count}/
                {selectedHealth.max_retries}
              </div>
              {selectedHealth.last_error && (
                <div
                  data-testid="source-health-last-error"
                  style={{ fontSize: "0.825rem", color: "#991b1b" }}
                >
                  Last error: {selectedHealth.last_error}
                </div>
              )}
              <div data-testid="ingestion-history-list" style={{ display: "grid", gap: "6px" }}>
                {selectedHealth.recent_runs.length === 0 ? (
                  <p style={{ margin: 0, fontSize: "0.8rem", color: theme.colors.textMuted }}>
                    No ingestion runs recorded yet.
                  </p>
                ) : (
                  selectedHealth.recent_runs.map((run) => (
                    <div
                      key={run.id}
                      style={{
                        padding: "8px 10px",
                        borderRadius: theme.radii.sm,
                        border: `1px solid ${theme.colors.border}`,
                        backgroundColor: theme.colors.surface,
                        fontSize: "0.8rem",
                      }}
                    >
                      <strong>{run.status}</strong> · Outcome: {run.outcome} · Retry #
                      {run.retry_count} · Fetched: {run.fetched_count} (New: {run.new_count}, Dup:{" "}
                      {run.duplicate_count})
                      {run.error_message ? ` · Error: ${run.error_message}` : ""}
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          <div style={{ display: "grid", gap: "8px" }} data-testid="normalized-articles-list">
            <h3 style={{ margin: 0, fontSize: "1rem", color: theme.colors.primary }}>
              Normalized Articles ({articles.length})
            </h3>
            {articles.slice(0, 10).map((art) => (
              <div
                key={art.id}
                style={{
                  padding: "10px 12px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  fontSize: "0.85rem",
                }}
              >
                <div style={{ fontWeight: 600, color: theme.colors.text }}>
                  {art.title}{" "}
                  {art.is_duplicate && (
                    <span style={{ color: theme.colors.accent, fontWeight: 600 }}>
                      [Duplicate: {art.duplicate_match_type} ({art.duplicate_score})]
                    </span>
                  )}
                </div>
                <div style={{ color: theme.colors.textMuted, fontSize: "0.8rem" }}>
                  {art.publisher} · {art.canonical_url}
                </div>
              </div>
            ))}
          </div>
          <div style={{ display: "grid", gap: "8px" }}>
            <h3 style={{ margin: 0, fontSize: "1rem", color: theme.colors.primary }}>
              Clustered Discovery Events ({events.length})
            </h3>
            <DiscoveryEventsList events={events.slice(0, 10)} />
          </div>
        </>
      )}
    </div>
  );
}
