"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import type { NotificationItem } from "@/components/NotificationCenter";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

interface NotificationChannelRule {
  event_type: string;
  channel: string;
  description: string;
}

interface NotificationListResponse {
  items: NotificationItem[];
  unread_count: number;
  total: number;
}

export function NotificationsView() {
  const [token, setToken] = useState<string | null>(null);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [channels, setChannels] = useState<NotificationChannelRule[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [total, setTotal] = useState(0);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async (authToken: string, onlyUnread: boolean) => {
    setLoading(true);
    setError(null);
    try {
      const query = new URLSearchParams({ limit: "50" });
      if (onlyUnread) {
        query.set("unread_only", "true");
      }

      const [notifRes, channelRes] = await Promise.all([
        fetch(`/api/v1/notifications?${query.toString()}`, {
          headers: { Authorization: `Bearer ${authToken}` },
          cache: "no-store",
        }),
        fetch("/api/v1/notifications/channels", {
          headers: { Authorization: `Bearer ${authToken}` },
          cache: "no-store",
        }),
      ]);

      if (!notifRes.ok) {
        setError("Unable to load notifications.");
        return;
      }

      const data: NotificationListResponse = await notifRes.json();
      setItems(Array.isArray(data.items) ? data.items : []);
      setUnreadCount(typeof data.unread_count === "number" ? data.unread_count : 0);
      setTotal(typeof data.total === "number" ? data.total : 0);

      if (channelRes.ok) {
        const channelData: NotificationChannelRule[] = await channelRes.json();
        setChannels(Array.isArray(channelData) ? channelData : []);
      }
    } catch {
      setError("Network error while loading notifications.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const stored = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    setToken(stored);
    if (stored) {
      void loadData(stored, unreadOnly);
    }
  }, [loadData, unreadOnly]);

  const handleMarkRead = async (notificationId: string) => {
    if (!token) return;
    const res = await fetch(`/api/v1/notifications/${notificationId}/read`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (res.ok) {
      setItems((prev) =>
        unreadOnly
          ? prev.filter((item) => item.id !== notificationId)
          : prev.map((item) => (item.id === notificationId ? { ...item, is_read: true } : item))
      );
      setUnreadCount((prev) => Math.max(0, prev - 1));
    }
  };

  const handleMarkAllRead = async () => {
    if (!token) return;
    const res = await fetch("/api/v1/notifications/read-all", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (res.ok) {
      setItems((prev) =>
        unreadOnly ? [] : prev.map((item) => ({ ...item, is_read: true }))
      );
      setUnreadCount(0);
    }
  };

  return (
    <section
      data-testid="notifications-page"
      style={{
        display: "flex",
        flexDirection: "column",
        gap: theme.spacing.sectionGap,
        maxWidth: "1200px",
      }}
    >
      <header
        style={{
          borderBottom: `1px solid ${theme.colors.border}`,
          paddingBottom: "20px",
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-end",
          flexWrap: "wrap",
          gap: "16px",
        }}
      >
        <div>
          <p
            style={{
              margin: 0,
              marginBottom: "8px",
              fontSize: "0.75rem",
              fontWeight: 600,
              letterSpacing: "0.08em",
              textTransform: "uppercase",
              color: theme.colors.accent,
            }}
          >
            DiscoverX Studio
          </p>
          <h1
            style={{
              margin: 0,
              fontFamily: theme.typography.headingFont,
              fontSize: "2rem",
              fontWeight: 600,
              lineHeight: 1.2,
              color: theme.colors.primary,
            }}
          >
            Notifications
          </h1>
          <p
            style={{
              margin: 0,
              marginTop: "8px",
              fontSize: "1rem",
              color: theme.colors.textMuted,
            }}
          >
            In-app activity feed and event delivery status ({unreadCount} unread of {total}).
          </p>
        </div>

        {token && (
          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
            <button
              type="button"
              data-testid="notifications-filter-all"
              onClick={() => setUnreadOnly(false)}
              style={{
                padding: "8px 14px",
                borderRadius: theme.radii.md,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: !unreadOnly ? theme.colors.primary : theme.colors.surface,
                color: !unreadOnly ? theme.colors.surface : theme.colors.text,
                fontSize: "0.875rem",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              All
            </button>
            <button
              type="button"
              data-testid="notifications-filter-unread"
              onClick={() => setUnreadOnly(true)}
              style={{
                padding: "8px 14px",
                borderRadius: theme.radii.md,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: unreadOnly ? theme.colors.primary : theme.colors.surface,
                color: unreadOnly ? theme.colors.surface : theme.colors.text,
                fontSize: "0.875rem",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Unread ({unreadCount})
            </button>
            {unreadCount > 0 && (
              <button
                type="button"
                data-testid="notifications-mark-all-read"
                onClick={() => void handleMarkAllRead()}
                style={{
                  padding: "8px 14px",
                  borderRadius: theme.radii.md,
                  border: `1px solid ${theme.colors.primary}`,
                  backgroundColor: "transparent",
                  color: theme.colors.primary,
                  fontSize: "0.875rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Mark all read
              </button>
            )}
          </div>
        )}
      </header>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: theme.layout.asymmetricColumns,
          gap: "24px",
        }}
      >
        <div
          style={{
            backgroundColor: theme.colors.surface,
            border: `1px solid ${theme.colors.border}`,
            borderRadius: theme.radii.lg,
            padding: "24px",
            display: "flex",
            flexDirection: "column",
            gap: "12px",
          }}
        >
          {!token ? (
            <p
              data-testid="notifications-auth-required"
              style={{ margin: 0, color: theme.colors.textMuted }}
            >
              Sign in on{" "}
              <Link href="/login" style={{ color: theme.colors.primary, fontWeight: 600 }}>
                Login
              </Link>{" "}
              or{" "}
              <Link href="/settings" style={{ color: theme.colors.primary, fontWeight: 600 }}>
                Settings
              </Link>{" "}
              to view your workspace notifications.
            </p>
          ) : error ? (
            <p data-testid="notifications-error" style={{ margin: 0, color: "#b91c1c" }}>
              {error}
            </p>
          ) : loading && items.length === 0 ? (
            <p style={{ margin: 0, color: theme.colors.textMuted }}>Loading notifications...</p>
          ) : items.length === 0 ? (
            <p data-testid="notifications-empty" style={{ margin: 0, color: theme.colors.textMuted }}>
              {unreadOnly ? "No unread notifications." : "No notifications yet."}
            </p>
          ) : (
            items.map((item) => (
              <article
                key={item.id}
                data-testid={`notifications-row-${item.id}`}
                style={{
                  padding: "16px",
                  borderRadius: theme.radii.md,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: item.is_read ? theme.colors.surface : theme.colors.surfaceMuted,
                  display: "flex",
                  flexDirection: "column",
                  gap: "8px",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "flex-start",
                    gap: "12px",
                  }}
                >
                  <div>
                    <h2 style={{ margin: 0, fontSize: "1rem", fontWeight: 600 }}>{item.title}</h2>
                    <p style={{ margin: "4px 0 0", fontSize: "0.875rem", color: theme.colors.textMuted }}>
                      {item.message}
                    </p>
                  </div>
                  {!item.is_read && (
                    <button
                      type="button"
                      data-testid={`notifications-mark-read-${item.id}`}
                      onClick={() => void handleMarkRead(item.id)}
                      style={{
                        border: `1px solid ${theme.colors.border}`,
                        borderRadius: theme.radii.sm,
                        background: theme.colors.surface,
                        color: theme.colors.primary,
                        padding: "4px 10px",
                        fontSize: "0.75rem",
                        fontWeight: 600,
                        cursor: "pointer",
                        flexShrink: 0,
                      }}
                    >
                      Mark read
                    </button>
                  )}
                </div>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    fontSize: "0.75rem",
                    color: theme.colors.textMuted,
                  }}
                >
                  <span>
                    {item.event_type} · {item.channel}
                    {item.email_dispatched ? " · email sent" : ""}
                  </span>
                  {item.action_url && (
                    <Link
                      href={item.action_url}
                      style={{ color: theme.colors.primary, fontWeight: 600 }}
                    >
                      Open
                    </Link>
                  )}
                </div>
              </article>
            ))
          )}
        </div>

        <aside
          data-testid="notifications-channel-rules"
          style={{
            backgroundColor: theme.colors.surfaceMuted,
            border: `1px solid ${theme.colors.border}`,
            borderRadius: theme.radii.sm,
            padding: "20px",
            display: "flex",
            flexDirection: "column",
            gap: "12px",
            alignSelf: "start",
          }}
        >
          <h2 style={{ margin: 0, fontSize: "1rem", fontWeight: 600 }}>Delivery Channels</h2>
          {channels.length === 0 ? (
            <p style={{ margin: 0, fontSize: "0.85rem", color: theme.colors.textMuted }}>
              Sign in to inspect configured notification channels.
            </p>
          ) : (
            <ul style={{ margin: 0, paddingLeft: "18px", display: "flex", flexDirection: "column", gap: "8px" }}>
              {channels.map((rule) => (
                <li key={rule.event_type} style={{ fontSize: "0.8rem", color: theme.colors.text }}>
                  <strong>{rule.event_type}</strong> ({rule.channel})
                  <div style={{ color: theme.colors.textMuted }}>{rule.description}</div>
                </li>
              ))}
            </ul>
          )}
        </aside>
      </div>
    </section>
  );
}
