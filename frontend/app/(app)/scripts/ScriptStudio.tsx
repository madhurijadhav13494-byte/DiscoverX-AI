"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

export interface ScriptSceneItem {
  scene_number: number;
  title: string;
  narration: string;
  visual_instructions: string;
  subtitle_text: string;
  duration_seconds: number;
}

export interface ScriptData {
  id: string;
  workspace_id: string;
  content_project_id: string;
  research_report_id: string | null;
  parent_script_id: string | null;
  title: string;
  language: string;
  tone: string;
  audience: string;
  video_format: string;
  duration_seconds: number;
  platform: string;
  content_category: string;
  is_translation: boolean;
  current_version_number: number;
  status: string;
  approval_status?: string;
  approved_at?: string | null;
  approval_notes?: string | null;
  hook: string;
  introduction: string;
  scenes: ScriptSceneItem[];
  visual_instructions: string;
  subtitle_text: string;
  conclusion: string;
  call_to_action: string;
  model_name: string;
  total_tokens: number;
  estimated_cost_usd: number;
  translation_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface ScriptVersionData {
  id: string;
  script_id: string;
  version_number: number;
  change_type: string;
  changed_section: string | null;
  change_summary: string | null;
  title: string;
  language: string;
  tone: string;
  hook: string;
  created_at: string;
}

export interface ResearchJobSummary {
  id: string;
  status: string;
  report_id: string | null;
  focus_prompt: string | null;
  created_at: string;
}

export function ScriptStudio() {
  const [token, setToken] = useState<string | null>(null);
  const [scripts, setScripts] = useState<ScriptData[]>([]);
  const [selectedScript, setSelectedScript] = useState<ScriptData | null>(null);
  const [versions, setVersions] = useState<ScriptVersionData[]>([]);
  const [researchReports, setResearchReports] = useState<ResearchJobSummary[]>([]);

  // Form state for project + script generation
  const [reportId, setReportId] = useState<string>("");
  const [topic, setTopic] = useState<string>("AI Coding Agents in Production");
  const [audience, setAudience] = useState<string>("developers");
  const [language, setLanguage] = useState<string>("en");
  const [tone, setTone] = useState<string>("engaging");
  const [videoFormat, setVideoFormat] = useState<string>("explainer");
  const [durationSeconds, setDurationSeconds] = useState<number>(180);
  const [platform, setPlatform] = useState<string>("youtube");
  const [contentCategory, setContentCategory] = useState<string>("tech_review");

  // Edit, per-scene, distraction-free, & translate state
  const [hookDraft, setHookDraft] = useState<string>("");
  const [introDraft, setIntroDraft] = useState<string>("");
  const [scenesDraft, setScenesDraft] = useState<ScriptSceneItem[]>([]);
  const [conclusionDraft, setConclusionDraft] = useState<string>("");
  const [ctaDraft, setCtaDraft] = useState<string>("");
  const [targetLanguage, setTargetLanguage] = useState<string>("es");
  const [distractionFree, setDistractionFree] = useState<boolean>(false);

  const [loading, setLoading] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    const stored = typeof window !== "undefined" ? localStorage.getItem(TOKEN_STORAGE_KEY) : null;
    setToken(stored);
  }, []);

  const authHeaders = useCallback((): Record<string, string> => {
    return token ? { Authorization: `Bearer ${token}` } : {};
  }, [token]);

  const syncDrafts = useCallback((script: ScriptData | null) => {
    if (!script) return;
    setHookDraft(script.hook);
    setIntroDraft(script.introduction);
    setScenesDraft(script.scenes ?? []);
    setConclusionDraft(script.conclusion);
    setCtaDraft(script.call_to_action);
  }, []);

  const loadVersions = useCallback(
    async (scriptId: string) => {
      if (!token) return;
      const resp = await fetch(`/api/v1/content/scripts/${scriptId}/versions`, {
        headers: authHeaders(),
      });
      if (resp.ok) {
        const data = (await resp.json()) as ScriptVersionData[];
        setVersions(data);
      }
    },
    [authHeaders, token]
  );

  const loadStudioData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setErrorMessage(null);
    try {
      const [scriptsResp, researchResp] = await Promise.all([
        fetch("/api/v1/content/scripts?limit=25", { headers: authHeaders() }),
        fetch("/api/v1/research?limit=25", { headers: authHeaders() }),
      ]);
      if (scriptsResp.ok) {
        const items = (await scriptsResp.json()) as ScriptData[];
        setScripts(items);
        const firstItem = items[0];
        if (firstItem) {
          setSelectedScript((prev) => {
            const next = prev ? items.find((s) => s.id === prev.id) ?? firstItem : firstItem;
            syncDrafts(next);
            return next;
          });
          await loadVersions(firstItem.id);
        }
      }
      if (researchResp.ok) {
        const jobs = (await researchResp.json()) as ResearchJobSummary[];
        setResearchReports(jobs.filter((j) => j.status === "completed" && j.report_id));
      }
    } catch {
      setErrorMessage("Failed to load script studio data.");
    } finally {
      setLoading(false);
    }
  }, [authHeaders, loadVersions, syncDrafts, token]);

  useEffect(() => {
    if (token) {
      void loadStudioData();
    }
  }, [loadStudioData, token]);

  async function handleGenerateScript(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !topic.trim()) return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const projectResp = await fetch("/api/v1/content/projects", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          title: topic.trim(),
          topic: topic.trim(),
          research_report_id: reportId || null,
          audience,
          language,
          tone,
          video_format: videoFormat,
          duration_seconds: durationSeconds,
          platform,
          content_category: contentCategory,
        }),
      });
      if (!projectResp.ok) {
        setErrorMessage("Failed to create content project.");
        return;
      }
      const project = (await projectResp.json()) as { id: string };

      const scriptResp = await fetch(`/api/v1/content/projects/${project.id}/scripts`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({}),
      });
      if (!scriptResp.ok) {
        setErrorMessage("Failed to generate script.");
        return;
      }
      const created = (await scriptResp.json()) as ScriptData;
      setScripts((prev) => [created, ...prev]);
      setSelectedScript(created);
      syncDrafts(created);
      await loadVersions(created.id);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSaveEdit(e?: React.FormEvent) {
    if (e) e.preventDefault();
    if (!token || !selectedScript) return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const resp = await fetch(`/api/v1/content/scripts/${selectedScript.id}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          hook: hookDraft,
          introduction: introDraft,
          scenes: scenesDraft,
          conclusion: conclusionDraft,
          call_to_action: ctaDraft,
          change_summary: "Updated script sections in Script Studio",
        }),
      });
      if (!resp.ok) {
        setErrorMessage("Failed to save script edits.");
        return;
      }
      const updated = (await resp.json()) as ScriptData;
      setSelectedScript(updated);
      syncDrafts(updated);
      setScripts((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      await loadVersions(updated.id);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRegenerateSection(
    section: "hook" | "conclusion" | "scenes",
    sceneNumber?: number
  ) {
    if (!token || !selectedScript) return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const resp = await fetch(`/api/v1/content/scripts/${selectedScript.id}/regenerate`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          section,
          scene_number: sceneNumber ?? null,
          instructions: sceneNumber
            ? `Refine scene ${sceneNumber} for ${selectedScript.platform}`
            : `Refine ${section} for ${selectedScript.platform}`,
        }),
      });
      if (!resp.ok) {
        setErrorMessage(`Failed to regenerate ${section}.`);
        return;
      }
      const updated = (await resp.json()) as ScriptData;
      setSelectedScript(updated);
      syncDrafts(updated);
      setScripts((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      await loadVersions(updated.id);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleTranslate() {
    if (!token || !selectedScript) return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const resp = await fetch(`/api/v1/content/scripts/${selectedScript.id}/translate`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          target_language: targetLanguage,
        }),
      });
      if (!resp.ok) {
        setErrorMessage("Failed to translate script.");
        return;
      }
      const translated = (await resp.json()) as ScriptData;
      setScripts((prev) => [translated, ...prev]);
      setSelectedScript(translated);
      syncDrafts(translated);
      await loadVersions(translated.id);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleApproveScript() {
    if (!token || !selectedScript) return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const resp = await fetch(`/api/v1/content/scripts/${selectedScript.id}/approve`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          status: "approved",
          notes: "Approved in Script Studio.",
        }),
      });
      if (!resp.ok) {
        setErrorMessage("Failed to approve script.");
        return;
      }
      const approved = (await resp.json()) as ScriptData;
      setSelectedScript(approved);
      setScripts((prev) => prev.map((s) => (s.id === approved.id ? approved : s)));
    } finally {
      setSubmitting(false);
    }
  }

  function updateSceneField(
    sceneNumber: number,
    field: "narration" | "visual_instructions" | "subtitle_text",
    value: string
  ) {
    setScenesDraft((prev) =>
      prev.map((scene) =>
        scene.scene_number === sceneNumber ? { ...scene, [field]: value } : scene
      )
    );
  }

  if (!token) {
    return (
      <div
        data-testid="script-auth-required"
        style={{
          padding: "16px",
          borderRadius: theme.radii.sm,
          border: `1px solid ${theme.colors.border}`,
          backgroundColor: theme.colors.surfaceMuted,
        }}
      >
        <p style={{ margin: "0 0 8px 0" }}>
          Sign in via Settings to configure content projects, generate scripts, edit versions, and
          translate across languages.
        </p>
        <Link href="/settings" style={{ color: theme.colors.accent, fontWeight: 600 }}>
          Go to Settings & Auth
        </Link>
      </div>
    );
  }

  return (
    <div data-testid="script-studio-panel" style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
      {!distractionFree ? (
        <form
          data-testid="script-generate-form"
          onSubmit={handleGenerateScript}
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
            gap: "12px",
            padding: "16px",
            borderRadius: theme.radii.sm,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.surfaceMuted,
          }}
        >
          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            <span>Topic</span>
            <input
              data-testid="script-topic-input"
              type="text"
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              required
              style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
            />
          </label>

          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            <span>Research Report (Optional)</span>
            <select
              data-testid="script-report-select"
              value={reportId}
              onChange={(e) => setReportId(e.target.value)}
              style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
            >
              <option value="">Manual topic (no report)</option>
              {researchReports.map((r) => (
                <option key={r.id} value={r.report_id ?? ""}>
                  Report {r.report_id?.slice(0, 8)} {r.focus_prompt ? `(${r.focus_prompt})` : ""}
                </option>
              ))}
            </select>
          </label>

          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            <span>Audience</span>
            <select
              data-testid="script-audience-select"
              value={audience}
              onChange={(e) => setAudience(e.target.value)}
              style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
            >
              <option value="developers">Developers</option>
              <option value="founders">Founders</option>
              <option value="general_tech">General Tech</option>
              <option value="executives">Executives</option>
            </select>
          </label>

          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            <span>Language</span>
            <select
              data-testid="script-language-select"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
            >
              <option value="en">English (en)</option>
              <option value="es">Spanish (es)</option>
              <option value="fr">French (fr)</option>
              <option value="de">German (de)</option>
              <option value="ja">Japanese (ja)</option>
              <option value="pt">Portuguese (pt)</option>
            </select>
          </label>

          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            <span>Tone</span>
            <select
              data-testid="script-tone-select"
              value={tone}
              onChange={(e) => setTone(e.target.value)}
              style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
            >
              <option value="engaging">Engaging</option>
              <option value="educational">Educational</option>
              <option value="analytical">Analytical</option>
              <option value="executive">Executive</option>
            </select>
          </label>

          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            <span>Format</span>
            <select
              data-testid="script-format-select"
              value={videoFormat}
              onChange={(e) => setVideoFormat(e.target.value)}
              style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
            >
              <option value="explainer">Explainer</option>
              <option value="short">Short</option>
              <option value="deep_dive">Deep Dive</option>
              <option value="news_brief">News Brief</option>
            </select>
          </label>

          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            <span>Duration (sec)</span>
            <input
              data-testid="script-duration-input"
              type="number"
              min={15}
              max={3600}
              value={durationSeconds}
              onChange={(e) => setDurationSeconds(Number(e.target.value) || 60)}
              style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
            />
          </label>

          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            <span>Platform</span>
            <select
              data-testid="script-platform-select"
              value={platform}
              onChange={(e) => setPlatform(e.target.value)}
              style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
            >
              <option value="youtube">YouTube</option>
              <option value="linkedin">LinkedIn</option>
              <option value="tiktok">TikTok</option>
              <option value="x">X</option>
            </select>
          </label>

          <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
            <span>Category</span>
            <select
              data-testid="script-category-select"
              value={contentCategory}
              onChange={(e) => setContentCategory(e.target.value)}
              style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
            >
              <option value="tech_review">Tech Review</option>
              <option value="tutorial">Tutorial</option>
              <option value="industry_news">Industry News</option>
              <option value="product_launch">Product Launch</option>
            </select>
          </label>

          <div style={{ display: "flex", alignItems: "flex-end" }}>
            <button
              data-testid="script-generate-btn"
              type="submit"
              disabled={submitting}
              style={{
                width: "100%",
                padding: "10px 14px",
                borderRadius: "6px",
                border: "none",
                backgroundColor: theme.colors.accent,
                color: "#ffffff",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              {submitting ? "Generating..." : "Generate Script"}
            </button>
          </div>
        </form>
      ) : null}

      {errorMessage ? (
        <p data-testid="script-error" style={{ margin: 0, color: "#991B1B" }}>
          {errorMessage}
        </p>
      ) : null}

      {!distractionFree ? (
        <div data-testid="scripts-list" style={{ display: "flex", flexWrap: "wrap", gap: "8px" }}>
          {loading ? (
            <span>Loading scripts...</span>
          ) : scripts.length === 0 ? (
            <span style={{ color: theme.colors.textMuted }}>
              No scripts yet. Generate your first script above.
            </span>
          ) : (
            scripts.map((s) => (
              <button
                key={s.id}
                type="button"
                data-testid={`script-select-${s.id}`}
                onClick={() => {
                  setSelectedScript(s);
                  syncDrafts(s);
                  void loadVersions(s.id);
                }}
                style={{
                  padding: "8px 12px",
                  borderRadius: "6px",
                  border: `1px solid ${selectedScript?.id === s.id ? theme.colors.accent : theme.colors.border}`,
                  backgroundColor: selectedScript?.id === s.id ? "#EEF2FF" : "#FFFFFF",
                  cursor: "pointer",
                  fontSize: "0.85rem",
                }}
              >
                {s.title} · v{s.current_version_number} ({s.language})
              </button>
            ))
          )}
        </div>
      ) : null}

      {selectedScript ? (
        <div
          data-testid="script-editor-view"
          style={{
            display: "flex",
            flexDirection: "column",
            gap: "16px",
            padding: distractionFree ? "24px" : "16px",
            borderRadius: theme.radii.sm,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: "#FFFFFF",
          }}
        >
          {/* Floating / sticky distraction-free toolbar */}
          <div
            data-testid="script-floating-toolbar"
            style={{
              position: "sticky",
              top: "12px",
              zIndex: 10,
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: "8px",
              padding: "10px 12px",
              borderRadius: "8px",
              border: `1px solid ${theme.colors.border}`,
              backgroundColor: "rgba(248, 250, 252, 0.95)",
              backdropFilter: "blur(6px)",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
              <button
                data-testid="script-distraction-free-toggle"
                type="button"
                onClick={() => setDistractionFree((prev) => !prev)}
                style={{
                  padding: "6px 10px",
                  borderRadius: "6px",
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: distractionFree ? theme.colors.primary : "#FFFFFF",
                  color: distractionFree ? "#FFFFFF" : theme.colors.primary,
                  fontSize: "0.8rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {distractionFree ? "Exit Distraction-Free" : "Distraction-Free Mode"}
              </button>
              <span
                data-testid="script-approval-badge"
                style={{
                  padding: "4px 8px",
                  borderRadius: "999px",
                  fontSize: "0.75rem",
                  fontWeight: 600,
                  backgroundColor:
                    selectedScript.approval_status === "approved" ? "#DCFCE7" : "#FEF3C7",
                  color: selectedScript.approval_status === "approved" ? "#166534" : "#92400E",
                }}
              >
                {selectedScript.approval_status === "approved" ? "Approved" : "Pending Approval"}
              </span>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
              <button
                type="button"
                disabled={submitting}
                onClick={() => void handleSaveEdit()}
                style={{
                  padding: "6px 12px",
                  borderRadius: "6px",
                  border: "none",
                  backgroundColor: theme.colors.primary,
                  color: "#FFFFFF",
                  fontSize: "0.8rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Save Draft
              </button>
              <button
                data-testid="script-approve-btn"
                type="button"
                disabled={submitting || selectedScript.approval_status === "approved"}
                onClick={() => void handleApproveScript()}
                style={{
                  padding: "6px 12px",
                  borderRadius: "6px",
                  border: "none",
                  backgroundColor: "#15803D",
                  color: "#FFFFFF",
                  fontSize: "0.8rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {selectedScript.approval_status === "approved" ? "Approved" : "Approve Script"}
              </button>
            </div>
          </div>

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
              <h2 style={{ margin: 0, fontSize: "1.1rem" }}>{selectedScript.title}</h2>
              <p style={{ margin: "4px 0 0 0", fontSize: "0.8rem", color: theme.colors.textMuted }}>
                Version {selectedScript.current_version_number} · {selectedScript.language} ·{" "}
                {selectedScript.tone} · {selectedScript.platform}
                {selectedScript.parent_script_id
                  ? ` · Translation of ${selectedScript.parent_script_id.slice(0, 8)}`
                  : ""}
              </p>
            </div>
            <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
              <select
                data-testid="script-translate-language-select"
                value={targetLanguage}
                onChange={(e) => setTargetLanguage(e.target.value)}
                style={{ padding: "6px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
              >
                <option value="es">Spanish (es)</option>
                <option value="fr">French (fr)</option>
                <option value="de">German (de)</option>
                <option value="ja">Japanese (ja)</option>
                <option value="pt">Portuguese (pt)</option>
              </select>
              <button
                data-testid="script-translate-btn"
                type="button"
                disabled={submitting}
                onClick={handleTranslate}
                style={{
                  padding: "7px 12px",
                  borderRadius: "6px",
                  border: `1px solid ${theme.colors.accent}`,
                  backgroundColor: "#FFFFFF",
                  color: theme.colors.accent,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Translate Script
              </button>
            </div>
          </div>

          <form onSubmit={handleSaveEdit} style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
            <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span>Hook</span>
                <button
                  data-testid="script-regenerate-hook-btn"
                  type="button"
                  onClick={() => void handleRegenerateSection("hook")}
                  style={{ fontSize: "0.75rem", cursor: "pointer" }}
                >
                  Regenerate Hook
                </button>
              </div>
              <textarea
                data-testid="script-hook-input"
                rows={2}
                value={hookDraft}
                onChange={(e) => setHookDraft(e.target.value)}
                style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
              />
            </label>

            <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
              <span>Introduction</span>
              <textarea
                data-testid="script-intro-input"
                rows={2}
                value={introDraft}
                onChange={(e) => setIntroDraft(e.target.value)}
                style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
              />
            </label>

            <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
              <strong style={{ fontSize: "0.85rem" }}>Scenes ({scenesDraft.length})</strong>
              {scenesDraft.map((scene) => (
                <div
                  key={scene.scene_number}
                  data-testid={`script-scene-card-${scene.scene_number}`}
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    gap: "6px",
                    padding: "10px",
                    borderRadius: "6px",
                    backgroundColor: theme.colors.surfaceMuted,
                    border: `1px solid ${theme.colors.border}`,
                    fontSize: "0.85rem",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <strong>
                      {scene.title} ({scene.duration_seconds}s)
                    </strong>
                    <button
                      data-testid={`script-regenerate-scene-${scene.scene_number}-btn`}
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleRegenerateSection("scenes", scene.scene_number)}
                      style={{ fontSize: "0.75rem", cursor: "pointer" }}
                    >
                      Regenerate Scene {scene.scene_number}
                    </button>
                  </div>
                  <textarea
                    data-testid={`script-scene-${scene.scene_number}-narration`}
                    rows={2}
                    value={scene.narration}
                    onChange={(e) =>
                      updateSceneField(scene.scene_number, "narration", e.target.value)
                    }
                    style={{ padding: "6px", borderRadius: "4px", border: `1px solid ${theme.colors.border}` }}
                  />
                  <input
                    data-testid={`script-scene-${scene.scene_number}-visuals`}
                    type="text"
                    value={scene.visual_instructions}
                    onChange={(e) =>
                      updateSceneField(scene.scene_number, "visual_instructions", e.target.value)
                    }
                    style={{
                      padding: "6px",
                      borderRadius: "4px",
                      border: `1px solid ${theme.colors.border}`,
                      color: theme.colors.textMuted,
                    }}
                  />
                  <input
                    data-testid={`script-scene-${scene.scene_number}-subtitles`}
                    type="text"
                    value={scene.subtitle_text}
                    onChange={(e) =>
                      updateSceneField(scene.scene_number, "subtitle_text", e.target.value)
                    }
                    style={{
                      padding: "6px",
                      borderRadius: "4px",
                      border: `1px solid ${theme.colors.border}`,
                      color: theme.colors.textMuted,
                    }}
                  />
                </div>
              ))}
            </div>

            <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span>Conclusion</span>
                <button
                  data-testid="script-regenerate-conclusion-btn"
                  type="button"
                  onClick={() => void handleRegenerateSection("conclusion")}
                  style={{ fontSize: "0.75rem", cursor: "pointer" }}
                >
                  Regenerate Conclusion
                </button>
              </div>
              <textarea
                data-testid="script-conclusion-input"
                rows={2}
                value={conclusionDraft}
                onChange={(e) => setConclusionDraft(e.target.value)}
                style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
              />
            </label>

            <label style={{ display: "flex", flexDirection: "column", gap: "4px", fontSize: "0.85rem" }}>
              <span>Call to Action</span>
              <input
                data-testid="script-cta-input"
                type="text"
                value={ctaDraft}
                onChange={(e) => setCtaDraft(e.target.value)}
                style={{ padding: "8px", borderRadius: "6px", border: `1px solid ${theme.colors.border}` }}
              />
            </label>

            <div>
              <button
                data-testid="script-save-btn"
                type="submit"
                disabled={submitting}
                style={{
                  padding: "8px 16px",
                  borderRadius: "6px",
                  border: "none",
                  backgroundColor: theme.colors.primary,
                  color: "#FFFFFF",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Save Script Version
              </button>
            </div>
          </form>

          <div
            data-testid="script-versions-list"
            style={{ borderTop: `1px solid ${theme.colors.border}`, paddingTop: "12px" }}
          >
            <strong style={{ fontSize: "0.85rem" }}>Version History ({versions.length})</strong>
            <ul style={{ margin: "8px 0 0 0", paddingLeft: "18px", fontSize: "0.82rem" }}>
              {versions.map((v) => (
                <li key={v.id}>
                  v{v.version_number} · {v.change_type}
                  {v.changed_section ? ` (${v.changed_section})` : ""} —{" "}
                  {v.change_summary ?? v.title}
                </li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}
    </div>
  );
}
