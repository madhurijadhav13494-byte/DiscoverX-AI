"use client";

import { useMemo, useState } from "react";
import type { SocialPostItem } from "@/components/PublishingPanel";
import { theme } from "@/styles/theme";

export type CalendarViewMode = "list" | "month" | "week";
export type CalendarStatusFilter =
  | "all"
  | "draft"
  | "scheduled"
  | "published"
  | "failed"
  | "cancelled";
export type CalendarPlatformFilter = "all" | "youtube" | "instagram" | "linkedin";

interface ContentCalendarViewProps {
  posts: SocialPostItem[];
  loading: boolean;
  onApproveAndPublish: (postId: string, approved: boolean, publishImmediately?: boolean) => Promise<void>;
  onRetry: (postId: string) => Promise<void>;
  onReschedule: (postId: string, scheduledForIso: string) => Promise<void>;
}

const DEFAULT_BADGE = {
  label: "draft",
  bg: "#F3F4F6",
  border: "#D1D5DB",
  color: "#374151",
};

const STATUS_BADGE_STYLES: Record<string, { label: string; bg: string; border: string; color: string }> = {
  pending_approval: DEFAULT_BADGE,
  scheduled: {
    label: "scheduled",
    bg: "#EFF6FF",
    border: "#BFDBFE",
    color: "#1D4ED8",
  },
  publishing: {
    label: "publishing",
    bg: "#FEF3C7",
    border: "#FDE68A",
    color: "#92400E",
  },
  published: {
    label: "published",
    bg: "#ECFDF5",
    border: "#A7F3D0",
    color: "#065F46",
  },
  failed: {
    label: "failed",
    bg: "#FEF2F2",
    border: "#FECACA",
    color: "#991B1B",
  },
  cancelled: {
    label: "cancelled",
    bg: "#F9FAFB",
    border: "#E5E7EB",
    color: "#6B7280",
  },
};

function getStatusBadge(status: string) {
  return STATUS_BADGE_STYLES[status] ?? DEFAULT_BADGE;
}

function getEffectiveDate(post: SocialPostItem): Date {
  const raw = post.scheduled_for || post.published_at || post.created_at;
  const parsed = raw ? new Date(raw) : new Date();
  return Number.isNaN(parsed.getTime()) ? new Date() : parsed;
}

function toDateKey(date: Date): string {
  const y = date.getUTCFullYear();
  const m = String(date.getUTCMonth() + 1).padStart(2, "0");
  const d = String(date.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function toDateTimeLocalValue(iso: string | null): string {
  const d = iso ? new Date(iso) : new Date(Date.now() + 3600_000);
  if (Number.isNaN(d.getTime())) {
    return "";
  }
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}T${pad(
    d.getUTCHours()
  )}:${pad(d.getUTCMinutes())}`;
}

function getMonthGridDays(anchor: Date): Date[] {
  const year = anchor.getUTCFullYear();
  const month = anchor.getUTCMonth();
  const firstOfMonth = new Date(Date.UTC(year, month, 1));
  const startDayOfWeek = firstOfMonth.getUTCDay();
  const gridStart = new Date(Date.UTC(year, month, 1 - startDayOfWeek));
  const days: Date[] = [];
  for (let i = 0; i < 42; i += 1) {
    days.push(new Date(Date.UTC(gridStart.getUTCFullYear(), gridStart.getUTCMonth(), gridStart.getUTCDate() + i)));
  }
  return days;
}

function getWeekGridDays(anchor: Date): Date[] {
  const startDayOfWeek = anchor.getUTCDay();
  const weekStart = new Date(
    Date.UTC(anchor.getUTCFullYear(), anchor.getUTCMonth(), anchor.getUTCDate() - startDayOfWeek)
  );
  const days: Date[] = [];
  for (let i = 0; i < 7; i += 1) {
    days.push(new Date(Date.UTC(weekStart.getUTCFullYear(), weekStart.getUTCMonth(), weekStart.getUTCDate() + i)));
  }
  return days;
}

export function ContentCalendarView({
  posts,
  loading,
  onApproveAndPublish,
  onRetry,
  onReschedule,
}: ContentCalendarViewProps) {
  const [viewMode, setViewMode] = useState<CalendarViewMode>("list");
  const [statusFilter, setStatusFilter] = useState<CalendarStatusFilter>("all");
  const [platformFilter, setPlatformFilter] = useState<CalendarPlatformFilter>("all");
  const [anchorDate, setAnchorDate] = useState<Date>(() => {
    const now = new Date();
    return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  });
  const [selectedPostId, setSelectedPostId] = useState<string | null>(null);
  const [rescheduleInput, setRescheduleInput] = useState<string>("");
  const [draggedPostId, setDraggedPostId] = useState<string | null>(null);

  const filteredPosts = useMemo(() => {
    return posts.filter((post) => {
      if (statusFilter !== "all") {
        const expectedStatus = statusFilter === "draft" ? "pending_approval" : statusFilter;
        if (post.status !== expectedStatus) {
          return false;
        }
      }
      if (platformFilter !== "all" && post.platform !== platformFilter) {
        return false;
      }
      return true;
    });
  }, [posts, statusFilter, platformFilter]);

  const postsByDate = useMemo(() => {
    const map = new Map<string, SocialPostItem[]>();
    for (const post of filteredPosts) {
      const key = toDateKey(getEffectiveDate(post));
      const existing = map.get(key) ?? [];
      existing.push(post);
      map.set(key, existing);
    }
    return map;
  }, [filteredPosts]);

  const selectedPost = useMemo(
    () => posts.find((p) => p.id === selectedPostId) ?? null,
    [posts, selectedPostId]
  );

  const monthDays = useMemo(() => getMonthGridDays(anchorDate), [anchorDate]);
  const weekDays = useMemo(() => getWeekGridDays(anchorDate), [anchorDate]);

  function openEntryModal(post: SocialPostItem) {
    setSelectedPostId(post.id);
    setRescheduleInput(toDateTimeLocalValue(post.scheduled_for || post.created_at || null));
  }

  function shiftPeriod(direction: -1 | 1) {
    if (viewMode === "month") {
      setAnchorDate(
        new Date(Date.UTC(anchorDate.getUTCFullYear(), anchorDate.getUTCMonth() + direction, 1))
      );
    } else {
      setAnchorDate(
        new Date(
          Date.UTC(
            anchorDate.getUTCFullYear(),
            anchorDate.getUTCMonth(),
            anchorDate.getUTCDate() + direction * 7
          )
        )
      );
    }
  }

  function resetToToday() {
    const now = new Date();
    setAnchorDate(new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate())));
  }

  async function handleDropOnDate(dateKey: string, postIdFromTransfer?: string) {
    const targetId = postIdFromTransfer || draggedPostId;
    setDraggedPostId(null);
    if (!targetId) {
      return;
    }
    const post = posts.find((p) => p.id === targetId);
    if (!post || post.status === "published" || post.status === "cancelled") {
      return;
    }
    const baseDate = post.scheduled_for ? new Date(post.scheduled_for) : null;
    const hh = baseDate && !Number.isNaN(baseDate.getTime())
      ? String(baseDate.getUTCHours()).padStart(2, "0")
      : "09";
    const mm = baseDate && !Number.isNaN(baseDate.getTime())
      ? String(baseDate.getUTCMinutes()).padStart(2, "0")
      : "00";
    await onReschedule(targetId, `${dateKey}T${hh}:${mm}:00Z`);
  }

  async function handleRescheduleSubmit() {
    if (!selectedPost || !rescheduleInput) {
      return;
    }
    const iso = rescheduleInput.endsWith("Z") ? rescheduleInput : `${rescheduleInput}:00Z`;
    await onReschedule(selectedPost.id, iso);
  }

  const periodLabel = useMemo(() => {
    if (viewMode === "month") {
      return anchorDate.toLocaleDateString("en-US", {
        month: "long",
        year: "numeric",
        timeZone: "UTC",
      });
    }
    const start = weekDays[0] ?? anchorDate;
    const end = weekDays[6] ?? anchorDate;
    const startStr = start.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      timeZone: "UTC",
    });
    const endStr = end.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      timeZone: "UTC",
    });
    return `${startStr} – ${endStr}`;
  }, [anchorDate, viewMode, weekDays]);

  return (
    <div data-testid="content-calendar-section" style={{ display: "flex", flexDirection: "column", gap: "14px" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "12px",
        }}
      >
        <div data-testid="calendar-view-tabs" style={{ display: "flex", gap: "6px" }}>
          {(["list", "month", "week"] as CalendarViewMode[]).map((mode) => {
            const active = viewMode === mode;
            return (
              <button
                key={mode}
                type="button"
                data-testid={`calendar-view-${mode}`}
                onClick={() => setViewMode(mode)}
                style={{
                  padding: "7px 14px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${active ? theme.colors.primary : theme.colors.border}`,
                  backgroundColor: active ? theme.colors.primary : theme.colors.surface,
                  color: active ? "#FFFFFF" : theme.colors.text,
                  fontWeight: 600,
                  fontSize: "0.84rem",
                  cursor: "pointer",
                  textTransform: "capitalize",
                }}
              >
                {mode === "month" ? "Monthly" : mode === "week" ? "Weekly" : "List"}
              </button>
            );
          })}
        </div>

        <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", alignItems: "center" }}>
          <label style={{ fontSize: "0.8rem", color: theme.colors.textMuted, display: "flex", alignItems: "center", gap: "6px" }}>
            Status
            <select
              data-testid="calendar-status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as CalendarStatusFilter)}
              style={{
                padding: "6px 10px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surface,
                color: theme.colors.text,
                fontSize: "0.84rem",
              }}
            >
              <option value="all">All Statuses</option>
              <option value="draft">Draft</option>
              <option value="scheduled">Scheduled</option>
              <option value="published">Published</option>
              <option value="failed">Failed</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </label>

          <label style={{ fontSize: "0.8rem", color: theme.colors.textMuted, display: "flex", alignItems: "center", gap: "6px" }}>
            Platform
            <select
              data-testid="calendar-platform-filter"
              value={platformFilter}
              onChange={(e) => setPlatformFilter(e.target.value as CalendarPlatformFilter)}
              style={{
                padding: "6px 10px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surface,
                color: theme.colors.text,
                fontSize: "0.84rem",
              }}
            >
              <option value="all">All Platforms</option>
              <option value="youtube">YouTube</option>
              <option value="instagram">Instagram</option>
              <option value="linkedin">LinkedIn</option>
            </select>
          </label>
        </div>
      </div>

      {viewMode !== "list" && (
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            padding: "8px 12px",
            borderRadius: theme.radii.sm,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.background,
          }}
        >
          <div style={{ display: "flex", gap: "6px" }}>
            <button
              type="button"
              data-testid="calendar-prev-btn"
              onClick={() => shiftPeriod(-1)}
              style={{
                padding: "5px 10px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surface,
                cursor: "pointer",
                fontSize: "0.82rem",
              }}
            >
              Prev
            </button>
            <button
              type="button"
              data-testid="calendar-today-btn"
              onClick={resetToToday}
              style={{
                padding: "5px 10px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surface,
                cursor: "pointer",
                fontSize: "0.82rem",
              }}
            >
              Today
            </button>
            <button
              type="button"
              data-testid="calendar-next-btn"
              onClick={() => shiftPeriod(1)}
              style={{
                padding: "5px 10px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surface,
                cursor: "pointer",
                fontSize: "0.82rem",
              }}
            >
              Next
            </button>
          </div>
          <strong data-testid="calendar-period-label" style={{ color: theme.colors.primary, fontSize: "0.95rem" }}>
            {periodLabel}
          </strong>
          <span style={{ fontSize: "0.78rem", color: theme.colors.textMuted }}>
            Drag scheduled/draft posts onto any day to reschedule
          </span>
        </div>
      )}

      {viewMode === "month" && (
        <div
          data-testid="calendar-month-grid"
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(7, minmax(0, 1fr))",
            gap: "6px",
          }}
        >
          {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((dayName) => (
            <div
              key={dayName}
              style={{
                fontSize: "0.75rem",
                fontWeight: 700,
                color: theme.colors.textMuted,
                textAlign: "center",
                padding: "4px 0",
              }}
            >
              {dayName}
            </div>
          ))}
          {monthDays.map((day) => {
            const key = toDateKey(day);
            const inCurrentMonth = day.getUTCMonth() === anchorDate.getUTCMonth();
            const dayPosts = postsByDate.get(key) ?? [];
            return (
              <div
                key={key}
                data-testid={`calendar-day-${key}`}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const transferId = e.dataTransfer?.getData("text/plain");
                  void handleDropOnDate(key, transferId);
                }}
                style={{
                  minHeight: "96px",
                  padding: "6px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: inCurrentMonth ? theme.colors.surface : theme.colors.background,
                  opacity: inCurrentMonth ? 1 : 0.65,
                  display: "flex",
                  flexDirection: "column",
                  gap: "4px",
                }}
              >
                <div style={{ fontSize: "0.76rem", fontWeight: 700, color: theme.colors.textMuted }}>
                  {day.getUTCDate()}
                </div>
                {dayPosts.map((post) => {
                  const badge = getStatusBadge(post.status);
                  const canDrag = post.status !== "published" && post.status !== "cancelled";
                  return (
                    <button
                      key={post.id}
                      type="button"
                      draggable={canDrag}
                      data-testid={`calendar-entry-${post.id}`}
                      onDragStart={(e) => {
                        setDraggedPostId(post.id);
                        e.dataTransfer?.setData("text/plain", post.id);
                      }}
                      onClick={() => openEntryModal(post)}
                      style={{
                        textAlign: "left",
                        padding: "4px 6px",
                        borderRadius: "4px",
                        border: `1px solid ${badge.border}`,
                        backgroundColor: badge.bg,
                        color: badge.color,
                        fontSize: "0.74rem",
                        cursor: "pointer",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                      title={`${post.platform} (${badge.label}): ${post.prepared_caption}`}
                    >
                      <strong>{post.platform.toUpperCase()}</strong> &middot; {badge.label}
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>
      )}

      {viewMode === "week" && (
        <div
          data-testid="calendar-week-grid"
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(7, minmax(0, 1fr))",
            gap: "8px",
          }}
        >
          {weekDays.map((day) => {
            const key = toDateKey(day);
            const dayPosts = postsByDate.get(key) ?? [];
            const headerLabel = day.toLocaleDateString("en-US", {
              weekday: "short",
              month: "short",
              day: "numeric",
              timeZone: "UTC",
            });
            return (
              <div
                key={key}
                data-testid={`calendar-week-day-${key}`}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const transferId = e.dataTransfer?.getData("text/plain");
                  void handleDropOnDate(key, transferId);
                }}
                style={{
                  minHeight: "160px",
                  padding: "8px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                  display: "flex",
                  flexDirection: "column",
                  gap: "6px",
                }}
              >
                <div style={{ fontSize: "0.78rem", fontWeight: 700, color: theme.colors.primary }}>
                  {headerLabel}
                </div>
                {dayPosts.map((post) => {
                  const badge = getStatusBadge(post.status);
                  const canDrag = post.status !== "published" && post.status !== "cancelled";
                  return (
                    <button
                      key={post.id}
                      type="button"
                      draggable={canDrag}
                      data-testid={`calendar-entry-${post.id}`}
                      onDragStart={(e) => {
                        setDraggedPostId(post.id);
                        e.dataTransfer?.setData("text/plain", post.id);
                      }}
                      onClick={() => openEntryModal(post)}
                      style={{
                        textAlign: "left",
                        padding: "6px 8px",
                        borderRadius: "4px",
                        border: `1px solid ${badge.border}`,
                        backgroundColor: badge.bg,
                        color: badge.color,
                        fontSize: "0.78rem",
                        cursor: "pointer",
                        display: "flex",
                        flexDirection: "column",
                        gap: "2px",
                      }}
                    >
                      <span style={{ fontWeight: 700 }}>
                        {post.platform.toUpperCase()} &middot; {badge.label}
                      </span>
                      <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {post.prepared_caption}
                      </span>
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>
      )}

      {viewMode === "list" && (
        <div data-testid="publishing-history-list" style={{ display: "grid", gap: "12px" }}>
          <h3 style={{ margin: 0, fontSize: "1.05rem", color: theme.colors.primary }}>
            Publishing History &amp; Approval Queue
          </h3>
          {loading && (
            <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.88rem" }}>
              Loading publishing history...
            </p>
          )}
          {!loading && filteredPosts.length === 0 && (
            <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.88rem" }}>
              No posts match the current filters.
            </p>
          )}
          {filteredPosts.map((post) => {
            const badge = getStatusBadge(post.status);
            return (
              <article
                key={post.id}
                data-testid={`post-card-${post.id}`}
                style={{
                  padding: "16px",
                  borderRadius: theme.radii.md,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                  display: "flex",
                  flexDirection: "column",
                  gap: "8px",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    flexWrap: "wrap",
                    gap: "8px",
                  }}
                >
                  <div>
                    <strong style={{ color: theme.colors.primary }}>
                      {post.platform.toUpperCase()} &middot;{" "}
                      {post.account_display_name || post.account_handle}
                    </strong>
                    <span
                      data-testid={`post-status-${post.id}`}
                      style={{
                        marginLeft: "10px",
                        fontSize: "0.78rem",
                        padding: "2px 8px",
                        borderRadius: "999px",
                        backgroundColor: badge.bg,
                        border: `1px solid ${badge.border}`,
                        color: badge.color,
                      }}
                    >
                      {post.status} ({badge.label})
                    </span>
                  </div>
                  <div style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
                    {post.scheduled_for
                      ? `Scheduled: ${new Date(post.scheduled_for).toISOString().slice(0, 16).replace("T", " ")} UTC · `
                      : ""}
                    Approval: {post.approval_status} &middot; Attempts: {post.attempt_count}
                  </div>
                </div>

                <p style={{ margin: 0, fontSize: "0.88rem", color: theme.colors.text }}>
                  {post.prepared_caption}
                </p>
                <div style={{ fontSize: "0.8rem", color: theme.colors.accent }}>
                  {post.prepared_hashtags.join(" ")}
                </div>
                <div style={{ fontSize: "0.78rem", color: theme.colors.textMuted }}>
                  Thumbnail: {String(post.prepared_thumbnail?.title_overlay || "")} (
                  {String(post.prepared_thumbnail?.width || 0)}x
                  {String(post.prepared_thumbnail?.height || 0)}) &middot; Capabilities:{" "}
                  {post.capabilities_used.join(", ")}
                </div>

                {post.platform_response && Object.keys(post.platform_response).length > 0 && (
                  <div
                    data-testid={`post-platform-response-${post.id}`}
                    style={{
                      fontSize: "0.78rem",
                      padding: "8px 10px",
                      borderRadius: theme.radii.sm,
                      backgroundColor: theme.colors.background,
                      border: `1px solid ${theme.colors.border}`,
                      color: theme.colors.textMuted,
                    }}
                  >
                    Platform Response: HTTP {String(post.platform_response.http_status || "")}{" "}
                    &middot; {String(post.platform_response.status || "")}{" "}
                    {post.platform_post_url ? `(${post.platform_post_url})` : ""}
                    {post.error_message ? ` — ${post.error_message}` : ""}
                  </div>
                )}

                <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", marginTop: "4px" }}>
                  {post.requires_approval && post.status === "pending_approval" && (
                    <>
                      <button
                        type="button"
                        data-testid={`approve-publish-${post.id}`}
                        onClick={() => void onApproveAndPublish(post.id, true, true)}
                        style={{
                          padding: "7px 14px",
                          borderRadius: theme.radii.sm,
                          border: "none",
                          backgroundColor: theme.colors.primary,
                          color: "#FFFFFF",
                          fontWeight: 600,
                          cursor: "pointer",
                          fontSize: "0.82rem",
                        }}
                      >
                        Approve &amp; Publish
                      </button>
                      <button
                        type="button"
                        data-testid={`approve-schedule-${post.id}`}
                        onClick={() => void onApproveAndPublish(post.id, true, false)}
                        style={{
                          padding: "7px 14px",
                          borderRadius: theme.radii.sm,
                          border: `1px solid ${theme.colors.primary}`,
                          backgroundColor: theme.colors.surface,
                          color: theme.colors.primary,
                          fontWeight: 600,
                          cursor: "pointer",
                          fontSize: "0.82rem",
                        }}
                      >
                        Approve &amp; Schedule
                      </button>
                      <button
                        type="button"
                        data-testid={`reject-publish-${post.id}`}
                        onClick={() => void onApproveAndPublish(post.id, false, true)}
                        style={{
                          padding: "7px 14px",
                          borderRadius: theme.radii.sm,
                          border: `1px solid ${theme.colors.border}`,
                          backgroundColor: theme.colors.surface,
                          color: theme.colors.text,
                          cursor: "pointer",
                          fontSize: "0.82rem",
                        }}
                      >
                        Reject
                      </button>
                    </>
                  )}
                  {post.status === "scheduled" && (
                    <button
                      type="button"
                      data-testid={`publish-now-${post.id}`}
                      onClick={() => void onApproveAndPublish(post.id, true, true)}
                      style={{
                        padding: "7px 14px",
                        borderRadius: theme.radii.sm,
                        border: "none",
                        backgroundColor: theme.colors.primary,
                        color: "#FFFFFF",
                        fontWeight: 600,
                        cursor: "pointer",
                        fontSize: "0.82rem",
                      }}
                    >
                      Publish Now
                    </button>
                  )}
                  {post.retry_available && (
                    <button
                      type="button"
                      data-testid={`retry-publish-${post.id}`}
                      onClick={() => void onRetry(post.id)}
                      style={{
                        padding: "7px 14px",
                        borderRadius: theme.radii.sm,
                        border: "1px solid #F59E0B",
                        backgroundColor: "#FFFBEB",
                        color: "#92400E",
                        fontWeight: 600,
                        cursor: "pointer",
                        fontSize: "0.82rem",
                      }}
                    >
                      Retry Publish
                    </button>
                  )}
                  <button
                    type="button"
                    data-testid={`open-calendar-entry-${post.id}`}
                    onClick={() => openEntryModal(post)}
                    style={{
                      padding: "7px 14px",
                      borderRadius: theme.radii.sm,
                      border: `1px solid ${theme.colors.border}`,
                      backgroundColor: theme.colors.background,
                      color: theme.colors.text,
                      cursor: "pointer",
                      fontSize: "0.82rem",
                    }}
                  >
                    Details &amp; Reschedule
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {selectedPost && (
        <div
          role="dialog"
          aria-modal="true"
          data-testid="calendar-entry-modal"
          style={{
            padding: "16px",
            borderRadius: theme.radii.md,
            border: `1px solid ${theme.colors.primary}`,
            backgroundColor: theme.colors.surface,
            display: "flex",
            flexDirection: "column",
            gap: "12px",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ color: theme.colors.primary }}>
              {selectedPost.platform.toUpperCase()} Calendar Entry &middot;{" "}
              {getStatusBadge(selectedPost.status).label}
            </strong>
            <button
              type="button"
              data-testid="calendar-modal-close"
              onClick={() => setSelectedPostId(null)}
              style={{
                padding: "4px 10px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.background,
                cursor: "pointer",
                fontSize: "0.8rem",
              }}
            >
              Close
            </button>
          </div>

          <p style={{ margin: 0, fontSize: "0.88rem", color: theme.colors.text }}>
            {selectedPost.prepared_caption}
          </p>

          {selectedPost.status === "failed" && (
            <div
              data-testid="calendar-entry-error"
              style={{
                padding: "10px 12px",
                borderRadius: theme.radii.sm,
                backgroundColor: "#FEF2F2",
                border: "1px solid #FECACA",
                color: "#991B1B",
                fontSize: "0.84rem",
                display: "flex",
                flexDirection: "column",
                gap: "6px",
              }}
            >
              <div>
                <strong>Publish Failure:</strong>{" "}
                {selectedPost.error_message || "Platform publish request failed."}
              </div>
              <div>
                Attempts: {selectedPost.attempt_count} &middot; HTTP{" "}
                {String(selectedPost.platform_response?.http_status || "N/A")}
              </div>
              {selectedPost.retry_available && (
                <div>
                  <button
                    type="button"
                    data-testid="calendar-modal-retry-btn"
                    onClick={() => void onRetry(selectedPost.id)}
                    style={{
                      padding: "6px 12px",
                      borderRadius: theme.radii.sm,
                      border: "1px solid #F59E0B",
                      backgroundColor: "#FFFBEB",
                      color: "#92400E",
                      fontWeight: 600,
                      cursor: "pointer",
                      fontSize: "0.82rem",
                    }}
                  >
                    Retry Publish
                  </button>
                </div>
              )}
            </div>
          )}

          {selectedPost.status !== "published" && selectedPost.status !== "cancelled" && (
            <div style={{ display: "flex", gap: "8px", alignItems: "flex-end", flexWrap: "wrap" }}>
              <label style={{ fontSize: "0.8rem", color: theme.colors.textMuted, display: "flex", flexDirection: "column", gap: "4px" }}>
                Reschedule For (UTC)
                <input
                  type="datetime-local"
                  data-testid="calendar-reschedule-input"
                  value={rescheduleInput}
                  onChange={(e) => setRescheduleInput(e.target.value)}
                  style={{
                    padding: "7px 10px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: theme.colors.background,
                    color: theme.colors.text,
                    fontSize: "0.84rem",
                  }}
                />
              </label>
              <button
                type="button"
                data-testid="calendar-reschedule-submit"
                onClick={() => void handleRescheduleSubmit()}
                style={{
                  padding: "8px 14px",
                  borderRadius: theme.radii.sm,
                  border: "none",
                  backgroundColor: theme.colors.primary,
                  color: "#FFFFFF",
                  fontWeight: 600,
                  cursor: "pointer",
                  fontSize: "0.82rem",
                }}
              >
                Save Schedule
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
