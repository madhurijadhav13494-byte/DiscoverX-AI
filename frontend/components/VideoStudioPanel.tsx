"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

export interface ScriptSummary {
  id: string;
  title: string;
  language: string;
  duration_seconds: number;
  status: string;
}

export interface VideoScenePlanItem {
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

export interface VideoCatalogAsset {
  external_asset_id: string;
  asset_type: "licensed_stock_video" | "licensed_stock_image" | "approved_generated_image";
  source_provider: string;
  title: string;
  media_url: string;
  license_type: string;
  license_url?: string | null;
  attribution?: string | null;
}

export interface StudioBrandingState {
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

export interface VideoRenderOutputItem {
  aspect_ratio: "16:9" | "9:16" | "1:1";
  width: number;
  height: number;
  storage_key: string;
  filename: string;
  size_bytes: number;
  sha256: string;
  duration_seconds: number;
  codec: string;
  content_type: string;
}

export interface VideoValidationCheckItem {
  name: string;
  passed: boolean;
  detail: string;
}

export interface VideoJobData {
  id: string;
  workspace_id: string;
  script_id: string;
  title: string;
  status: string;
  render_provider: string;
  aspect_ratios: string[];
  branding_config?: Record<string, unknown>;
  voiceover_metadata?: Record<string, unknown>;
  scene_plan: VideoScenePlanItem[];
  render_outputs: VideoRenderOutputItem[];
  validation_status: string;
  validation_checks: VideoValidationCheckItem[];
  error_message: string | null;
  total_duration_seconds: number;
  model_name: string;
  subtitles_vtt: string | null;
  can_cancel: boolean;
  can_rerun: boolean;
  created_at: string;
  completed_at: string | null;
}

export interface VideoPreviewData {
  job_id: string;
  title: string;
  status: string;
  render_provider: string;
  total_duration_seconds: number;
  render_outputs: VideoRenderOutputItem[];
  subtitles_vtt: string | null;
  stream_urls: Record<string, string>;
}

export interface VideoExportData {
  job_id: string;
  aspect_ratio: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  download_url: string;
  exported_at: string;
}

const ALL_RATIOS: Array<"16:9" | "9:16" | "1:1"> = ["16:9", "9:16", "1:1"];

const DEFAULT_STUDIO_BRANDING: StudioBrandingState = {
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
};

function extractBrandingState(job: VideoJobData): StudioBrandingState {
  const cfg = job.branding_config ?? {};
  return {
    brand_name: String(cfg.brand_name ?? DEFAULT_STUDIO_BRANDING.brand_name),
    primary_color: String(cfg.primary_color ?? DEFAULT_STUDIO_BRANDING.primary_color),
    watermark_text: String(cfg.watermark_text ?? DEFAULT_STUDIO_BRANDING.watermark_text),
    include_subtitles:
      typeof cfg.include_subtitles === "boolean"
        ? cfg.include_subtitles
        : DEFAULT_STUDIO_BRANDING.include_subtitles,
    include_background_audio:
      typeof cfg.include_background_audio === "boolean"
        ? cfg.include_background_audio
        : DEFAULT_STUDIO_BRANDING.include_background_audio,
    background_audio_track: String(
      cfg.background_audio_track ?? DEFAULT_STUDIO_BRANDING.background_audio_track
    ),
    background_audio_volume: Number(
      cfg.background_audio_volume ?? DEFAULT_STUDIO_BRANDING.background_audio_volume
    ),
    voice_profile: String(cfg.voice_profile ?? DEFAULT_STUDIO_BRANDING.voice_profile),
    voiceover_volume: Number(cfg.voiceover_volume ?? DEFAULT_STUDIO_BRANDING.voiceover_volume),
    voiceover_speed: Number(cfg.voiceover_speed ?? DEFAULT_STUDIO_BRANDING.voiceover_speed),
  };
}

export function VideoStudioPanel() {
  const [token, setToken] = useState<string | null>(null);
  const [scripts, setScripts] = useState<ScriptSummary[]>([]);
  const [jobs, setJobs] = useState<VideoJobData[]>([]);
  const [selectedJob, setSelectedJob] = useState<VideoJobData | null>(null);
  const [previewData, setPreviewData] = useState<VideoPreviewData | null>(null);
  const [exportReceipt, setExportReceipt] = useState<VideoExportData | null>(null);

  const [scriptId, setScriptId] = useState<string>("");
  const [renderProvider, setRenderProvider] = useState<"template" | "generative_ai">("template");
  const [aspectRatios, setAspectRatios] = useState<Array<"16:9" | "9:16" | "1:1">>([
    "16:9",
    "9:16",
    "1:1",
  ]);
  const [brandName, setBrandName] = useState<string>("DiscoverX Studio");
  const [includeSubtitles, setIncludeSubtitles] = useState<boolean>(true);
  const [includeBgAudio, setIncludeBgAudio] = useState<boolean>(true);
  const [exportRatio, setExportRatio] = useState<"16:9" | "9:16" | "1:1">("16:9");

  const [submitting, setSubmitting] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Story 7.1 & 7.2: Video Editing Studio state
  const [catalogAssets, setCatalogAssets] = useState<VideoCatalogAsset[]>([]);
  const [studioScenes, setStudioScenes] = useState<VideoScenePlanItem[]>([]);
  const [selectedSceneNumber, setSelectedSceneNumber] = useState<number>(1);
  const [studioBranding, setStudioBranding] = useState<StudioBrandingState>(DEFAULT_STUDIO_BRANDING);
  const [studioAspectRatios, setStudioAspectRatios] = useState<Array<"16:9" | "9:16" | "1:1">>([
    "16:9",
  ]);
  const [studioSubtitlesVtt, setStudioSubtitlesVtt] = useState<string>("");
  const [autosaveStatus, setAutosaveStatus] = useState<"saved" | "dirty" | "saving" | "error">(
    "saved"
  );
  const [studioDirty, setStudioDirty] = useState<boolean>(false);
  const syncedJobIdRef = useRef<string | null>(null);
  const autosaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const stored = typeof window !== "undefined" ? localStorage.getItem(TOKEN_STORAGE_KEY) : null;
    setToken(stored);
  }, []);

  const authHeaders = useCallback((): Record<string, string> => {
    return token ? { Authorization: `Bearer ${token}` } : {};
  }, [token]);

  const loadData = useCallback(async () => {
    if (!token) return;
    try {
      const [scriptsResp, jobsResp, catalogResp] = await Promise.all([
        fetch("/api/v1/content/scripts?limit=25", { headers: authHeaders() }),
        fetch("/api/v1/videos?limit=25", { headers: authHeaders() }),
        fetch("/api/v1/videos/catalog", { headers: authHeaders() }).catch(() => null),
      ]);
      if (catalogResp && catalogResp.ok) {
        const items = (await catalogResp.json()) as VideoCatalogAsset[];
        setCatalogAssets(items);
      }
      if (scriptsResp.ok) {
        const scriptItems = (await scriptsResp.json()) as ScriptSummary[];
        setScripts(scriptItems);
        const firstScript = scriptItems[0];
        if (firstScript) {
          setScriptId((prev) => prev || firstScript.id);
        }
      }
      if (jobsResp.ok) {
        const jobItems = (await jobsResp.json()) as VideoJobData[];
        setJobs(jobItems);
        const firstJob = jobItems[0];
        if (firstJob) {
          setSelectedJob((prev) =>
            prev ? jobItems.find((j) => j.id === prev.id) ?? firstJob : firstJob
          );
        }
      }
    } catch {
      setErrorMessage("Failed to load video studio data.");
    }
  }, [authHeaders, token]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Sync studio draft state whenever a different completed job is selected
  useEffect(() => {
    if (!selectedJob) return;
    if (syncedJobIdRef.current !== selectedJob.id || !studioDirty) {
      syncedJobIdRef.current = selectedJob.id;
      setStudioScenes(selectedJob.scene_plan ?? []);
      setSelectedSceneNumber((prev) =>
        selectedJob.scene_plan.some((s) => s.scene_number === prev)
          ? prev
          : selectedJob.scene_plan[0]?.scene_number ?? 1
      );
      setStudioBranding(extractBrandingState(selectedJob));
      const ratios = (
        selectedJob.aspect_ratios?.length ? selectedJob.aspect_ratios : ["16:9"]
      ) as Array<"16:9" | "9:16" | "1:1">;
      setStudioAspectRatios(ratios);
      setExportRatio((prev) => (ratios.includes(prev) ? prev : ratios[0] ?? "16:9"));
      setStudioSubtitlesVtt(selectedJob.subtitles_vtt ?? "");
      setAutosaveStatus("saved");
      setStudioDirty(false);
    }
  }, [selectedJob, studioDirty]);

  // Poll active job status until terminal
  useEffect(() => {
    if (!token || !selectedJob) return;
    if (["completed", "failed", "cancelled"].includes(selectedJob.status)) return;

    const timer = setInterval(async () => {
      const resp = await fetch(`/api/v1/videos/${selectedJob.id}/status`, {
        headers: authHeaders(),
      });
      if (resp.ok) {
        const updated = (await resp.json()) as VideoJobData;
        setSelectedJob(updated);
        setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      }
    }, 1000);

    return () => clearInterval(timer);
  }, [authHeaders, selectedJob, token]);

  const toggleRatio = (ratio: "16:9" | "9:16" | "1:1") => {
    setAspectRatios((prev) => {
      if (prev.includes(ratio)) {
        return prev.length > 1 ? prev.filter((r) => r !== ratio) : prev;
      }
      return [...prev, ratio];
    });
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !scriptId) return;
    setSubmitting(true);
    setErrorMessage(null);
    setPreviewData(null);
    setExportReceipt(null);
    try {
      const resp = await fetch("/api/v1/videos/generate", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          script_id: scriptId,
          aspect_ratios: aspectRatios,
          render_provider: renderProvider,
          branding: {
            brand_name: brandName,
            include_subtitles: includeSubtitles,
            include_background_audio: includeBgAudio,
          },
        }),
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        setErrorMessage(body?.error?.message || body?.detail || "Failed to start video job.");
        return;
      }
      const created = (await resp.json()) as VideoJobData;
      setSelectedJob(created);
      setJobs((prev) => [created, ...prev]);
    } catch {
      setErrorMessage("Network error while queuing video generation.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancel = async (jobId: string) => {
    if (!token) return;
    const resp = await fetch(`/api/v1/videos/${jobId}/cancel`, {
      method: "POST",
      headers: authHeaders(),
    });
    if (resp.ok) {
      const updated = (await resp.json()) as VideoJobData;
      setSelectedJob(updated);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
    }
  };

  const handleRerun = async (jobId: string) => {
    if (!token) return;
    const resp = await fetch(`/api/v1/videos/${jobId}/rerun`, {
      method: "POST",
      headers: authHeaders(),
    });
    if (resp.ok) {
      const created = (await resp.json()) as VideoJobData;
      setSelectedJob(created);
      setJobs((prev) => [created, ...prev]);
    }
  };

  const handleLoadPreview = async (jobId: string) => {
    if (!token) return;
    const resp = await fetch(`/api/v1/videos/${jobId}/preview`, {
      headers: authHeaders(),
    });
    if (resp.ok) {
      const data = (await resp.json()) as VideoPreviewData;
      setPreviewData(data);
    }
  };

  const handleExportMp4 = async (jobId: string) => {
    if (!token) return;
    const resp = await fetch(`/api/v1/videos/${jobId}/export`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...authHeaders(),
      },
      body: JSON.stringify({ aspect_ratio: exportRatio }),
    });
    if (resp.ok) {
      const data = (await resp.json()) as VideoExportData;
      setExportReceipt(data);
    }
  };

  const handleDownloadMp4 = async (receipt: VideoExportData) => {
    if (!token) return;
    const resp = await fetch(receipt.download_url, {
      headers: authHeaders(),
    });
    if (!resp.ok) return;
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = receipt.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const saveStudioChanges = useCallback(
    async (
      jobId: string,
      scenesToSave: VideoScenePlanItem[],
      brandingToSave: StudioBrandingState,
      ratiosToSave: Array<"16:9" | "9:16" | "1:1">,
      subtitlesToSave: string
    ) => {
      if (!token) return;
      setAutosaveStatus("saving");
      setErrorMessage(null);
      try {
        const resp = await fetch(`/api/v1/videos/${jobId}`, {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            ...authHeaders(),
          },
          body: JSON.stringify({
            aspect_ratios: ratiosToSave,
            branding: brandingToSave,
            scenes: scenesToSave.map((s) => ({
              scene_number: s.scene_number,
              title: s.title,
              narration: s.narration,
              visual_instructions: s.visual_instructions,
              duration_seconds: s.duration_seconds,
              transition: s.transition,
              ...(s.asset_media_url
                ? {
                    asset_override: {
                      scene_number: s.scene_number,
                      title: s.asset_title,
                      media_url: s.asset_media_url,
                      asset_type: s.asset_type || "licensed_stock_image",
                      source_provider: s.asset_source_provider || "pexels_cc0",
                      license_type: s.asset_license_type || "CC0-1.0",
                      is_licensed: true,
                      copyright_cleared: true,
                      approved_for_use: true,
                    },
                  }
                : {}),
            })),
            subtitles_vtt: subtitlesToSave,
          }),
        });
        if (!resp.ok) {
          const body = await resp.json().catch(() => ({}));
          setErrorMessage(body?.error?.message || body?.detail || "Failed to save studio changes.");
          setAutosaveStatus("error");
          return;
        }
        const updated = (await resp.json()) as VideoJobData;
        setStudioDirty(false);
        setSelectedJob(updated);
        setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
        setStudioScenes(updated.scene_plan ?? []);
        setStudioSubtitlesVtt(updated.subtitles_vtt ?? "");
        const updatedRatios = (
          updated.aspect_ratios?.length ? updated.aspect_ratios : ["16:9"]
        ) as Array<"16:9" | "9:16" | "1:1">;
        setStudioAspectRatios(updatedRatios);
        setExportRatio((prev) => (updatedRatios.includes(prev) ? prev : updatedRatios[0] ?? "16:9"));
        setAutosaveStatus("saved");
      } catch {
        setAutosaveStatus("error");
        setErrorMessage("Network error while saving studio changes.");
      }
    },
    [authHeaders, token]
  );

  // Debounced autosave when studio draft changes
  useEffect(() => {
    if (!studioDirty || !selectedJob || selectedJob.status !== "completed") return;
    if (autosaveTimerRef.current) {
      clearTimeout(autosaveTimerRef.current);
    }
    const jobId = selectedJob.id;
    autosaveTimerRef.current = setTimeout(() => {
      void saveStudioChanges(
        jobId,
        studioScenes,
        studioBranding,
        studioAspectRatios,
        studioSubtitlesVtt
      );
    }, 700);
    return () => {
      if (autosaveTimerRef.current) {
        clearTimeout(autosaveTimerRef.current);
      }
    };
  }, [
    saveStudioChanges,
    selectedJob,
    studioAspectRatios,
    studioBranding,
    studioDirty,
    studioScenes,
    studioSubtitlesVtt,
  ]);

  const markStudioDirty = () => {
    setStudioDirty(true);
    setAutosaveStatus("dirty");
  };

  const updateSceneDraft = (sceneNumber: number, patch: Partial<VideoScenePlanItem>) => {
    setStudioScenes((prev) =>
      prev.map((s) => (s.scene_number === sceneNumber ? { ...s, ...patch } : s))
    );
    markStudioDirty();
  };

  const toggleStudioAspectRatio = (ratio: "16:9" | "9:16" | "1:1") => {
    setStudioAspectRatios((prev) => {
      const next = prev.includes(ratio)
        ? prev.length > 1
          ? prev.filter((r) => r !== ratio)
          : prev
        : [...prev, ratio];
      if (!next.includes(exportRatio)) {
        setExportRatio(next[0] ?? "16:9");
      }
      return next;
    });
    markStudioDirty();
  };

  if (!token) {
    return (
      <div data-testid="video-studio-panel">
        <div
          data-testid="video-auth-prompt"
          style={{
            padding: "20px",
            borderRadius: theme.radii.sm,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.surfaceMuted,
          }}
        >
          <p style={{ margin: 0, color: theme.colors.text }}>
            Sign in on{" "}
            <Link href="/settings" style={{ color: theme.colors.accent, fontWeight: 600 }}>
              Account Settings
            </Link>{" "}
            to plan scenes, render videos, preview outputs, and export MP4s.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div
      data-testid="video-studio-panel"
      style={{ display: "flex", flexDirection: "column", gap: "20px" }}
    >
      {errorMessage && (
        <div
          data-testid="video-error-banner"
          style={{
            padding: "12px 16px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#FEF2F2",
            border: "1px solid #FECACA",
            color: "#991B1B",
            fontSize: "0.9rem",
          }}
        >
          {errorMessage}
        </div>
      )}

      <form
        data-testid="video-generate-form"
        onSubmit={handleGenerate}
        style={{
          display: "flex",
          flexDirection: "column",
          gap: "12px",
          padding: "16px",
          borderRadius: theme.radii.sm,
          border: `1px solid ${theme.colors.border}`,
          backgroundColor: theme.colors.surfaceMuted,
        }}
      >
        <h2 style={{ margin: 0, fontSize: "1.05rem", color: theme.colors.primary }}>
          Plan &amp; Render Video
        </h2>

        <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
          Approved / Ready Script
          <select
            data-testid="video-script-select"
            value={scriptId}
            onChange={(e) => setScriptId(e.target.value)}
            style={{ padding: "8px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
          >
            {scripts.length === 0 ? (
              <option value="">No scripts available yet — create one in Scripts</option>
            ) : (
              scripts.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title} ({s.language}, {s.duration_seconds}s)
                </option>
              ))
            )}
          </select>
        </label>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px" }}>
          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            Rendering Provider
            <select
              data-testid="video-provider-select"
              value={renderProvider}
              onChange={(e) => setRenderProvider(e.target.value as "template" | "generative_ai")}
              style={{ padding: "8px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
            >
              <option value="template">Template Renderer (Default)</option>
              <option value="generative_ai">Generative AI Video Provider</option>
            </select>
          </label>

          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            Brand Watermark
            <input
              data-testid="video-brand-input"
              type="text"
              value={brandName}
              onChange={(e) => setBrandName(e.target.value)}
              style={{ padding: "8px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
            />
          </label>
        </div>

        <div style={{ display: "flex", gap: "16px", flexWrap: "wrap", fontSize: "0.85rem" }}>
          <span>Aspect Ratios:</span>
          {ALL_RATIOS.map((ratio) => (
            <label key={ratio} style={{ display: "flex", alignItems: "center", gap: "4px" }}>
              <input
                data-testid={`video-ratio-${ratio.replace(":", "-")}`}
                type="checkbox"
                checked={aspectRatios.includes(ratio)}
                onChange={() => toggleRatio(ratio)}
              />
              {ratio}
            </label>
          ))}
        </div>

        <div style={{ display: "flex", gap: "16px", fontSize: "0.85rem" }}>
          <label style={{ display: "flex", alignItems: "center", gap: "4px" }}>
            <input
              type="checkbox"
              checked={includeSubtitles}
              onChange={(e) => setIncludeSubtitles(e.target.checked)}
            />
            Generate Subtitles (SRT/VTT)
          </label>
          <label style={{ display: "flex", alignItems: "center", gap: "4px" }}>
            <input
              type="checkbox"
              checked={includeBgAudio}
              onChange={(e) => setIncludeBgAudio(e.target.checked)}
            />
            Royalty-Free Background Audio
          </label>
        </div>

        <button
          data-testid="video-generate-btn"
          type="submit"
          disabled={submitting || !scriptId}
          style={{
            alignSelf: "flex-start",
            padding: "9px 16px",
            borderRadius: theme.radii.sm,
            border: "none",
            backgroundColor: theme.colors.accent,
            color: "#FFFFFF",
            fontWeight: 600,
            cursor: submitting || !scriptId ? "not-allowed" : "pointer",
          }}
        >
          {submitting ? "Queuing..." : "Generate Video"}
        </button>
      </form>

      {selectedJob && (
        <div
          data-testid="video-job-detail"
          style={{
            padding: "16px",
            borderRadius: theme.radii.sm,
            border: `1px solid ${theme.colors.border}`,
            display: "flex",
            flexDirection: "column",
            gap: "12px",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <h3 style={{ margin: 0, fontSize: "1rem", color: theme.colors.primary }}>
                {selectedJob.title}
              </h3>
              <p style={{ margin: "4px 0 0", fontSize: "0.85rem", color: theme.colors.textMuted }}>
                Status:{" "}
                <strong data-testid="video-job-status">{selectedJob.status}</strong> | Validation:{" "}
                <strong data-testid="video-validation-status">
                  {selectedJob.validation_status}
                </strong>{" "}
                | Provider: {selectedJob.render_provider}
              </p>
            </div>
            <div style={{ display: "flex", gap: "8px" }}>
              {selectedJob.can_cancel && (
                <button
                  data-testid="video-cancel-btn"
                  type="button"
                  onClick={() => handleCancel(selectedJob.id)}
                  style={{
                    padding: "6px 12px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: "#FFFFFF",
                    cursor: "pointer",
                  }}
                >
                  Cancel Job
                </button>
              )}
              {selectedJob.can_rerun && (
                <button
                  data-testid="video-rerun-btn"
                  type="button"
                  onClick={() => handleRerun(selectedJob.id)}
                  style={{
                    padding: "6px 12px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: "#FFFFFF",
                    cursor: "pointer",
                  }}
                >
                  Re-run Job
                </button>
              )}
            </div>
          </div>

          <div data-testid="video-render-progress" style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.78rem", color: theme.colors.textMuted }}>
              <span>Render Pipeline Progress</span>
              <span>
                {selectedJob.status === "completed"
                  ? "100%"
                  : selectedJob.status === "validating"
                    ? "85%"
                    : selectedJob.status === "rendering"
                      ? "65%"
                      : selectedJob.status === "planning"
                        ? "35%"
                        : selectedJob.status === "queued"
                          ? "15%"
                          : "0%"}
              </span>
            </div>
            <div
              style={{
                width: "100%",
                height: "6px",
                borderRadius: "999px",
                backgroundColor: "#E5E7EB",
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  height: "100%",
                  width:
                    selectedJob.status === "completed"
                      ? "100%"
                      : selectedJob.status === "validating"
                        ? "85%"
                        : selectedJob.status === "rendering"
                          ? "65%"
                          : selectedJob.status === "planning"
                            ? "35%"
                            : selectedJob.status === "queued"
                              ? "15%"
                              : "0%",
                  backgroundColor:
                    selectedJob.status === "failed"
                      ? "#DC2626"
                      : selectedJob.status === "completed"
                        ? "#16A34A"
                        : theme.colors.accent,
                  transition: "width 0.25s ease",
                }}
              />
            </div>
          </div>

          <div data-testid="video-scene-plan">
            <h4 style={{ margin: "0 0 6px", fontSize: "0.9rem" }}>
              Scene Plan &amp; Licensed Assets ({selectedJob.scene_plan.length})
            </h4>
            <ul style={{ margin: 0, paddingLeft: "18px", fontSize: "0.85rem" }}>
              {selectedJob.scene_plan.map((scene) => (
                <li key={scene.scene_number}>
                  Scene {scene.scene_number}: {scene.title} ({scene.duration_seconds}s,{" "}
                  {scene.transition}) — Asset: {scene.asset_title} [{scene.asset_license_type}]
                </li>
              ))}
            </ul>
          </div>

          {selectedJob.validation_checks.length > 0 && (
            <div data-testid="video-validation-checks">
              <h4 style={{ margin: "0 0 6px", fontSize: "0.9rem" }}>Validation Checks</h4>
              <ul style={{ margin: 0, paddingLeft: "18px", fontSize: "0.85rem" }}>
                {selectedJob.validation_checks.map((chk) => (
                  <li key={chk.name}>
                    {chk.passed ? "PASS" : "FAIL"} — {chk.name}: {chk.detail}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {selectedJob.status === "completed" && selectedJob.validation_status === "passed" && (
            <div
              data-testid="video-preview-section"
              style={{
                display: "flex",
                flexDirection: "column",
                gap: "10px",
                paddingTop: "8px",
                borderTop: `1px solid ${theme.colors.border}`,
              }}
            >
              <div style={{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap" }}>
                <button
                  data-testid="video-preview-btn"
                  type="button"
                  onClick={() => handleLoadPreview(selectedJob.id)}
                  style={{
                    padding: "7px 14px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.accent}`,
                    backgroundColor: "#FFFFFF",
                    color: theme.colors.accent,
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  Preview Video
                </button>
                <select
                  data-testid="video-export-ratio-select"
                  value={exportRatio}
                  onChange={(e) =>
                    setExportRatio(e.target.value as "16:9" | "9:16" | "1:1")
                  }
                  style={{
                    padding: "7px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                  }}
                >
                  {selectedJob.render_outputs.map((out) => (
                    <option key={out.aspect_ratio} value={out.aspect_ratio}>
                      {out.aspect_ratio} ({out.width}x{out.height})
                    </option>
                  ))}
                </select>
                <button
                  data-testid="video-export-btn"
                  type="button"
                  onClick={() => handleExportMp4(selectedJob.id)}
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
                  Export MP4
                </button>
              </div>

              {previewData && (
                <div
                  data-testid="video-preview-player"
                  style={{
                    padding: "12px",
                    borderRadius: theme.radii.sm,
                    backgroundColor: theme.colors.surfaceMuted,
                    fontSize: "0.85rem",
                  }}
                >
                  <strong>Preview Ready:</strong> {previewData.title} (
                  {previewData.total_duration_seconds}s) —{" "}
                  {previewData.render_outputs.map((o) => `${o.aspect_ratio} (${o.size_bytes} B)`).join(", ")}
                  {previewData.subtitles_vtt && (
                    <pre
                      style={{
                        marginTop: "8px",
                        maxHeight: "120px",
                        overflow: "auto",
                        fontSize: "0.78rem",
                      }}
                    >
                      {previewData.subtitles_vtt}
                    </pre>
                  )}
                </div>
              )}

              {exportReceipt && (
                <div
                  data-testid="video-export-receipt"
                  style={{
                    padding: "10px 12px",
                    borderRadius: theme.radii.sm,
                    backgroundColor: "#ECFDF5",
                    border: "1px solid #A7F3D0",
                    color: "#065F46",
                    fontSize: "0.85rem",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "12px",
                  }}
                >
                  <span>
                    Exported <strong>{exportReceipt.filename}</strong> ({exportReceipt.size_bytes}{" "}
                    bytes, {exportReceipt.aspect_ratio})
                  </span>
                  <button
                    data-testid="video-download-btn"
                    type="button"
                    onClick={() => handleDownloadMp4(exportReceipt)}
                    style={{
                      padding: "5px 10px",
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

              {(() => {
                const activeScene =
                  studioScenes.find((s) => s.scene_number === selectedSceneNumber) ??
                  studioScenes[0] ??
                  null;
                const totalTimelineDuration = studioScenes.reduce(
                  (sum, s) => sum + Math.max(5, s.duration_seconds),
                  0
                );
                return (
                  <div
                    data-testid="video-editing-studio"
                    style={{
                      marginTop: "8px",
                      padding: "14px",
                      borderRadius: theme.radii.sm,
                      border: `1px solid ${theme.colors.border}`,
                      backgroundColor: "#FFFFFF",
                      display: "flex",
                      flexDirection: "column",
                      gap: "14px",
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
                      <h4 style={{ margin: 0, fontSize: "0.95rem", color: theme.colors.primary }}>
                        Video Editing Studio
                      </h4>
                      <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                        <span
                          data-testid="studio-autosave-status"
                          style={{
                            fontSize: "0.8rem",
                            color:
                              autosaveStatus === "error"
                                ? "#991B1B"
                                : autosaveStatus === "dirty" || autosaveStatus === "saving"
                                ? "#92400E"
                                : "#065F46",
                            fontWeight: 600,
                          }}
                        >
                          {autosaveStatus === "saving"
                            ? "Saving..."
                            : autosaveStatus === "dirty"
                            ? "Unsaved changes"
                            : autosaveStatus === "error"
                            ? "Save failed"
                            : "Saved"}
                        </span>
                        <button
                          data-testid="studio-save-btn"
                          type="button"
                          onClick={() => {
                            if (autosaveTimerRef.current) {
                              clearTimeout(autosaveTimerRef.current);
                            }
                            void saveStudioChanges(
                              selectedJob.id,
                              studioScenes,
                              studioBranding,
                              studioAspectRatios,
                              studioSubtitlesVtt
                            );
                          }}
                          style={{
                            padding: "6px 12px",
                            borderRadius: theme.radii.sm,
                            border: "none",
                            backgroundColor: theme.colors.accent,
                            color: "#FFFFFF",
                            fontWeight: 600,
                            fontSize: "0.82rem",
                            cursor: "pointer",
                          }}
                        >
                          Save Changes
                        </button>
                      </div>
                    </div>

                    {activeScene && (
                      <div
                        data-testid="studio-stage-preview"
                        style={{
                          padding: "14px",
                          borderRadius: theme.radii.sm,
                          border: `2px solid ${studioBranding.primary_color}`,
                          backgroundColor: "#0F172A",
                          color: "#F8FAFC",
                          display: "flex",
                          flexDirection: "column",
                          gap: "8px",
                        }}
                      >
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            fontSize: "0.78rem",
                            color: "#CBD5E1",
                          }}
                        >
                          <span>
                            Scene {activeScene.scene_number} ({exportRatio}) —{" "}
                            {activeScene.transition}
                          </span>
                          <span
                            style={{
                              padding: "2px 8px",
                              borderRadius: "4px",
                              backgroundColor: studioBranding.primary_color,
                              color: "#FFFFFF",
                              fontWeight: 600,
                            }}
                          >
                            {studioBranding.watermark_text || studioBranding.brand_name}
                          </span>
                        </div>
                        <div style={{ fontSize: "1rem", fontWeight: 700 }}>{activeScene.title}</div>
                        <div style={{ fontSize: "0.86rem", color: "#E2E8F0" }}>
                          {activeScene.narration}
                        </div>
                        <div style={{ fontSize: "0.78rem", color: "#94A3B8" }}>
                          Media: {activeScene.asset_title} ({activeScene.asset_license_type})
                          {activeScene.asset_media_url ? ` — ${activeScene.asset_media_url}` : ""}
                        </div>
                        {studioBranding.include_subtitles && studioSubtitlesVtt && (
                          <div
                            style={{
                              marginTop: "4px",
                              padding: "6px 10px",
                              borderRadius: "4px",
                              backgroundColor: "rgba(0,0,0,0.65)",
                              fontSize: "0.8rem",
                              textAlign: "center",
                            }}
                          >
                            {activeScene.narration}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Story 7.1: Interactive Scene Timeline */}
                    <div data-testid="video-timeline">
                      <div
                        style={{
                          fontSize: "0.82rem",
                          fontWeight: 600,
                          marginBottom: "6px",
                          color: theme.colors.text,
                        }}
                      >
                        Timeline ({totalTimelineDuration}s total)
                      </div>
                      <div style={{ display: "flex", gap: "6px", overflowX: "auto" }}>
                        {studioScenes.map((scene) => {
                          const isSelected = scene.scene_number === selectedSceneNumber;
                          const flexGrow = Math.max(1, scene.duration_seconds);
                          return (
                            <button
                              key={scene.scene_number}
                              type="button"
                              data-testid={`timeline-scene-${scene.scene_number}`}
                              onClick={() => setSelectedSceneNumber(scene.scene_number)}
                              style={{
                                flex: `${flexGrow} 1 120px`,
                                padding: "8px 10px",
                                borderRadius: theme.radii.sm,
                                border: `2px solid ${
                                  isSelected ? theme.colors.accent : theme.colors.border
                                }`,
                                backgroundColor: isSelected ? "#EFF6FF" : theme.colors.surfaceMuted,
                                textAlign: "left",
                                cursor: "pointer",
                                fontSize: "0.78rem",
                              }}
                            >
                              <div style={{ fontWeight: 700 }}>
                                S{scene.scene_number}: {scene.title}
                              </div>
                              <div style={{ color: theme.colors.textMuted }}>
                                {scene.start_time_seconds}s–{scene.end_time_seconds}s (
                                {scene.duration_seconds}s)
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </div>

                    {/* Story 7.1: Selected Scene Text & Image Replacement Editor */}
                    {activeScene && (
                      <div
                        data-testid="studio-scene-editor"
                        style={{
                          padding: "12px",
                          borderRadius: theme.radii.sm,
                          backgroundColor: theme.colors.surfaceMuted,
                          display: "flex",
                          flexDirection: "column",
                          gap: "10px",
                        }}
                      >
                        <div style={{ fontWeight: 600, fontSize: "0.86rem" }}>
                          Edit Scene {activeScene.scene_number}
                        </div>
                        <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr 1fr", gap: "8px" }}>
                          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.8rem" }}>
                            Scene Title
                            <input
                              data-testid="scene-title-input"
                              type="text"
                              value={activeScene.title}
                              onChange={(e) =>
                                updateSceneDraft(activeScene.scene_number, { title: e.target.value })
                              }
                              style={{
                                padding: "6px 8px",
                                borderRadius: theme.radii.sm,
                                border: `1px solid ${theme.colors.border}`,
                              }}
                            />
                          </label>
                          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.8rem" }}>
                            Duration (s)
                            <input
                              data-testid="scene-duration-input"
                              type="number"
                              min={5}
                              max={600}
                              value={activeScene.duration_seconds}
                              onChange={(e) =>
                                updateSceneDraft(activeScene.scene_number, {
                                  duration_seconds: Math.max(5, Number(e.target.value) || 5),
                                })
                              }
                              style={{
                                padding: "6px 8px",
                                borderRadius: theme.radii.sm,
                                border: `1px solid ${theme.colors.border}`,
                              }}
                            />
                          </label>
                          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.8rem" }}>
                            Transition
                            <select
                              data-testid="scene-transition-select"
                              value={activeScene.transition}
                              onChange={(e) =>
                                updateSceneDraft(activeScene.scene_number, {
                                  transition: e.target.value,
                                })
                              }
                              style={{
                                padding: "6px 8px",
                                borderRadius: theme.radii.sm,
                                border: `1px solid ${theme.colors.border}`,
                              }}
                            >
                              <option value="crossfade">crossfade</option>
                              <option value="slide_left">slide_left</option>
                              <option value="cut">cut</option>
                              <option value="dissolve">dissolve</option>
                            </select>
                          </label>
                        </div>

                        <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.8rem" }}>
                          Scene Narration / Text
                          <textarea
                            data-testid="scene-narration-input"
                            rows={2}
                            value={activeScene.narration}
                            onChange={(e) =>
                              updateSceneDraft(activeScene.scene_number, {
                                narration: e.target.value,
                              })
                            }
                            style={{
                              padding: "6px 8px",
                              borderRadius: theme.radii.sm,
                              border: `1px solid ${theme.colors.border}`,
                            }}
                          />
                        </label>

                        <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.8rem" }}>
                          Visual Instructions
                          <input
                            data-testid="scene-visual-input"
                            type="text"
                            value={activeScene.visual_instructions}
                            onChange={(e) =>
                              updateSceneDraft(activeScene.scene_number, {
                                visual_instructions: e.target.value,
                              })
                            }
                            style={{
                              padding: "6px 8px",
                              borderRadius: theme.radii.sm,
                              border: `1px solid ${theme.colors.border}`,
                            }}
                          />
                        </label>

                        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "8px" }}>
                          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.8rem" }}>
                            Replace Image / Media (Licensed Catalog)
                            <select
                              data-testid="scene-asset-preset-select"
                              value=""
                              onChange={(e) => {
                                const chosen = catalogAssets.find(
                                  (a) => a.external_asset_id === e.target.value
                                );
                                if (!chosen) return;
                                updateSceneDraft(activeScene.scene_number, {
                                  asset_type: chosen.asset_type,
                                  asset_title: chosen.title,
                                  asset_source_provider: chosen.source_provider,
                                  asset_license_type: chosen.license_type,
                                  asset_media_url: chosen.media_url,
                                });
                              }}
                              style={{
                                padding: "6px 8px",
                                borderRadius: theme.radii.sm,
                                border: `1px solid ${theme.colors.border}`,
                              }}
                            >
                              <option value="">Choose licensed asset...</option>
                              {catalogAssets.map((item) => (
                                <option key={item.external_asset_id} value={item.external_asset_id}>
                                  {item.title} ({item.license_type})
                                </option>
                              ))}
                            </select>
                          </label>
                          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.8rem" }}>
                            Asset Title
                            <input
                              data-testid="scene-asset-title-input"
                              type="text"
                              value={activeScene.asset_title}
                              onChange={(e) =>
                                updateSceneDraft(activeScene.scene_number, {
                                  asset_title: e.target.value,
                                })
                              }
                              style={{
                                padding: "6px 8px",
                                borderRadius: theme.radii.sm,
                                border: `1px solid ${theme.colors.border}`,
                              }}
                            />
                          </label>
                          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.8rem" }}>
                            Licensed Media URL
                            <input
                              data-testid="scene-asset-url-input"
                              type="text"
                              value={activeScene.asset_media_url ?? ""}
                              placeholder="https://assets.discoverx.ai/..."
                              onChange={(e) =>
                                updateSceneDraft(activeScene.scene_number, {
                                  asset_media_url: e.target.value,
                                })
                              }
                              style={{
                                padding: "6px 8px",
                                borderRadius: theme.radii.sm,
                                border: `1px solid ${theme.colors.border}`,
                              }}
                            />
                          </label>
                        </div>
                      </div>
                    )}

                    {/* Story 7.2: Audio, Subtitles, Branding & Aspect Ratio */}
                    <div
                      data-testid="studio-controls-grid"
                      style={{
                        display: "grid",
                        gridTemplateColumns: "1fr 1fr",
                        gap: "12px",
                      }}
                    >
                      <div
                        data-testid="studio-audio-panel"
                        style={{
                          padding: "12px",
                          borderRadius: theme.radii.sm,
                          backgroundColor: theme.colors.surfaceMuted,
                          display: "flex",
                          flexDirection: "column",
                          gap: "8px",
                          fontSize: "0.8rem",
                        }}
                      >
                        <div style={{ fontWeight: 600, fontSize: "0.85rem" }}>
                          Voiceover &amp; Audio
                        </div>
                        <label style={{ display: "flex", flexDirection: "column", gap: "3px" }}>
                          Voiceover Profile
                          <select
                            data-testid="studio-voice-profile-select"
                            value={studioBranding.voice_profile}
                            onChange={(e) => {
                              setStudioBranding((prev) => ({
                                ...prev,
                                voice_profile: e.target.value,
                              }));
                              markStudioDirty();
                            }}
                            style={{ padding: "6px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
                          >
                            <option value="neural-en-studio">neural-en-studio</option>
                            <option value="neural-en-warm">neural-en-warm</option>
                            <option value="neural-en-energetic">neural-en-energetic</option>
                            <option value="neural-es-studio">neural-es-studio</option>
                          </select>
                        </label>
                        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "8px" }}>
                          <label style={{ display: "flex", flexDirection: "column", gap: "3px" }}>
                            Voice Volume ({studioBranding.voiceover_volume}%)
                            <input
                              data-testid="studio-voice-volume-input"
                              type="number"
                              min={0}
                              max={100}
                              value={studioBranding.voiceover_volume}
                              onChange={(e) => {
                                setStudioBranding((prev) => ({
                                  ...prev,
                                  voiceover_volume: Math.min(100, Math.max(0, Number(e.target.value) || 0)),
                                }));
                                markStudioDirty();
                              }}
                              style={{ padding: "6px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
                            />
                          </label>
                          <label style={{ display: "flex", flexDirection: "column", gap: "3px" }}>
                            Speed
                            <select
                              data-testid="studio-voice-speed-select"
                              value={String(studioBranding.voiceover_speed)}
                              onChange={(e) => {
                                setStudioBranding((prev) => ({
                                  ...prev,
                                  voiceover_speed: Number(e.target.value) || 1.0,
                                }));
                                markStudioDirty();
                              }}
                              style={{ padding: "6px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
                            >
                              <option value="0.75">0.75x</option>
                              <option value="1">1.0x</option>
                              <option value="1.25">1.25x</option>
                              <option value="1.5">1.5x</option>
                            </select>
                          </label>
                        </div>
                        <label style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                          <input
                            data-testid="studio-bg-audio-checkbox"
                            type="checkbox"
                            checked={studioBranding.include_background_audio}
                            onChange={(e) => {
                              setStudioBranding((prev) => ({
                                ...prev,
                                include_background_audio: e.target.checked,
                              }));
                              markStudioDirty();
                            }}
                          />
                          Background Audio Track
                        </label>
                        <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: "8px" }}>
                          <select
                            data-testid="studio-bg-track-select"
                            value={studioBranding.background_audio_track}
                            onChange={(e) => {
                              setStudioBranding((prev) => ({
                                ...prev,
                                background_audio_track: e.target.value,
                              }));
                              markStudioDirty();
                            }}
                            style={{ padding: "6px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
                          >
                            <option value="ambient-tech-pulse-cc0">ambient-tech-pulse-cc0</option>
                            <option value="uplifting-corporate-cc0">uplifting-corporate-cc0</option>
                            <option value="minimal-lo-fi-cc0">minimal-lo-fi-cc0</option>
                          </select>
                          <input
                            data-testid="studio-bg-volume-input"
                            type="number"
                            min={0}
                            max={100}
                            value={studioBranding.background_audio_volume}
                            onChange={(e) => {
                              setStudioBranding((prev) => ({
                                ...prev,
                                background_audio_volume: Math.min(
                                  100,
                                  Math.max(0, Number(e.target.value) || 0)
                                ),
                              }));
                              markStudioDirty();
                            }}
                            style={{ padding: "6px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
                          />
                        </div>
                      </div>

                      <div
                        data-testid="studio-branding-panel"
                        style={{
                          padding: "12px",
                          borderRadius: theme.radii.sm,
                          backgroundColor: theme.colors.surfaceMuted,
                          display: "flex",
                          flexDirection: "column",
                          gap: "8px",
                          fontSize: "0.8rem",
                        }}
                      >
                        <div style={{ fontWeight: 600, fontSize: "0.85rem" }}>
                          Branding &amp; Aspect Ratio
                        </div>
                        <label style={{ display: "flex", flexDirection: "column", gap: "3px" }}>
                          Brand Name
                          <input
                            data-testid="studio-brand-name-input"
                            type="text"
                            value={studioBranding.brand_name}
                            onChange={(e) => {
                              setStudioBranding((prev) => ({
                                ...prev,
                                brand_name: e.target.value,
                              }));
                              markStudioDirty();
                            }}
                            style={{ padding: "6px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
                          />
                        </label>
                        <div style={{ display: "grid", gridTemplateColumns: "1fr 2fr", gap: "8px" }}>
                          <label style={{ display: "flex", flexDirection: "column", gap: "3px" }}>
                            Brand Color
                            <input
                              data-testid="studio-brand-color-input"
                              type="text"
                              value={studioBranding.primary_color}
                              onChange={(e) => {
                                setStudioBranding((prev) => ({
                                  ...prev,
                                  primary_color: e.target.value,
                                }));
                                markStudioDirty();
                              }}
                              style={{ padding: "6px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
                            />
                          </label>
                          <label style={{ display: "flex", flexDirection: "column", gap: "3px" }}>
                            Watermark Text
                            <input
                              data-testid="studio-watermark-input"
                              type="text"
                              value={studioBranding.watermark_text}
                              onChange={(e) => {
                                setStudioBranding((prev) => ({
                                  ...prev,
                                  watermark_text: e.target.value,
                                }));
                                markStudioDirty();
                              }}
                              style={{ padding: "6px", borderRadius: theme.radii.sm, border: `1px solid ${theme.colors.border}` }}
                            />
                          </label>
                        </div>
                        <div
                          data-testid="studio-aspect-ratio-panel"
                          style={{ display: "flex", gap: "12px", alignItems: "center", flexWrap: "wrap" }}
                        >
                          <span>Aspect Ratios:</span>
                          {ALL_RATIOS.map((ratio) => (
                            <label key={ratio} style={{ display: "flex", alignItems: "center", gap: "4px" }}>
                              <input
                                data-testid={`studio-ratio-${ratio.replace(":", "-")}`}
                                type="checkbox"
                                checked={studioAspectRatios.includes(ratio)}
                                onChange={() => toggleStudioAspectRatio(ratio)}
                              />
                              {ratio}
                            </label>
                          ))}
                        </div>
                      </div>
                    </div>

                    {/* Story 7.2: Subtitles Editor */}
                    <div
                      data-testid="studio-subtitles-panel"
                      style={{
                        padding: "12px",
                        borderRadius: theme.radii.sm,
                        backgroundColor: theme.colors.surfaceMuted,
                        display: "flex",
                        flexDirection: "column",
                        gap: "8px",
                        fontSize: "0.8rem",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                        <span style={{ fontWeight: 600, fontSize: "0.85rem" }}>Subtitles (WebVTT)</span>
                        <label style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                          <input
                            data-testid="studio-subtitles-checkbox"
                            type="checkbox"
                            checked={studioBranding.include_subtitles}
                            onChange={(e) => {
                              setStudioBranding((prev) => ({
                                ...prev,
                                include_subtitles: e.target.checked,
                              }));
                              markStudioDirty();
                            }}
                          />
                          Enable Subtitles
                        </label>
                      </div>
                      <textarea
                        data-testid="studio-subtitles-vtt-input"
                        rows={4}
                        value={studioSubtitlesVtt}
                        disabled={!studioBranding.include_subtitles}
                        onChange={(e) => {
                          setStudioSubtitlesVtt(e.target.value);
                          markStudioDirty();
                        }}
                        style={{
                          padding: "8px",
                          borderRadius: theme.radii.sm,
                          border: `1px solid ${theme.colors.border}`,
                          fontFamily: "monospace",
                          fontSize: "0.78rem",
                        }}
                      />
                    </div>
                  </div>
                );
              })()}
            </div>
          )}
        </div>
      )}

      <div
        data-testid="video-history-list"
        style={{
          padding: "16px",
          borderRadius: theme.radii.sm,
          border: `1px solid ${theme.colors.border}`,
        }}
      >
        <h3 style={{ margin: "0 0 10px", fontSize: "0.95rem", color: theme.colors.primary }}>
          Generation History ({jobs.length})
        </h3>
        {jobs.length === 0 ? (
          <p style={{ margin: 0, fontSize: "0.85rem", color: theme.colors.textMuted }}>
            No video jobs yet.
          </p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
            {jobs.map((job) => (
              <button
                key={job.id}
                type="button"
                data-testid={`video-history-item-${job.id}`}
                onClick={() => {
                  setSelectedJob(job);
                  setPreviewData(null);
                  setExportReceipt(null);
                }}
                style={{
                  textAlign: "left",
                  padding: "10px 12px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${
                    selectedJob?.id === job.id ? theme.colors.accent : theme.colors.border
                  }`,
                  backgroundColor: "#FFFFFF",
                  cursor: "pointer",
                  fontSize: "0.85rem",
                }}
              >
                <strong>{job.title}</strong> — {job.status} ({job.validation_status})
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
