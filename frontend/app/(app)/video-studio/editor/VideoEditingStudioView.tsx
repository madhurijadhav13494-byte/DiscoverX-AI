"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

interface SceneItem {
  scene_number: number;
  title: string;
  narration: string;
  visual_instructions: string;
  duration_seconds: number;
  start_time_seconds: number;
  end_time_seconds: number;
  transition: string;
  asset_type: string;
  asset_title: string;
  asset_source_provider: string;
  asset_license_type: string;
  asset_media_url?: string | null;
  copyright_cleared: boolean;
}

interface CatalogAsset {
  external_asset_id: string;
  asset_type: "licensed_stock_video" | "licensed_stock_image" | "approved_generated_image";
  source_provider: string;
  title: string;
  media_url: string;
  license_type: string;
}

interface BrandingState {
  brand_name: string;
  primary_color: string;
  watermark_text: string;
  include_subtitles: boolean;
  include_background_audio: boolean;
  background_audio_track: string;
  background_audio_volume: number;
  voice_profile: string;
  voiceover_volume: number;
  voiceover_speed: number;
}

interface RenderOutputItem {
  aspect_ratio: "16:9" | "9:16" | "1:1";
  width: number;
  height: number;
  filename: string;
  size_bytes: number;
  duration_seconds: number;
}

interface EditingProject {
  job_id: string;
  title: string;
  status: string;
  render_provider: string;
  aspect_ratios: Array<"16:9" | "9:16" | "1:1">;
  branding_config: Partial<BrandingState>;
  scene_plan: SceneItem[];
  subtitles_vtt?: string | null;
  render_outputs: RenderOutputItem[];
  validation_status: string;
  total_duration_seconds: number;
  estimated_credits?: number;
  estimated_cost_usd?: number;
  updated_at: string;
}

interface VideoJobSummary {
  id: string;
  title: string;
  status: string;
}

interface ExportReceipt {
  job_id: string;
  aspect_ratio: string;
  filename: string;
  size_bytes: number;
  download_url: string;
  validation_status: string;
}

const DEFAULT_BRANDING: BrandingState = {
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
};

function parseBranding(raw: Partial<BrandingState> | undefined): BrandingState {
  const bgVol =
    typeof raw?.background_audio_volume === "number"
      ? raw.background_audio_volume <= 1
        ? Math.round(raw.background_audio_volume * 100)
        : Math.round(raw.background_audio_volume)
      : DEFAULT_BRANDING.background_audio_volume;
  const voVol =
    typeof raw?.voiceover_volume === "number"
      ? raw.voiceover_volume <= 1
        ? Math.round(raw.voiceover_volume * 100)
        : Math.round(raw.voiceover_volume)
      : DEFAULT_BRANDING.voiceover_volume;
  return {
    brand_name: raw?.brand_name ?? DEFAULT_BRANDING.brand_name,
    primary_color: raw?.primary_color ?? DEFAULT_BRANDING.primary_color,
    watermark_text: raw?.watermark_text ?? DEFAULT_BRANDING.watermark_text,
    include_subtitles: raw?.include_subtitles ?? DEFAULT_BRANDING.include_subtitles,
    include_background_audio:
      raw?.include_background_audio ?? DEFAULT_BRANDING.include_background_audio,
    background_audio_track:
      raw?.background_audio_track ?? DEFAULT_BRANDING.background_audio_track,
    background_audio_volume: Math.min(100, Math.max(0, bgVol)),
    voice_profile: raw?.voice_profile ?? DEFAULT_BRANDING.voice_profile,
    voiceover_volume: Math.min(100, Math.max(0, voVol)),
    voiceover_speed:
      typeof raw?.voiceover_speed === "number"
        ? raw.voiceover_speed
        : DEFAULT_BRANDING.voiceover_speed,
  };
}

export function VideoEditingStudioView() {
  const [token, setToken] = useState<string | null>(null);
  const [jobs, setJobs] = useState<VideoJobSummary[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string>("");
  const [project, setProject] = useState<EditingProject | null>(null);
  const [catalog, setCatalog] = useState<CatalogAsset[]>([]);

  const [title, setTitle] = useState<string>("");
  const [scenes, setScenes] = useState<SceneItem[]>([]);
  const [selectedSceneNumber, setSelectedSceneNumber] = useState<number>(1);
  const [branding, setBranding] = useState<BrandingState>(DEFAULT_BRANDING);
  const [aspectRatios, setAspectRatios] = useState<Array<"16:9" | "9:16" | "1:1">>(["16:9"]);
  const [subtitlesVtt, setSubtitlesVtt] = useState<string>("");
  const [autosaveStatus, setAutosaveStatus] = useState<"saved" | "dirty" | "saving" | "error">(
    "saved"
  );
  const [rendering, setRendering] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [exportDialogOpen, setExportDialogOpen] = useState<boolean>(false);
  const [exportRatio, setExportRatio] = useState<"16:9" | "9:16" | "1:1">("16:9");
  const [exporting, setExporting] = useState<boolean>(false);
  const [exportReceipt, setExportReceipt] = useState<ExportReceipt | null>(null);

  const autosaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const hydrateProject = useCallback((data: EditingProject) => {
    setProject(data);
    setTitle(data.title);
    const nextScenes = data.scene_plan ?? [];
    setScenes(nextScenes);
    const firstScene = nextScenes[0];
    if (firstScene) {
      setSelectedSceneNumber(firstScene.scene_number);
    }
    setBranding(parseBranding(data.branding_config));
    const ratios = (data.aspect_ratios?.length ? data.aspect_ratios : ["16:9"]) as Array<
      "16:9" | "9:16" | "1:1"
    >;
    setAspectRatios(ratios);
    setExportRatio(ratios[0] ?? "16:9");
    setSubtitlesVtt(data.subtitles_vtt ?? "");
    setAutosaveStatus("saved");
  }, []);

  const loadProject = useCallback(
    async (accessToken: string, jobId: string) => {
      setErrorMessage(null);
      const res = await fetch(`/api/v1/videos/${jobId}/project`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (!res.ok) {
        setErrorMessage("Unable to load video editing project.");
        return;
      }
      const data = (await res.json()) as EditingProject;
      hydrateProject(data);
    },
    [hydrateProject]
  );

  useEffect(() => {
    const storedToken =
      typeof window !== "undefined" ? window.localStorage.getItem(TOKEN_STORAGE_KEY) : null;
    setToken(storedToken);
    if (!storedToken) return;

    const params =
      typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
    const requestedJobId = params?.get("jobId") ?? "";

    void (async () => {
      const [jobsRes, catalogRes] = await Promise.all([
        fetch("/api/v1/videos?limit=25", {
          headers: { Authorization: `Bearer ${storedToken}` },
        }),
        fetch("/api/v1/videos/catalog", {
          headers: { Authorization: `Bearer ${storedToken}` },
        }),
      ]);
      if (catalogRes.ok) {
        setCatalog((await catalogRes.json()) as CatalogAsset[]);
      }
      if (jobsRes.ok) {
        const list = (await jobsRes.json()) as VideoJobSummary[];
        setJobs(list);
        const targetId = requestedJobId || list[0]?.id || "";
        if (targetId) {
          setSelectedJobId(targetId);
          await loadProject(storedToken, targetId);
        }
      }
    })();

    return () => {
      if (autosaveTimerRef.current) {
        clearTimeout(autosaveTimerRef.current);
      }
    };
  }, [loadProject]);

  const persistProject = useCallback(
    async (
      nextTitle: string,
      nextScenes: SceneItem[],
      nextBranding: BrandingState,
      nextRatios: Array<"16:9" | "9:16" | "1:1">,
      nextSubtitles: string
    ) => {
      if (!token || !selectedJobId) return;
      setAutosaveStatus("saving");
      setErrorMessage(null);
      try {
        const res = await fetch(`/api/v1/videos/${selectedJobId}/project`, {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            title: nextTitle,
            aspect_ratios: nextRatios,
            branding: nextBranding,
            subtitles_vtt: nextSubtitles,
            scenes: nextScenes.map((s) => ({
              scene_number: s.scene_number,
              title: s.title,
              narration: s.narration,
              visual_instructions: s.visual_instructions,
              duration_seconds: s.duration_seconds,
              transition: s.transition,
            })),
          }),
        });
        if (!res.ok) {
          setAutosaveStatus("error");
          setErrorMessage("Failed to save editing project changes.");
          return;
        }
        const updated = (await res.json()) as EditingProject;
        setProject(updated);
        setAutosaveStatus("saved");
      } catch {
        setAutosaveStatus("error");
      }
    },
    [selectedJobId, token]
  );

  const scheduleAutosave = useCallback(
    (
      nextTitle: string,
      nextScenes: SceneItem[],
      nextBranding: BrandingState,
      nextRatios: Array<"16:9" | "9:16" | "1:1">,
      nextSubtitles: string
    ) => {
      setAutosaveStatus("dirty");
      if (autosaveTimerRef.current) {
        clearTimeout(autosaveTimerRef.current);
      }
      autosaveTimerRef.current = setTimeout(() => {
        void persistProject(nextTitle, nextScenes, nextBranding, nextRatios, nextSubtitles);
      }, 900);
    },
    [persistProject]
  );

  const handleReplaceSceneAsset = async (sceneNumber: number, externalAssetId: string) => {
    if (!token || !selectedJobId || !externalAssetId) return;
    setAutosaveStatus("saving");
    const res = await fetch(
      `/api/v1/videos/${selectedJobId}/project/scenes/${sceneNumber}/image`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ external_asset_id: externalAssetId }),
      }
    );
    if (!res.ok) {
      setAutosaveStatus("error");
      setErrorMessage("Unable to replace scene asset.");
      return;
    }
    const updated = (await res.json()) as EditingProject;
    hydrateProject(updated);
  };

  const handleRerender = async () => {
    if (!token || !selectedJobId) return;
    setRendering(true);
    setErrorMessage(null);
    if (autosaveTimerRef.current) {
      clearTimeout(autosaveTimerRef.current);
    }
    await persistProject(title, scenes, branding, aspectRatios, subtitlesVtt);
    const res = await fetch(`/api/v1/videos/${selectedJobId}/project/render`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ aspect_ratios: aspectRatios }),
    });
    setRendering(false);
    if (!res.ok) {
      setErrorMessage("Project re-render failed.");
      return;
    }
    const rendered = (await res.json()) as EditingProject;
    hydrateProject(rendered);
  };

  const handleExport = async () => {
    if (!token || !selectedJobId) return;
    setExporting(true);
    setErrorMessage(null);
    const res = await fetch(`/api/v1/videos/${selectedJobId}/export`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ aspect_ratio: exportRatio }),
    });
    setExporting(false);
    if (!res.ok) {
      setErrorMessage("Export failed. Re-render the project before exporting.");
      return;
    }
    setExportReceipt((await res.json()) as ExportReceipt);
  };

  const handleDownloadMp4 = async (receipt: ExportReceipt) => {
    if (!token) return;
    const res = await fetch(receipt.download_url, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      setErrorMessage("Unable to download exported MP4.");
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = receipt.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const toggleAspectRatio = (ratio: "16:9" | "9:16" | "1:1") => {
    const exists = aspectRatios.includes(ratio);
    if (exists && aspectRatios.length === 1) return;
    const next = exists
      ? aspectRatios.filter((r) => r !== ratio)
      : [...aspectRatios, ratio];
    setAspectRatios(next);
    scheduleAutosave(title, scenes, branding, next, subtitlesVtt);
  };

  const activeScene =
    scenes.find((s) => s.scene_number === selectedSceneNumber) ?? scenes[0] ?? null;
  const totalDuration = scenes.reduce((sum, s) => sum + Math.max(5, s.duration_seconds), 0);

  if (!token) {
    return (
      <div
        data-testid="editor-auth-required"
        style={{
          padding: "20px",
          borderRadius: theme.radii.md,
          border: `1px solid ${theme.colors.border}`,
          backgroundColor: theme.colors.surface,
        }}
      >
        <p style={{ margin: 0 }}>
          Sign in from <Link href="/settings">Settings</Link> to open the Video Editing Studio.
        </p>
      </div>
    );
  }

  return (
    <div
      data-testid="video-editing-studio-page"
      style={{ display: "flex", flexDirection: "column", gap: "18px" }}
    >
      {/* Top toolbar */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "12px",
          padding: "14px",
          borderRadius: theme.radii.md,
          border: `1px solid ${theme.colors.border}`,
          backgroundColor: theme.colors.surface,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
          <Link href="/video-studio" style={{ color: theme.colors.accent, fontWeight: 600 }}>
            ← Back to Video Studio
          </Link>
          <select
            data-testid="editor-job-select"
            value={selectedJobId}
            onChange={(e) => {
              const id = e.target.value;
              setSelectedJobId(id);
              if (token && id) void loadProject(token, id);
            }}
            style={{ padding: "6px 10px", borderRadius: theme.radii.sm }}
          >
            {jobs.map((j) => (
              <option key={j.id} value={j.id}>
                {j.title} ({j.status})
              </option>
            ))}
          </select>
          <input
            data-testid="editor-project-title-input"
            value={title}
            onChange={(e) => {
              const next = e.target.value;
              setTitle(next);
              scheduleAutosave(next, scenes, branding, aspectRatios, subtitlesVtt);
            }}
            style={{ padding: "6px 10px", borderRadius: theme.radii.sm, minWidth: "220px" }}
          />
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
          <span data-testid="editor-autosave-status" style={{ fontSize: "0.85rem", fontWeight: 600 }}>
            {autosaveStatus === "saving"
              ? "Saving..."
              : autosaveStatus === "dirty"
              ? "Unsaved changes"
              : autosaveStatus === "error"
              ? "Save failed"
              : "Saved"}
          </span>
          {project && (
            <span data-testid="editor-credit-estimate" style={{ fontSize: "0.85rem" }}>
              Est. {project.estimated_credits ?? 0} credits ($
              {(project.estimated_cost_usd ?? 0).toFixed(2)})
            </span>
          )}
          <button
            data-testid="editor-save-btn"
            type="button"
            onClick={() => void persistProject(title, scenes, branding, aspectRatios, subtitlesVtt)}
            style={{
              padding: "7px 12px",
              borderRadius: theme.radii.sm,
              border: `1px solid ${theme.colors.border}`,
              backgroundColor: "#FFFFFF",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Save
          </button>
          <button
            data-testid="editor-rerender-btn"
            type="button"
            disabled={rendering}
            onClick={() => void handleRerender()}
            style={{
              padding: "7px 14px",
              borderRadius: theme.radii.sm,
              border: "none",
              backgroundColor: theme.colors.primary,
              color: "#FFFFFF",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            {rendering ? "Re-rendering..." : "Re-render Project"}
          </button>
          <button
            data-testid="editor-open-export-btn"
            type="button"
            onClick={() => {
              setExportReceipt(null);
              setExportDialogOpen(true);
            }}
            style={{
              padding: "7px 14px",
              borderRadius: theme.radii.sm,
              border: "none",
              backgroundColor: theme.colors.accent,
              color: "#FFFFFF",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Export MP4
          </button>
        </div>
      </div>

      {errorMessage && (
        <div
          data-testid="editor-error-banner"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#FEE2E2",
            color: "#991B1B",
            fontWeight: 500,
          }}
        >
          {errorMessage}
        </div>
      )}

      {/* Timeline */}
      <div
        data-testid="editor-timeline"
        style={{
          padding: "14px",
          borderRadius: theme.radii.md,
          border: `1px solid ${theme.colors.border}`,
          backgroundColor: "#FFFFFF",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "8px" }}>
          <strong>Timeline ({scenes.length} scenes)</strong>
          <span>Total Duration: {totalDuration}s</span>
        </div>
        <div style={{ display: "flex", gap: "8px", overflowX: "auto" }}>
          {scenes.map((scene) => {
            const isSelected = scene.scene_number === selectedSceneNumber;
            const widthPct = Math.max(12, Math.round((scene.duration_seconds / Math.max(1, totalDuration)) * 100));
            return (
              <button
                key={scene.scene_number}
                data-testid={`editor-timeline-scene-${scene.scene_number}`}
                type="button"
                onClick={() => setSelectedSceneNumber(scene.scene_number)}
                style={{
                  flex: `0 0 ${widthPct}%`,
                  minWidth: "140px",
                  textAlign: "left",
                  padding: "10px",
                  borderRadius: theme.radii.sm,
                  border: isSelected ? `2px solid ${theme.colors.accent}` : `1px solid ${theme.colors.border}`,
                  backgroundColor: isSelected ? "#EFF6FF" : "#F8FAFC",
                  cursor: "pointer",
                }}
              >
                <div style={{ fontWeight: 700, fontSize: "0.82rem" }}>
                  Scene {scene.scene_number}: {scene.title}
                </div>
                <div style={{ fontSize: "0.75rem", color: "#475569", marginTop: "4px" }}>
                  {scene.duration_seconds}s · {scene.transition}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Main Editor Grid */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "16px" }}>
        {/* Scene Text & Image/Media Editor */}
        <div
          data-testid="editor-scene-panel"
          style={{
            padding: "14px",
            borderRadius: theme.radii.md,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: "#FFFFFF",
            display: "flex",
            flexDirection: "column",
            gap: "10px",
          }}
        >
          <h3 style={{ margin: 0, fontSize: "1rem" }}>
            Scene {activeScene?.scene_number ?? "-"} Text & Media
          </h3>
          {activeScene && (
            <>
              <label style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
                <span>Scene Title</span>
                <input
                  data-testid="editor-scene-title-input"
                  value={activeScene.title}
                  onChange={(e) => {
                    const next = scenes.map((s) =>
                      s.scene_number === activeScene.scene_number
                        ? { ...s, title: e.target.value }
                        : s
                    );
                    setScenes(next);
                    scheduleAutosave(title, next, branding, aspectRatios, subtitlesVtt);
                  }}
                />
              </label>
              <label style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
                <span>Narration / Voiceover Text</span>
                <textarea
                  data-testid="editor-scene-narration-input"
                  rows={3}
                  value={activeScene.narration}
                  onChange={(e) => {
                    const next = scenes.map((s) =>
                      s.scene_number === activeScene.scene_number
                        ? { ...s, narration: e.target.value }
                        : s
                    );
                    setScenes(next);
                    scheduleAutosave(title, next, branding, aspectRatios, subtitlesVtt);
                  }}
                />
              </label>
              <label style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
                <span>Visual Instructions</span>
                <input
                  data-testid="editor-scene-visual-input"
                  value={activeScene.visual_instructions}
                  onChange={(e) => {
                    const next = scenes.map((s) =>
                      s.scene_number === activeScene.scene_number
                        ? { ...s, visual_instructions: e.target.value }
                        : s
                    );
                    setScenes(next);
                    scheduleAutosave(title, next, branding, aspectRatios, subtitlesVtt);
                  }}
                />
              </label>
              <div style={{ display: "flex", gap: "10px" }}>
                <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: "4px" }}>
                  <span>Duration (sec)</span>
                  <input
                    data-testid="editor-scene-duration-input"
                    type="number"
                    min={5}
                    max={120}
                    value={activeScene.duration_seconds}
                    onChange={(e) => {
                      const val = Math.max(5, Number(e.target.value) || 5);
                      const next = scenes.map((s) =>
                        s.scene_number === activeScene.scene_number
                          ? { ...s, duration_seconds: val }
                          : s
                      );
                      setScenes(next);
                      scheduleAutosave(title, next, branding, aspectRatios, subtitlesVtt);
                    }}
                  />
                </label>
                <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: "4px" }}>
                  <span>Transition</span>
                  <select
                    data-testid="editor-scene-transition-select"
                    value={activeScene.transition}
                    onChange={(e) => {
                      const next = scenes.map((s) =>
                        s.scene_number === activeScene.scene_number
                          ? { ...s, transition: e.target.value }
                          : s
                      );
                      setScenes(next);
                      scheduleAutosave(title, next, branding, aspectRatios, subtitlesVtt);
                    }}
                  >
                    <option value="crossfade">Crossfade</option>
                    <option value="cut">Hard Cut</option>
                    <option value="slide_left">Slide Left</option>
                    <option value="dissolve">Dissolve</option>
                  </select>
                </label>
              </div>
              <label style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
                <span>Licensed Scene Image / Clip ({activeScene.asset_title})</span>
                <select
                  data-testid="editor-scene-asset-select"
                  defaultValue=""
                  onChange={(e) => {
                    if (e.target.value) {
                      void handleReplaceSceneAsset(activeScene.scene_number, e.target.value);
                    }
                  }}
                >
                  <option value="">Replace with licensed catalog asset...</option>
                  {catalog.map((asset) => (
                    <option key={asset.external_asset_id} value={asset.external_asset_id}>
                      {asset.title} ({asset.source_provider})
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
        </div>

        {/* Audio, Voiceover, Subtitles, Branding & Aspect Ratio */}
        <div
          data-testid="editor-audio-branding-panel"
          style={{
            padding: "14px",
            borderRadius: theme.radii.md,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: "#FFFFFF",
            display: "flex",
            flexDirection: "column",
            gap: "10px",
          }}
        >
          <h3 style={{ margin: 0, fontSize: "1rem" }}>Audio, Voiceover, Branding & Ratios</h3>
          <div style={{ display: "flex", gap: "10px" }}>
            <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: "4px" }}>
              <span>Voiceover Profile</span>
              <select
                data-testid="editor-voice-profile-select"
                value={branding.voice_profile}
                onChange={(e) => {
                  const next = { ...branding, voice_profile: e.target.value };
                  setBranding(next);
                  scheduleAutosave(title, scenes, next, aspectRatios, subtitlesVtt);
                }}
              >
                <option value="neural-en-studio">Neural EN Studio</option>
                <option value="neural-en-warm">Neural EN Warm</option>
                <option value="neural-en-crisp">Neural EN Crisp</option>
              </select>
            </label>
            <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: "4px" }}>
              <span>Background Audio Track</span>
              <select
                data-testid="editor-audio-track-select"
                value={branding.background_audio_track}
                onChange={(e) => {
                  const next = { ...branding, background_audio_track: e.target.value };
                  setBranding(next);
                  scheduleAutosave(title, scenes, next, aspectRatios, subtitlesVtt);
                }}
              >
                <option value="ambient-tech-pulse-cc0">Ambient Tech Pulse</option>
                <option value="uplifting-corporate-cc0">Uplifting Corporate</option>
                <option value="minimal-piano-cc0">Minimal Piano</option>
              </select>
            </label>
          </div>

          <div style={{ display: "flex", gap: "10px" }}>
            <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: "4px" }}>
              <span>Voiceover Volume ({branding.voiceover_volume}%)</span>
              <input
                data-testid="editor-voiceover-volume-input"
                type="range"
                min={0}
                max={100}
                value={branding.voiceover_volume}
                onChange={(e) => {
                  const next = { ...branding, voiceover_volume: Number(e.target.value) };
                  setBranding(next);
                  scheduleAutosave(title, scenes, next, aspectRatios, subtitlesVtt);
                }}
              />
            </label>
            <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: "4px" }}>
              <span>Background Audio Volume ({branding.background_audio_volume}%)</span>
              <input
                data-testid="editor-audio-volume-input"
                type="range"
                min={0}
                max={100}
                value={branding.background_audio_volume}
                onChange={(e) => {
                  const next = { ...branding, background_audio_volume: Number(e.target.value) };
                  setBranding(next);
                  scheduleAutosave(title, scenes, next, aspectRatios, subtitlesVtt);
                }}
              />
            </label>
          </div>

          <div style={{ display: "flex", gap: "10px" }}>
            <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: "4px" }}>
              <span>Brand Name</span>
              <input
                data-testid="editor-brand-name-input"
                value={branding.brand_name}
                onChange={(e) => {
                  const next = { ...branding, brand_name: e.target.value };
                  setBranding(next);
                  scheduleAutosave(title, scenes, next, aspectRatios, subtitlesVtt);
                }}
              />
            </label>
            <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: "4px" }}>
              <span>Watermark Text</span>
              <input
                data-testid="editor-watermark-input"
                value={branding.watermark_text}
                onChange={(e) => {
                  const next = { ...branding, watermark_text: e.target.value };
                  setBranding(next);
                  scheduleAutosave(title, scenes, next, aspectRatios, subtitlesVtt);
                }}
              />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
              <span>Primary Color</span>
              <input
                data-testid="editor-brand-color-input"
                type="color"
                value={branding.primary_color}
                onChange={(e) => {
                  const next = { ...branding, primary_color: e.target.value };
                  setBranding(next);
                  scheduleAutosave(title, scenes, next, aspectRatios, subtitlesVtt);
                }}
              />
            </label>
          </div>

          <div>
            <span>Aspect Ratios</span>
            <div style={{ display: "flex", gap: "8px", marginTop: "4px" }}>
              {(["16:9", "9:16", "1:1"] as const).map((ratio) => {
                const active = aspectRatios.includes(ratio);
                return (
                  <button
                    key={ratio}
                    data-testid={`editor-ratio-${ratio}`}
                    type="button"
                    onClick={() => toggleAspectRatio(ratio)}
                    style={{
                      padding: "5px 10px",
                      borderRadius: theme.radii.sm,
                      border: `1px solid ${active ? theme.colors.accent : theme.colors.border}`,
                      backgroundColor: active ? "#EFF6FF" : "#FFFFFF",
                      fontWeight: active ? 700 : 400,
                      cursor: "pointer",
                    }}
                  >
                    {ratio}
                  </button>
                );
              })}
            </div>
          </div>

          <label style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <input
              data-testid="editor-include-subtitles-checkbox"
              type="checkbox"
              checked={branding.include_subtitles}
              onChange={(e) => {
                const next = { ...branding, include_subtitles: e.target.checked };
                setBranding(next);
                scheduleAutosave(title, scenes, next, aspectRatios, subtitlesVtt);
              }}
            />
            <span>Burn / Include Subtitles (WebVTT)</span>
          </label>

          <textarea
            data-testid="editor-subtitles-vtt-input"
            rows={4}
            value={subtitlesVtt}
            onChange={(e) => {
              const next = e.target.value;
              setSubtitlesVtt(next);
              scheduleAutosave(title, scenes, branding, aspectRatios, next);
            }}
            placeholder="WEBVTT..."
          />
        </div>
      </div>

      {/* Export Dialog */}
      {exportDialogOpen && (
        <div
          data-testid="editor-export-dialog"
          role="dialog"
          aria-modal="true"
          style={{
            position: "fixed",
            inset: 0,
            backgroundColor: "rgba(15, 23, 42, 0.55)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 50,
          }}
        >
          <div
            style={{
              width: "420px",
              maxWidth: "92vw",
              backgroundColor: "#FFFFFF",
              borderRadius: theme.radii.md,
              padding: "20px",
              display: "flex",
              flexDirection: "column",
              gap: "12px",
            }}
          >
            <h3 style={{ margin: 0 }}>Export Rendered Video</h3>
            <label style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
              <span>Aspect Ratio</span>
              <select
                data-testid="editor-export-ratio-select"
                value={exportRatio}
                onChange={(e) => setExportRatio(e.target.value as "16:9" | "9:16" | "1:1")}
              >
                {aspectRatios.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </label>
            {exportReceipt && (
              <div
                data-testid="editor-export-receipt"
                style={{
                  padding: "10px",
                  borderRadius: theme.radii.sm,
                  backgroundColor: "#ECFDF5",
                  color: "#065F46",
                  fontSize: "0.85rem",
                }}
              >
                <div>Exported: {exportReceipt.filename}</div>
                <div>Size: {exportReceipt.size_bytes} bytes</div>
                <button
                  data-testid="editor-export-download-link"
                  type="button"
                  onClick={() => void handleDownloadMp4(exportReceipt)}
                  style={{
                    marginTop: "6px",
                    padding: "4px 10px",
                    borderRadius: theme.radii.sm,
                    border: "1px solid #059669",
                    backgroundColor: "#FFFFFF",
                    color: "#065F46",
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  Download MP4
                </button>
              </div>
            )}
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "8px" }}>
              <button
                data-testid="editor-export-close-btn"
                type="button"
                onClick={() => setExportDialogOpen(false)}
                style={{ padding: "6px 12px", cursor: "pointer" }}
              >
                Close
              </button>
              <button
                data-testid="editor-export-confirm-btn"
                type="button"
                disabled={exporting}
                onClick={() => void handleExport()}
                style={{
                  padding: "6px 14px",
                  backgroundColor: theme.colors.accent,
                  color: "#FFFFFF",
                  border: "none",
                  borderRadius: theme.radii.sm,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {exporting ? "Exporting..." : "Export MP4"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
