import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VideoEditingStudioView } from "@/app/(app)/video-studio/editor/VideoEditingStudioView";

describe("VideoEditingStudioView", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders auth notice when not signed in", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => null,
      setItem: () => undefined,
      removeItem: () => undefined,
    });
    render(<VideoEditingStudioView />);
    expect(screen.getByTestId("editor-auth-required")).toBeTruthy();
  });

  it("loads project, edits scene/audio/branding/subtitles/ratios, saves, rerenders, and exports", async () => {
    vi.stubGlobal("localStorage", {
      getItem: () => "test-jwt",
      setItem: () => undefined,
      removeItem: () => undefined,
    });

    const projectData = {
      job_id: "job-1",
      title: "Studio Cut 1",
      status: "completed",
      render_provider: "template",
      aspect_ratios: ["16:9"],
      branding_config: {
        brand_name: "DiscoverX",
        primary_color: "#1D4ED8",
        watermark_text: "DiscoverX",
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
          title: "Opening Hook",
          narration: "Initial narration",
          visual_instructions: "Studio frame",
          duration_seconds: 15,
          start_time_seconds: 0,
          end_time_seconds: 15,
          transition: "crossfade",
          asset_type: "licensed_stock_video",
          asset_title: "Developer workstation",
          asset_source_provider: "pexels_cc0",
          asset_license_type: "CC0-1.0",
          copyright_cleared: true,
        },
        {
          scene_number: 2,
          title: "CTA",
          narration: "Subscribe",
          visual_instructions: "End card",
          duration_seconds: 15,
          start_time_seconds: 15,
          end_time_seconds: 30,
          transition: "cut",
          asset_type: "licensed_stock_image",
          asset_title: "Studio mic",
          asset_source_provider: "unsplash",
          asset_license_type: "Unsplash",
          copyright_cleared: true,
        },
      ],
      subtitles_vtt: "WEBVTT\n\n00:00:00.000 --> 00:00:15.000\nInitial narration\n",
      render_outputs: [
        {
          aspect_ratio: "16:9",
          width: 1920,
          height: 1080,
          filename: "discoverx-job-1-16x9.mp4",
          size_bytes: 2048,
          duration_seconds: 30,
        },
      ],
      validation_status: "passed",
      total_duration_seconds: 30,
      estimated_credits: 20,
      estimated_cost_usd: 0.2,
      updated_at: "2026-12-23T00:00:00Z",
    };

    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/v1/videos?limit=25") {
        return new Response(
          JSON.stringify([{ id: "job-1", title: "Studio Cut 1", status: "completed" }]),
          { status: 200 }
        );
      }
      if (url === "/api/v1/videos/catalog") {
        return new Response(
          JSON.stringify([
            {
              external_asset_id: "unsplash-arch-002",
              asset_type: "licensed_stock_image",
              source_provider: "unsplash",
              title: "Cloud architecture diagram and server rack",
              media_url: "https://example.com/arch.jpg",
              license_type: "Unsplash",
            },
          ]),
          { status: 200 }
        );
      }
      if (url === "/api/v1/videos/job-1/project" && (!init || init.method === undefined)) {
        return new Response(JSON.stringify(projectData), { status: 200 });
      }
      if (url === "/api/v1/videos/job-1/project" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        expect(body.branding).toBeDefined();
        expect(body.branding_config).toBeUndefined();
        return new Response(
          JSON.stringify({ ...projectData, title: body.title, estimated_credits: 40 }),
          { status: 200 }
        );
      }
      if (url === "/api/v1/videos/job-1/project/scenes/2/image" && init?.method === "POST") {
        return new Response(JSON.stringify(projectData), { status: 200 });
      }
      if (url === "/api/v1/videos/job-1/project/render" && init?.method === "POST") {
        return new Response(JSON.stringify(projectData), { status: 200 });
      }
      if (url === "/api/v1/videos/job-1/export" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            job_id: "job-1",
            aspect_ratio: "16:9",
            filename: "discoverx-job-1-16x9.mp4",
            size_bytes: 2048,
            download_url: "/api/v1/videos/job-1/download?aspect_ratio=16:9",
            validation_status: "passed",
          }),
          { status: 200 }
        );
      }
      return new Response("Not Found", { status: 404 });
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<VideoEditingStudioView />);

    await waitFor(() => {
      expect(screen.getByTestId("editor-timeline")).toBeTruthy();
    });

    // Select scene 2 and edit text + image
    fireEvent.click(screen.getByTestId("editor-timeline-scene-2"));
    fireEvent.change(screen.getByTestId("editor-scene-title-input"), {
      target: { value: "Updated CTA" },
    });
    fireEvent.change(screen.getByTestId("editor-scene-transition-select"), {
      target: { value: "slide_left" },
    });
    fireEvent.change(screen.getByTestId("editor-scene-asset-select"), {
      target: { value: "unsplash-arch-002" },
    });

    // Toggle aspect ratio & edit branding/audio/subtitles
    fireEvent.click(screen.getByTestId("editor-ratio-9:16"));
    fireEvent.change(screen.getByTestId("editor-voice-profile-select"), {
      target: { value: "neural-en-warm" },
    });
    fireEvent.change(screen.getByTestId("editor-brand-name-input"), {
      target: { value: "DiscoverX Pro" },
    });
    fireEvent.change(screen.getByTestId("editor-subtitles-vtt-input"), {
      target: { value: "WEBVTT\n\n00:00:00.000 --> 00:00:15.000\nEdited line\n" },
    });

    // Explicit save
    fireEvent.click(screen.getByTestId("editor-save-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("editor-autosave-status").textContent).toBe("Saved");
    });

    // Re-render
    fireEvent.click(screen.getByTestId("editor-rerender-btn"));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/videos/job-1/project/render",
        expect.objectContaining({ method: "POST" })
      );
    });

    // Export dialog
    fireEvent.click(screen.getByTestId("editor-open-export-btn"));
    expect(screen.getByTestId("editor-export-dialog")).toBeTruthy();
    fireEvent.click(screen.getByTestId("editor-export-confirm-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("editor-export-receipt")).toBeTruthy();
    });
    expect(screen.getByTestId("editor-export-download-link")).toBeTruthy();
  });
});
