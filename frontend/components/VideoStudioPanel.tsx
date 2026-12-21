"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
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
  copyright_cleared: boolean;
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
      const [scriptsResp, jobsResp] = await Promise.all([
        fetch("/api/v1/content/scripts?limit=25", { headers: authHeaders() }),
        fetch("/api/v1/videos?limit=25", { headers: authHeaders() }),
      ]);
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
                  }}
                >
                  Exported <strong>{exportReceipt.filename}</strong> ({exportReceipt.size_bytes}{" "}
                  bytes, {exportReceipt.aspect_ratio})
                </div>
              )}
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
