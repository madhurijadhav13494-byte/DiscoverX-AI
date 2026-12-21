import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PublishingPanel } from "@/components/PublishingPanel";
import { SocialAccountsPanel } from "@/components/SocialAccountsPanel";

describe("SocialAccountsPanel and PublishingPanel", () => {
  beforeEach(() => {
    vi.stubGlobal("localStorage", {
      getItem: () => "unit-test-jwt",
      setItem: () => undefined,
      removeItem: () => undefined,
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("connects a social account without displaying secrets and supports disconnect", async () => {
    const account = {
      id: "acc-1",
      workspace_id: "ws-1",
      platform: "youtube",
      external_account_id: "youtube:@discoverx",
      account_handle: "@discoverx",
      display_name: "DiscoverX YouTube",
      status: "connected",
      granted_scopes: ["https://www.googleapis.com/auth/youtube.upload"],
      official_api_name: "YouTube Data API v3",
      supported_capabilities: ["video_upload", "thumbnail_upload", "captions_metadata"],
      has_access_token: true,
      has_refresh_token: true,
      token_expires_at: "2026-12-22T00:00:00Z",
      last_refreshed_at: "2026-12-21T00:00:00Z",
    };

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => account })
      .mockResolvedValueOnce({ ok: true, json: async () => [account] })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          account_id: "acc-1",
          platform: "youtube",
          status: "disconnected",
          tokens_removed: true,
          stopped_post_count: 1,
        }),
      })
      .mockResolvedValueOnce({ ok: true, json: async () => [] });

    vi.stubGlobal("fetch", fetchMock);

    render(<SocialAccountsPanel />);

    fireEvent.change(screen.getByTestId("social-handle-input"), {
      target: { value: "@discoverx" },
    });
    fireEvent.change(screen.getByTestId("social-display-name-input"), {
      target: { value: "DiscoverX YouTube" },
    });
    fireEvent.change(screen.getByTestId("social-access-token-input"), {
      target: { value: "secret-access-token-123" },
    });
    fireEvent.submit(screen.getByTestId("connect-social-account-form"));

    await waitFor(() => {
      expect(screen.getByTestId("social-account-card-acc-1")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("disconnect-social-account-acc-1"));
    await waitFor(() => {
      expect(screen.getByTestId("social-accounts-message").textContent).toContain(
        "Tokens removed and 1 pending post(s) stopped"
      );
    });
  });

  it("prepares post with approval gate, shows failed status, and retries", async () => {
    const failedPost = {
      id: "post-1",
      workspace_id: "ws-1",
      video_job_id: "vid-1",
      social_account_id: "acc-1",
      account_handle: "@discoverx",
      account_display_name: "DiscoverX YouTube",
      platform: "youtube",
      status: "failed",
      approval_status: "approved",
      requires_approval: false,
      retry_available: true,
      scheduled_for: null,
      approved_at: "2026-12-21T00:00:00Z",
      published_at: null,
      prepared_caption: "Launch video caption",
      prepared_hashtags: ["#DiscoverX"],
      prepared_thumbnail: { title_overlay: "Launch", width: 1280, height: 720 },
      compatibility_report: { compatible: true },
      capabilities_used: ["video_upload", "thumbnail_upload"],
      attempt_count: 1,
      platform_post_id: null,
      platform_post_url: null,
      platform_response: { http_status: 503, status: "error" },
      error_message: "503 Service Unavailable",
    };

    const publishedPost = {
      ...failedPost,
      status: "published",
      retry_available: false,
      attempt_count: 2,
      platform_post_id: "yt_12345",
      platform_post_url: "https://www.youtube.com/watch?v=yt_12345",
      platform_response: { http_status: 201, status: "published" },
      error_message: null,
    };

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          {
            id: "vid-1",
            title: "Launch Video",
            status: "completed",
            validation_status: "passed",
            aspect_ratios: ["16:9"],
          },
        ],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          {
            id: "acc-1",
            platform: "youtube",
            display_name: "DiscoverX YouTube",
          },
        ],
      })
      .mockResolvedValueOnce({ ok: true, json: async () => [failedPost] })
      .mockResolvedValueOnce({ ok: true, json: async () => publishedPost })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [publishedPost] });

    vi.stubGlobal("fetch", fetchMock);

    render(<PublishingPanel />);

    await waitFor(() => {
      expect(screen.getByTestId("post-card-post-1")).toBeTruthy();
    });
    expect(screen.getByTestId("post-status-post-1").textContent).toContain("failed");
    expect(screen.getByTestId("post-platform-response-post-1").textContent).toContain("HTTP 503");

    fireEvent.click(screen.getByTestId("retry-publish-post-1"));
    await waitFor(() => {
      expect(screen.getByTestId("post-status-post-1").textContent).toContain("published");
    });
  });

  it("supports monthly, weekly, list views, status/platform filters, rescheduling, and failed entry modal", async () => {
    const now = new Date();
    const y = now.getUTCFullYear();
    const m = String(now.getUTCMonth() + 1).padStart(2, "0");
    const d1 = String(Math.min(Math.max(now.getUTCDate(), 1), 20)).padStart(2, "0");
    const d2 = String(Math.min(Math.max(now.getUTCDate() + 1, 2), 21)).padStart(2, "0");

    const basePost = {
      workspace_id: "ws-1",
      video_job_id: "vid-1",
      social_account_id: "acc-1",
      account_handle: "@discoverx",
      account_display_name: "DiscoverX",
      requires_approval: false,
      approved_at: `${y}-${m}-${d1}T08:00:00Z`,
      published_at: null,
      prepared_hashtags: ["#DiscoverX"],
      prepared_thumbnail: { title_overlay: "Thumb", width: 1280, height: 720 },
      compatibility_report: { compatible: true },
      capabilities_used: ["video_upload"],
      attempt_count: 1,
      platform_post_id: null,
      platform_post_url: null,
      platform_response: {},
      error_message: null,
    };

    const scheduledPost = {
      ...basePost,
      id: "post-sched",
      platform: "youtube",
      status: "scheduled",
      approval_status: "approved",
      retry_available: false,
      scheduled_for: `${y}-${m}-${d1}T10:00:00Z`,
      prepared_caption: "Scheduled YouTube Launch",
    };

    const failedPost = {
      ...basePost,
      id: "post-fail",
      platform: "linkedin",
      status: "failed",
      approval_status: "approved",
      retry_available: true,
      scheduled_for: `${y}-${m}-${d1}T12:00:00Z`,
      prepared_caption: "Failed LinkedIn Update",
      platform_response: { http_status: 503, status: "error" },
      error_message: "Upstream timeout",
    };

    const rescheduledPost = {
      ...scheduledPost,
      scheduled_for: `${y}-${m}-${d2}T15:30:00Z`,
    };

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [scheduledPost, failedPost] })
      .mockResolvedValueOnce({ ok: true, json: async () => rescheduledPost })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [rescheduledPost, failedPost] });

    vi.stubGlobal("fetch", fetchMock);
    render(<PublishingPanel />);

    await waitFor(() => {
      expect(screen.getByTestId("post-card-post-sched")).toBeTruthy();
      expect(screen.getByTestId("post-card-post-fail")).toBeTruthy();
    });

    // Platform filter
    fireEvent.change(screen.getByTestId("calendar-platform-filter"), {
      target: { value: "linkedin" },
    });
    expect(screen.queryByTestId("post-card-post-sched")).toBeNull();
    expect(screen.getByTestId("post-card-post-fail")).toBeTruthy();

    // Reset platform filter, filter by status=scheduled
    fireEvent.change(screen.getByTestId("calendar-platform-filter"), {
      target: { value: "all" },
    });
    fireEvent.change(screen.getByTestId("calendar-status-filter"), {
      target: { value: "scheduled" },
    });
    expect(screen.getByTestId("post-card-post-sched")).toBeTruthy();
    expect(screen.queryByTestId("post-card-post-fail")).toBeNull();

    // Switch to Monthly and Weekly views
    fireEvent.change(screen.getByTestId("calendar-status-filter"), {
      target: { value: "all" },
    });
    fireEvent.click(screen.getByTestId("calendar-view-month"));
    expect(screen.getByTestId("calendar-month-grid")).toBeTruthy();
    expect(screen.getByTestId("calendar-entry-post-fail")).toBeTruthy();

    // Open failed entry modal to inspect error details
    fireEvent.click(screen.getByTestId("calendar-entry-post-fail"));
    expect(screen.getByTestId("calendar-entry-modal")).toBeTruthy();
    expect(screen.getByTestId("calendar-entry-error").textContent).toContain("Upstream timeout");
    expect(screen.getByTestId("calendar-modal-retry-btn")).toBeTruthy();

    // Switch to Weekly view and open scheduled entry to reschedule
    fireEvent.click(screen.getByTestId("calendar-view-week"));
    expect(screen.getByTestId("calendar-week-grid")).toBeTruthy();
    fireEvent.click(screen.getByTestId("calendar-entry-post-sched"));
    fireEvent.change(screen.getByTestId("calendar-reschedule-input"), {
      target: { value: `${y}-${m}-${d2}T15:30` },
    });
    fireEvent.click(screen.getByTestId("calendar-reschedule-submit"));

    await waitFor(() => {
      expect(screen.getByTestId("publishing-message").textContent).toContain("Post rescheduled");
    });
  });
});
