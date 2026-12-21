"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import type { SocialAccountItem } from "@/components/SocialAccountsPanel";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

interface VideoJobSummary {
  id: string;
  title: string;
  status: string;
  validation_status: string;
  aspect_ratios: string[];
}

export interface SocialPostItem {
  id: string;
  workspace_id: string;
  video_job_id: string;
  social_account_id: string;
  account_handle: string | null;
  account_display_name: string | null;
  platform: "youtube" | "instagram" | "linkedin";
  status: "pending_approval" | "scheduled" | "publishing" | "published" | "failed" | "cancelled";
  approval_status: "pending_approval" | "approved" | "rejected";
  requires_approval: boolean;
  retry_available: boolean;
  scheduled_for: string | null;
  approved_at: string | null;
  published_at: string | null;
  prepared_caption: string;
  prepared_hashtags: string[];
  prepared_thumbnail: Record<string, unknown>;
  compatibility_report: Record<string, unknown>;
  capabilities_used: string[];
  attempt_count: number;
  platform_post_id: string | null;
  platform_post_url: string | null;
  platform_response: Record<string, unknown>;
  error_message: string | null;
}

const inputStyle: React.CSSProperties = {
  width: "100%",
  padding: "8px 12px",
  borderRadius: theme.radii.sm,
  border: `1px solid ${theme.colors.border}`,
  backgroundColor: theme.colors.surface,
  color: theme.colors.text,
  fontSize: "0.9rem",
};

const labelStyle: React.CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: "6px",
  fontSize: "0.82rem",
  fontWeight: 600,
  color: theme.colors.textMuted,
};

export function PublishingPanel() {
  const [token, setToken] = useState<string | null>(null);
  const [videos, setVideos] = useState<VideoJobSummary[]>([]);
  const [accounts, setAccounts] = useState<SocialAccountItem[]>([]);
  const [posts, setPosts] = useState<SocialPostItem[]>([]);
  const [selectedVideoId, setSelectedVideoId] = useState("");
  const [selectedAccountId, setSelectedAccountId] = useState("");
  const [captionOverride, setCaptionOverride] = useState("");
  const [thumbnailTitle, setThumbnailTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (typeof window !== "undefined") {
      setToken(window.localStorage.getItem(TOKEN_STORAGE_KEY));
    }
  }, []);

  const authHeaders = useCallback((): Record<string, string> => {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    return headers;
  }, [token]);

  const loadAll = useCallback(async () => {
    if (!token) {
      setVideos([]);
      setAccounts([]);
      setPosts([]);
      return;
    }
    setLoading(true);
    try {
      const [vidRes, accRes, histRes] = await Promise.all([
        fetch("/api/v1/videos", { headers: authHeaders() }),
        fetch("/api/v1/social/accounts", { headers: authHeaders() }),
        fetch("/api/v1/posts/history", { headers: authHeaders() }),
      ]);

      if (vidRes.ok) {
        const vidData: VideoJobSummary[] = await vidRes.json();
        const completed = vidData.filter(
          (v) => v.status === "completed" && v.validation_status === "passed"
        );
        setVideos(completed);
        if (completed[0]) {
          const firstVideoId = completed[0].id;
          setSelectedVideoId((prev) => prev || firstVideoId);
        }
      }
      if (accRes.ok) {
        const accData: SocialAccountItem[] = await accRes.json();
        setAccounts(accData);
        if (accData[0]) {
          const firstAccountId = accData[0].id;
          setSelectedAccountId((prev) => prev || firstAccountId);
        }
      }
      if (histRes.ok) {
        const histData: SocialPostItem[] = await histRes.json();
        setPosts(histData);
      }
    } catch {
      setError("Failed to load publishing workspace.");
    } finally {
      setLoading(false);
    }
  }, [token, authHeaders]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSchedule(e: FormEvent) {
    e.preventDefault();
    if (!token) {
      setError("Sign in on Settings to schedule posts.");
      return;
    }
    setError(null);
    setMessage(null);

    const res = await fetch("/api/v1/posts/schedule", {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        video_job_id: selectedVideoId,
        social_account_id: selectedAccountId,
        caption_override: captionOverride || undefined,
        thumbnail_title: thumbnailTitle || undefined,
      }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(body?.error?.message || "Publishing Agent compatibility check failed.");
      return;
    }
    setCaptionOverride("");
    setThumbnailTitle("");
    setMessage(
      `Publishing Agent prepared ${body.platform} post. Explicit approval required before publishing.`
    );
    await loadAll();
  }

  async function handleApproveAndPublish(postId: string, approved: boolean) {
    setError(null);
    setMessage(null);
    const res = await fetch(`/api/v1/posts/${postId}/publish`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ approved }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(body?.error?.message || "Failed to publish post.");
      return;
    }
    setMessage(
      approved
        ? `Post status: ${body.status}.`
        : "Post rejected during human review and cancelled."
    );
    await loadAll();
  }

  async function handleRetry(postId: string) {
    setError(null);
    setMessage(null);
    const res = await fetch(`/api/v1/posts/${postId}/retry`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ simulate_publish_failure: false }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(body?.error?.message || "Failed to retry publish.");
      return;
    }
    setMessage(`Retry result: ${body.status} (attempt #${body.attempt_count}).`);
    await loadAll();
  }

  return (
    <section
      data-testid="publishing-panel"
      style={{ display: "flex", flexDirection: "column", gap: "20px" }}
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
          Publishing Agent &amp; Approval Queue
        </h2>
        <p style={{ margin: "6px 0 0", fontSize: "0.9rem", color: theme.colors.textMuted }}>
          Prepare platform-specific captions, hashtags, and thumbnails, review compatibility, and
          explicitly approve before publishing.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          data-testid="publishing-error"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#FEF2F2",
            border: "1px solid #FECACA",
            color: "#991B1B",
            fontSize: "0.88rem",
          }}
        >
          {error}
        </div>
      )}

      {message && (
        <div
          data-testid="publishing-message"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#ECFDF5",
            border: "1px solid #A7F3D0",
            color: "#065F46",
            fontSize: "0.88rem",
          }}
        >
          {message}
        </div>
      )}

      <form
        onSubmit={handleSchedule}
        data-testid="schedule-post-form"
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
          gap: "12px",
          padding: "16px",
          borderRadius: theme.radii.md,
          border: `1px solid ${theme.colors.border}`,
          backgroundColor: theme.colors.background,
        }}
      >
        <label style={labelStyle}>
          Approved Video
          <select
            data-testid="publish-video-select"
            value={selectedVideoId}
            onChange={(e) => setSelectedVideoId(e.target.value)}
            required
            style={inputStyle}
          >
            <option value="">Select validated video...</option>
            {videos.map((v) => (
              <option key={v.id} value={v.id}>
                {v.title} ({v.aspect_ratios.join(", ")})
              </option>
            ))}
          </select>
        </label>

        <label style={labelStyle}>
          Connected Social Account
          <select
            data-testid="publish-account-select"
            value={selectedAccountId}
            onChange={(e) => setSelectedAccountId(e.target.value)}
            required
            style={inputStyle}
          >
            <option value="">Select social account...</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.display_name} ({a.platform})
              </option>
            ))}
          </select>
        </label>

        <label style={labelStyle}>
          Thumbnail Title (Optional)
          <input
            data-testid="publish-thumbnail-title-input"
            type="text"
            placeholder="Custom thumbnail headline"
            value={thumbnailTitle}
            onChange={(e) => setThumbnailTitle(e.target.value)}
            style={inputStyle}
          />
        </label>

        <label style={labelStyle}>
          Caption Override (Optional)
          <input
            data-testid="publish-caption-input"
            type="text"
            placeholder="Leave blank for Agent-generated caption"
            value={captionOverride}
            onChange={(e) => setCaptionOverride(e.target.value)}
            style={inputStyle}
          />
        </label>

        <div style={{ display: "flex", alignItems: "flex-end" }}>
          <button
            type="submit"
            data-testid="schedule-post-button"
            disabled={!selectedVideoId || !selectedAccountId}
            style={{
              padding: "9px 16px",
              borderRadius: theme.radii.sm,
              border: "none",
              backgroundColor: theme.colors.primary,
              color: "#FFFFFF",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Prepare &amp; Schedule Post
          </button>
        </div>
      </form>

      <div data-testid="publishing-history-list" style={{ display: "grid", gap: "12px" }}>
        <h3 style={{ margin: 0, fontSize: "1.05rem", color: theme.colors.primary }}>
          Publishing History &amp; Approval Queue
        </h3>
        {loading && (
          <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.88rem" }}>
            Loading publishing history...
          </p>
        )}
        {!loading && posts.length === 0 && (
          <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.88rem" }}>
            No posts prepared or published yet.
          </p>
        )}
        {posts.map((post) => (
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
                  {post.platform.toUpperCase()} &middot; {post.account_display_name || post.account_handle}
                </strong>
                <span
                  data-testid={`post-status-${post.id}`}
                  style={{
                    marginLeft: "10px",
                    fontSize: "0.78rem",
                    padding: "2px 8px",
                    borderRadius: "999px",
                    backgroundColor: theme.colors.background,
                    border: `1px solid ${theme.colors.border}`,
                  }}
                >
                  {post.status}
                </span>
              </div>
              <div style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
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
                Platform Response: HTTP {String(post.platform_response.http_status || "")} &middot;{" "}
                {String(post.platform_response.status || "")}{" "}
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
                    onClick={() => void handleApproveAndPublish(post.id, true)}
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
                    data-testid={`reject-publish-${post.id}`}
                    onClick={() => void handleApproveAndPublish(post.id, false)}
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
              {post.retry_available && (
                <button
                  type="button"
                  data-testid={`retry-publish-${post.id}`}
                  onClick={() => void handleRetry(post.id)}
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
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
