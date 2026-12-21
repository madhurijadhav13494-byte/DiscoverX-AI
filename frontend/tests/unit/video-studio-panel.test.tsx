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

  it("supports timeline selection, scene text/image editing, audio/subtitles/branding/ratio, and save", async () => {
    vi.stubGlobal("localStorage", {
      getItem: () => "test-jwt",
      setItem: () => undefined,
      removeItem: () => undefined,
    });

    const initialJob = {
      id: "vid-edit-1",
      workspace_id: "ws-1",
      script_id: "scr-1",
      title: "Editable Video",
      status: "completed",
      render_provider: "template",
      aspect_ratios: ["16:9"],
      branding_config: {
        brand_name: "DiscoverX Studio",
        primary_color: "#1D4ED8",
        watermark_text: "DiscoverX AI",
        include_subtitles: true,
        include_background_audio: true,
        background_audio_track: "ambient-tech-pulse-cc0",
        background_audio_volume: 35,
        voice_profile: "neural-en-studio",
        voiceover_volume: 100,
        voiceover_speed: 1.0,
      },
      scene_plan: [
        {
          scene_number: 1,
          title: "Hook & Intro",
          narration: "Initial narration",
          visual_instructions: "Studio",
          duration_seconds: 20,
          start_time_seconds: 0,
          end_time_seconds: 20,
          transition: "crossfade",
          asset_type: "licensed_stock_video",
          asset_title: "Developer workstation",
          asset_source_provider: "pexels_cc0",
          asset_license_type: "Pexels-Free-License",
          asset_media_url: "https://assets.discoverx.ai/licensed/pexels-tech-001.mp4",
          copyright_cleared: true,
        },
        {
          scene_number: 2,
          title: "Conclusion",
          narration: "Subscribe now",
          visual_instructions: "CTA",
          duration_seconds: 15,
          start_time_seconds: 20,
          end_time_seconds: 35,
          transition: "slide_left",
          asset_type: "licensed_stock_video",
          asset_title: "CTA motion",
          asset_source_provider: "pexels_cc0",
          asset_license_type: "Pexels-Free-License",
          asset_media_url: "https://assets.discoverx.ai/licensed/pexels-cta-004.mp4",
          copyright_cleared: true,
        },
      ],
      render_outputs: [
        {
          aspect_ratio: "16:9",
          width: 1920,
          height: 1080,
          storage_key: "videos/ws-1/vid-edit-1/16x9.mp4",
          filename: "discoverx-vid-edit-16x9.mp4",
          size_bytes: 1024,
          sha256: "abc123",
          duration_seconds: 35,
          codec: "h264/aac",
          content_type: "video/mp4",
        },
      ],
      validation_status: "passed",
      validation_checks: [
        { name: "mp4_container_integrity", passed: true, detail: "Validated 1 MP4 container(s)" },
      ],
      error_message: null,
      total_duration_seconds: 35,
      model_name: "template-renderer-v1",
      subtitles_vtt: "WEBVTT\n\n00:00:00.000 --> 00:00:20.000\nInitial narration",
      can_cancel: false,
      can_rerun: true,
      created_at: "2026-12-21T17:00:00Z",
      completed_at: "2026-12-21T17:00:05Z",
    };

    const capturedBodies: Array<{ aspect_ratios?: string[] }> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.startsWith("/api/v1/content/scripts")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.startsWith("/api/v1/videos?limit=")) {
        return new Response(JSON.stringify([initialJob]), { status: 200 });
      }
      if (url === "/api/v1/videos/catalog") {
        return new Response(
          JSON.stringify([
            {
              external_asset_id: "unsplash-arch-002",
              asset_type: "licensed_stock_image",
              source_provider: "unsplash_license",
              title: "Cloud architecture diagram",
              media_url: "https://assets.discoverx.ai/licensed/unsplash-arch-002.jpg",
              license_type: "Unsplash-License",
            },
          ]),
          { status: 200 }
        );
      }
      if (url === "/api/v1/videos/vid-edit-1" && init?.method === "PATCH") {
        capturedBodies.push(JSON.parse(String(init.body)) as { aspect_ratios?: string[] });
        return new Response(
          JSON.stringify({
            ...initialJob,
            aspect_ratios: ["16:9", "9:16"],
            render_outputs: [
              ...initialJob.render_outputs,
              {
                aspect_ratio: "9:16",
                width: 1080,
                height: 1920,
                storage_key: "videos/ws-1/vid-edit-1/9x16.mp4",
                filename: "discoverx-vid-edit-9x16.mp4",
                size_bytes: 1100,
                sha256: "def456",
                duration_seconds: 35,
                codec: "h264/aac",
                content_type: "video/mp4",
              },
            ],
            subtitles_vtt: "WEBVTT\n\n00:00:00.000 --> 00:00:20.000\nUpdated subtitle",
          }),
          { status: 200 }
        );
      }
      return new Response("Not Found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<VideoStudioPanel />);

    await waitFor(() => {
      expect(screen.getByTestId("video-editing-studio")).toBeTruthy();
      expect(screen.getByTestId("timeline-scene-2")).toBeTruthy();
    });

    // Select Scene 2 on timeline, then back to Scene 1
    fireEvent.click(screen.getByTestId("timeline-scene-2"));
    expect((screen.getByTestId("scene-title-input") as HTMLInputElement).value).toBe("Conclusion");
    fireEvent.click(screen.getByTestId("timeline-scene-1"));

    // Edit text and replace image
    fireEvent.change(screen.getByTestId("scene-title-input"), {
      target: { value: "Updated Hook" },
    });
    fireEvent.change(screen.getByTestId("scene-asset-preset-select"), {
      target: { value: "unsplash-arch-002" },
    });
    expect((screen.getByTestId("scene-asset-title-input") as HTMLInputElement).value).toBe(
      "Cloud architecture diagram"
    );

    // Edit audio, subtitles, branding, aspect ratio
    fireEvent.change(screen.getByTestId("studio-voice-profile-select"), {
      target: { value: "neural-en-warm" },
    });
    fireEvent.change(screen.getByTestId("studio-brand-name-input"), {
      target: { value: "My Brand" },
    });
    fireEvent.change(screen.getByTestId("studio-subtitles-vtt-input"), {
      target: { value: "WEBVTT\n\n00:00:00.000 --> 00:00:20.000\nUpdated subtitle" },
    });
    fireEvent.click(screen.getByTestId("studio-ratio-9-16"));

    expect(screen.getByTestId("studio-autosave-status").textContent).toBe("Unsaved changes");
    fireEvent.click(screen.getByTestId("studio-save-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("studio-autosave-status").textContent).toBe("Saved");
    });

    expect(capturedBodies.length).toBeGreaterThan(0);
    expect(capturedBodies[0]?.aspect_ratios).toEqual(["16:9", "9:16"]);
  });
});
