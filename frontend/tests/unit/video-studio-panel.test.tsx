import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VideoStudioPanel } from "@/components/VideoStudioPanel";

describe("VideoStudioPanel", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders auth prompt when not signed in", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => null,
      setItem: () => undefined,
      removeItem: () => undefined,
    });
    render(<VideoStudioPanel />);
    expect(screen.getByTestId("video-auth-prompt")).toBeTruthy();
  });

  it("generates video, displays scene plan, previews, and exports MP4", async () => {
    vi.stubGlobal("localStorage", {
      getItem: () => "test-jwt",
      setItem: () => undefined,
      removeItem: () => undefined,
    });

    const script = {
      id: "scr-1",
      title: "Agentic Runtime Script",
      language: "en",
      duration_seconds: 120,
      status: "ready",
    };

    const completedJob = {
      id: "vid-1",
      workspace_id: "ws-1",
      script_id: "scr-1",
      title: "Agentic Runtime Script — Video",
      status: "completed",
      render_provider: "template",
      aspect_ratios: ["16:9", "9:16", "1:1"],
      scene_plan: [
        {
          scene_number: 1,
          title: "Hook & Intro",
          narration: "Welcome",
          visual_instructions: "Studio",
          duration_seconds: 30,
          start_time_seconds: 0,
          end_time_seconds: 30,
          transition: "crossfade",
          asset_type: "licensed_stock_video",
          asset_title: "Developer workstation",
          asset_source_provider: "pexels_cc0",
          asset_license_type: "Pexels-Free-License",
          copyright_cleared: true,
        },
      ],
      render_outputs: [
        {
          aspect_ratio: "16:9",
          width: 1920,
          height: 1080,
          storage_key: "videos/ws-1/vid-1/16x9.mp4",
          filename: "discoverx-vid-1-16x9.mp4",
          size_bytes: 1024,
          sha256: "abc123",
          duration_seconds: 30,
          codec: "h264/aac",
          content_type: "video/mp4",
        },
      ],
      validation_status: "passed",
      validation_checks: [
        { name: "mp4_container_integrity", passed: true, detail: "Validated 1 MP4 container(s)" },
      ],
      error_message: null,
      total_duration_seconds: 30,
      model_name: "template-renderer-v1",
      subtitles_vtt: "WEBVTT\n\n00:00:00.000 --> 00:00:30.000\nWelcome",
      can_cancel: false,
      can_rerun: true,
      created_at: "2026-12-21T17:00:00Z",
      completed_at: "2026-12-21T17:00:05Z",
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.startsWith("/api/v1/content/scripts")) {
        return new Response(JSON.stringify([script]), { status: 200 });
      }
      if (url.startsWith("/api/v1/videos?limit=")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/v1/videos/generate" && init?.method === "POST") {
        return new Response(JSON.stringify(completedJob), { status: 202 });
      }
      if (url === "/api/v1/videos/vid-1/preview") {
        return new Response(
          JSON.stringify({
            job_id: "vid-1",
            title: completedJob.title,
            status: "completed",
            render_provider: "template",
            total_duration_seconds: 30,
            render_outputs: completedJob.render_outputs,
            subtitles_vtt: completedJob.subtitles_vtt,
            stream_urls: { "16:9": "/api/v1/videos/vid-1/download?aspect_ratio=16:9" },
          }),
          { status: 200 }
        );
      }
      if (url === "/api/v1/videos/vid-1/export" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            job_id: "vid-1",
            aspect_ratio: "16:9",
            filename: "discoverx-vid-1-16x9.mp4",
            content_type: "video/mp4",
            size_bytes: 1024,
            sha256: "abc123",
            download_url: "/api/v1/videos/vid-1/download?aspect_ratio=16:9",
            exported_at: "2026-12-21T17:00:10Z",
          }),
          { status: 200 }
        );
      }
      return new Response("Not Found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<VideoStudioPanel />);

    await waitFor(() => {
      const select = screen.getByTestId("video-script-select") as HTMLSelectElement;
      expect(select.value).toBe("scr-1");
    });

    fireEvent.click(screen.getByTestId("video-generate-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("video-job-detail")).toBeTruthy();
      expect(screen.getByTestId("video-job-status").textContent).toBe("completed");
      expect(screen.getByTestId("video-validation-status").textContent).toBe("passed");
    });

    fireEvent.click(screen.getByTestId("video-preview-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("video-preview-player")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("video-export-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("video-export-receipt").textContent).toContain(
        "discoverx-vid-1-16x9.mp4"
      );
    });
  });
});
