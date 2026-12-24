"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

export interface NotificationItem {
  id: string;
  workspace_id: string | null;
  user_id: string;
  event_type: string;
  channel: string;
  title: string;
  message: string;
  action_url: string | null;
  is_read: boolean;
  read_at: string | null;
  email_dispatched: boolean;
  created_at: string;
}

interface NotificationListPayload {
  items: NotificationItem[];
  unread_count: number;
  total: number;
}

export function NotificationCenter() {
  const [open, setOpen] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(false);

  const loadNotifications = useCallback(async (authToken: string) => {
    setLoading(true);
    try {
      const res = await fetch("/api/v1/notifications?limit=20", {
        headers: { Authorization: `Bearer ${authToken}` },
        cache: "no-store",
      });
      if (!res.ok) return;
      const data: NotificationListPayload = await res.json();
      setItems(Array.isArray(data.items) ? data.items : []);
      setUnreadCount(typeof data.unread_count === "number" ? data.unread_count : 0);
    } catch {
      // Ignore transient polling errors when unauthenticated or offline
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const stored = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    setToken(stored);
    if (stored) {
      void loadNotifications(stored);
    }
  }, [loadNotifications]);

  const handleToggle = () => {
    const next = !open;
    setOpen(next);
    if (next && typeof window !== "undefined") {
      const stored = window.localStorage.getItem(TOKEN_STORAGE_KEY);
      setToken(stored);
      if (stored) {
        void loadNotifications(stored);
      }
    }
  };

  const handleMarkRead = async (notificationId: string) => {
    if (!token) return;
    const res = await fetch(`/api/v1/notifications/${notificationId}/read`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (res.ok) {
      setItems((prev) =>
        prev.map((item) => (item.id === notificationId ? { ...item, is_read: true } : item))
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
      setItems((prev) => prev.map((item) => ({ ...item, is_read: true })));
      setUnreadCount(0);
    }
  };

  return (
    <div style={{ position: "relative" }} data-testid="notification-center">
      <button
        type="button"
        data-testid="notification-bell-button"
        onClick={handleToggle}
        aria-expanded={open}
        aria-label="Notifications"
        style={{
          width: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "8px 12px",
          borderRadius: theme.radii.md,
          border: `1px solid ${theme.colors.border}`,
          backgroundColor: theme.colors.surfaceMuted,
          color: theme.colors.text,
          fontSize: "0.875rem",
          fontWeight: 600,
          cursor: "pointer",
        }}
      >
        <span>Notifications</span>
        <span
          data-testid="notification-unread-badge"
          style={{
            minWidth: "22px",
            padding: "2px 6px",
            borderRadius: "999px",
            backgroundColor: unreadCount > 0 ? theme.colors.primary : theme.colors.border,
            color: unreadCount > 0 ? theme.colors.surface : theme.colors.text,
            fontSize: "0.75rem",
            textAlign: "center",
          }}
        >
          {unreadCount}
        </span>
      </button>

      {open && (
        <div
          data-testid="notification-panel"
          style={{
            marginTop: "8px",
            padding: "12px",
            borderRadius: theme.radii.md,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.surface,
            boxShadow: "0 8px 24px rgba(15, 23, 42, 0.08)",
            display: "flex",
            flexDirection: "column",
            gap: "10px",
            maxHeight: "360px",
            overflowY: "auto",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
            <strong style={{ fontSize: "0.85rem" }}>Activity Feed</strong>
            <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
              <Link
                href="/notifications"
                data-testid="notification-view-all"
                style={{
                  color: theme.colors.primary,
                  fontSize: "0.75rem",
                  fontWeight: 600,
                  textDecoration: "none",
                }}
              >
                View all
              </Link>
              {unreadCount > 0 && (
                <button
                  type="button"
                  data-testid="notification-mark-all-read"
                  onClick={() => void handleMarkAllRead()}
                  style={{
                    border: "none",
                    background: "transparent",
                    color: theme.colors.primary,
                    fontSize: "0.75rem",
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  Mark all read
                </button>
              )}
            </div>
          </div>

          {!token ? (
            <p style={{ margin: 0, fontSize: "0.8rem", color: theme.colors.textMuted }}>
              Sign in on{" "}
              <Link href="/settings" style={{ color: theme.colors.primary }}>
                Settings
              </Link>{" "}
              to view workspace notifications.
            </p>
          ) : loading && items.length === 0 ? (
            <p style={{ margin: 0, fontSize: "0.8rem", color: theme.colors.textMuted }}>
              Loading notifications...
            </p>
          ) : items.length === 0 ? (
            <p
              data-testid="notification-empty"
              style={{ margin: 0, fontSize: "0.8rem", color: theme.colors.textMuted }}
            >
              No notifications yet.
            </p>
          ) : (
            items.map((item) => (
              <div
                key={item.id}
                data-testid={`notification-item-${item.id}`}
                style={{
                  padding: "8px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: item.is_read ? theme.colors.surface : theme.colors.surfaceMuted,
                  display: "flex",
                  flexDirection: "column",
                  gap: "4px",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "flex-start",
                    gap: "6px",
                  }}
                >
                  <span style={{ fontSize: "0.8rem", fontWeight: 600 }}>{item.title}</span>
                  {!item.is_read && (
                    <button
                      type="button"
                      data-testid={`notification-read-${item.id}`}
                      onClick={() => void handleMarkRead(item.id)}
                      style={{
                        border: "none",
                        background: "transparent",
                        color: theme.colors.primary,
                        fontSize: "0.7rem",
                        fontWeight: 600,
                        cursor: "pointer",
                        flexShrink: 0,
                      }}
                    >
                      Mark read
                    </button>
                  )}
                </div>
                <p style={{ margin: 0, fontSize: "0.75rem", color: theme.colors.textMuted }}>
                  {item.message}
                </p>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    fontSize: "0.7rem",
                    color: theme.colors.textMuted,
                  }}
                >
                  <span>
                    {item.event_type} ({item.channel})
                  </span>
                  {item.action_url && (
                    <Link href={item.action_url} style={{ color: theme.colors.primary }}>
                      Open
                    </Link>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
