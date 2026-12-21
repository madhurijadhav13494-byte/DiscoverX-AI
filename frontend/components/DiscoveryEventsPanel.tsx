"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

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
  const [events, setEvents] = useState<DiscoveryEventItem[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const loadEvents = useCallback(async (authToken: string) => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const res = await fetch("/api/v1/sources/events", {
        headers: { Authorization: `Bearer ${authToken}` },
        cache: "no-store",
      });
      if (!res.ok) {
        setErrorMessage("Failed to load discovery events");
        return;
      }
      const data = (await res.json()) as unknown;
      if (Array.isArray(data)) {
        setEvents(data as DiscoveryEventItem[]);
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
      void loadEvents(saved);
    }
  }, [loadEvents]);

  return (
    <div data-testid="discovery-events-panel" style={{ display: "grid", gap: "16px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h2
          style={{
            margin: 0,
            fontFamily: theme.typography.headingFont,
            fontSize: "1.25rem",
            color: theme.colors.primary,
          }}
        >
          Clustered Discovery Events
        </h2>
        {token && (
          <button
            type="button"
            onClick={() => void loadEvents(token)}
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
            {loading ? "Refreshing..." : "Refresh events"}
          </button>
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
            to view clustered discovery events and source attributions.
          </p>
        </div>
      ) : (
        <DiscoveryEventsList events={events} />
      )}
    </div>
  );
}
