"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

export interface ResearchDiscoveryOption {
  id: string;
  title: string;
  primary_category: string;
  importance_score: number;
}

export interface ResearchJobItem {
  id: string;
  workspace_id: string;
  discovery_event_id: string;
  parent_job_id: string | null;
  agent_run_id: string | null;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  focus_prompt: string | null;
  model_name: string;
  tools_used: string[];
  max_steps: number;
  steps_taken: number;
  max_tokens: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  duration_ms: number;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  report_id: string | null;
}

export interface ClaimCitationItem {
  source_title: string;
  source_url: string | null;
  publisher: string | null;
  published_at: string | null;
  excerpt: string;
}

export interface ResearchClaimItem {
  id: string;
  section: string;
  statement: string;
  claim_type: "verified_fact" | "interpretation" | "uncertain";
  verification_status: "verified" | "partially_verified" | "unverified";
  citations: ClaimCitationItem[];
  confidence_note: string;
}

export interface ResearchSourceItem {
  title: string;
  url: string | null;
  publisher: string | null;
  published_at: string | null;
  source_type: "primary_announcement" | "supporting_source" | "documentation";
  verification_status: "verified" | "partially_verified" | "unverified";
}

export interface TechnologyComparisonItem {
  name: string;
  category: string;
  relationship: string;
  key_differences: string[];
  reference_discovery_id: string | null;
}

export interface ResearchReportData {
  id: string;
  workspace_id: string;
  research_job_id: string;
  discovery_event_id: string;
  title: string;
  overview: string;
  what_happened: string;
  why_it_matters: string;
  how_it_works: string;
  architecture: string | null;
  features: string[];
  advantages: string[];
  limitations: string[];
  use_cases: string[];
  comparisons: TechnologyComparisonItem[];
  developer_opportunities: string[];
  sources: ResearchSourceItem[];
  claims: ResearchClaimItem[];
  unverified_claims: ResearchClaimItem[];
  approval_status?: "pending" | "approved" | "rejected" | "changes_requested";
  approved_by_user_id?: string | null;
  approved_at?: string | null;
  approval_notes?: string | null;
  created_at: string;
  updated_at: string;
}

const CLAIM_STYLE: Record<
  ResearchClaimItem["claim_type"],
  { label: string; border: string; bg: string; badgeBg: string; badgeText: string }
> = {
  verified_fact: {
    label: "Verified Fact",
    border: "#16a34a",
    bg: "#f0fdf4",
    badgeBg: "#dcfce7",
    badgeText: "#166534",
  },
  interpretation: {
    label: "Interpretation",
    border: "#2563eb",
    bg: "#eff6ff",
    badgeBg: "#dbeafe",
    badgeText: "#1e40af",
  },
  uncertain: {
    label: "Uncertain / Unverified",
    border: "#dc2626",
    bg: "#fef2f2",
    badgeBg: "#fee2e2",
    badgeText: "#991b1b",
  },
};

const MODEL_OPTIONS = [
  { id: "research-verifier-v1", label: "Research Verifier v1 (Deterministic)" },
  { id: "openai/gpt-4o-mini", label: "OpenAI GPT-4o Mini (OpenRouter)" },
  { id: "anthropic/claude-3.5-haiku", label: "Anthropic Claude 3.5 Haiku (OpenRouter)" },
  { id: "google/gemini-2.0-flash-001", label: "Google Gemini 2.0 Flash (OpenRouter)" },
];

export function ResearchStudio() {
  const [token, setToken] = useState<string | null>(null);
  const [discoveries, setDiscoveries] = useState<ResearchDiscoveryOption[]>([]);
  const [selectedDiscoveryId, setSelectedDiscoveryId] = useState("");
  const [selectedModel, setSelectedModel] = useState("research-verifier-v1");
  const [focusPrompt, setFocusPrompt] = useState("");
  const [followupPrompt, setFollowupPrompt] = useState("");

  const [jobs, setJobs] = useState<ResearchJobItem[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [report, setReport] = useState<ResearchReportData | null>(null);

  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    const stored = typeof window !== "undefined" ? localStorage.getItem(TOKEN_STORAGE_KEY) : null;
    setToken(stored);
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      const qDisc = params.get("discoveryId");
      if (qDisc) setSelectedDiscoveryId(qDisc);
    }
  }, []);

  const authHeaders = useCallback((): Record<string, string> => {
    return token ? { Authorization: `Bearer ${token}` } : {};
  }, [token]);

  const loadReport = useCallback(
    async (jobId: string) => {
      if (!token) return;
      const resp = await fetch(`/api/v1/research/${jobId}/report`, {
        headers: authHeaders(),
      });
      if (resp.ok) {
        const data = (await resp.json()) as ResearchReportData;
        setReport(data);
      } else {
        setReport(null);
      }
    },
    [authHeaders, token]
  );

  const loadWorkspaceData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setErrorMessage(null);
    try {
      const [discResp, jobsResp] = await Promise.all([
        fetch("/api/v1/discoveries?limit=25", { headers: authHeaders() }),
        fetch("/api/v1/research?limit=25", { headers: authHeaders() }),
      ]);
      if (discResp.ok) {
        const discData = (await discResp.json()) as { items?: ResearchDiscoveryOption[] };
        const items = discData.items ?? [];
        setDiscoveries(items);
        const firstDisc = items[0];
        if (!selectedDiscoveryId && firstDisc) {
          setSelectedDiscoveryId(firstDisc.id);
        }
      }
      if (jobsResp.ok) {
        const jobItems = (await jobsResp.json()) as ResearchJobItem[];
        setJobs(jobItems);
        const firstJob = jobItems[0];
        if (firstJob && !selectedJobId) {
          setSelectedJobId(firstJob.id);
          if (firstJob.status === "completed") {
            await loadReport(firstJob.id);
          }
        }
      }
    } catch {
      setErrorMessage("Failed to load research workspace data.");
    } finally {
      setLoading(false);
    }
  }, [authHeaders, loadReport, selectedDiscoveryId, selectedJobId, token]);

  useEffect(() => {
    if (token) {
      void loadWorkspaceData();
    }
  }, [token, loadWorkspaceData]);

  const selectedJob = jobs.find((j) => j.id === selectedJobId) ?? null;

  useEffect(() => {
    if (!token || !selectedJob) return;
    if (selectedJob.status !== "queued" && selectedJob.status !== "running") {
      return;
    }
    const timer = setInterval(async () => {
      const resp = await fetch(`/api/v1/research/${selectedJob.id}/status`, {
        headers: authHeaders(),
      });
      if (!resp.ok) return;
      const updated = (await resp.json()) as ResearchJobItem;
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      if (updated.status === "completed") {
        await loadReport(updated.id);
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [authHeaders, loadReport, selectedJob, token]);

  const handleStartResearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedDiscoveryId) return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const resp = await fetch("/api/v1/research", {
        method: "POST",
        headers: {
          ...authHeaders(),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          discovery_event_id: selectedDiscoveryId,
          focus_prompt: focusPrompt.trim() || null,
          model_name: selectedModel,
        }),
      });
      if (!resp.ok) {
        const body = await resp.text();
        setErrorMessage(`Failed to start research: ${body}`);
        return;
      }
      const created = (await resp.json()) as ResearchJobItem;
      setJobs((prev) => [created, ...prev]);
      setSelectedJobId(created.id);
      setFocusPrompt("");
      if (created.status === "completed") {
        await loadReport(created.id);
      } else {
        setReport(null);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelJob = async (jobId: string) => {
    if (!token) return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const resp = await fetch(`/api/v1/research/${jobId}/cancel`, {
        method: "POST",
        headers: authHeaders(),
      });
      if (!resp.ok) {
        const body = await resp.text();
        setErrorMessage(`Failed to cancel job: ${body}`);
        return;
      }
      const updated = (await resp.json()) as ResearchJobItem;
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
    } finally {
      setSubmitting(false);
    }
  };

  const handleApproveReport = async (
    decision: "approved" | "rejected" | "changes_requested"
  ) => {
    if (!token || !selectedJob) return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const resp = await fetch(`/api/v1/research/${selectedJob.id}/report/approve`, {
        method: "POST",
        headers: {
          ...authHeaders(),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ decision }),
      });
      if (!resp.ok) {
        const body = await resp.text();
        setErrorMessage(`Failed to update report approval: ${body}`);
        return;
      }
      const updated = (await resp.json()) as ResearchReportData;
      setReport(updated);
    } finally {
      setSubmitting(false);
    }
  };

  const handleFollowupResearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedJob || !followupPrompt.trim()) return;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const resp = await fetch(`/api/v1/research/${selectedJob.id}/follow-up`, {
        method: "POST",
        headers: {
          ...authHeaders(),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          focus_prompt: followupPrompt.trim(),
          model_name: selectedModel,
        }),
      });
      if (!resp.ok) {
        const body = await resp.text();
        setErrorMessage(`Failed to request additional research: ${body}`);
        return;
      }
      const created = (await resp.json()) as ResearchJobItem;
      setJobs((prev) => [created, ...prev]);
      setSelectedJobId(created.id);
      setFollowupPrompt("");
      if (created.status === "completed") {
        await loadReport(created.id);
      } else {
        setReport(null);
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (!token) {
    return (
      <div data-testid="research-workspace-panel" style={{ display: "grid", gap: "12px" }}>
        <p data-testid="research-auth-required" style={{ margin: 0, color: theme.colors.textMuted }}>
          Sign in to run verified AI research jobs and review structured reports.
        </p>
        <Link
          href="/settings"
          style={{
            color: theme.colors.primary,
            fontWeight: 600,
            textDecoration: "none",
          }}
        >
          Go to Account Settings to Sign In →
        </Link>
      </div>
    );
  }

  return (
    <div data-testid="research-workspace-panel" style={{ display: "grid", gap: "16px" }}>
      {errorMessage && (
        <div
          role="alert"
          style={{
            padding: "10px 12px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#fee2e2",
            color: "#991b1b",
            fontSize: "0.9rem",
          }}
        >
          {errorMessage}
        </div>
      )}

      <div
        data-testid="research-studio-three-column"
        style={{
          display: "grid",
          gridTemplateColumns: "minmax(260px, 1fr) minmax(380px, 2fr) minmax(260px, 1fr)",
          gap: "16px",
          alignItems: "start",
        }}
      >
        {/* Column 1: Research Queue, Launch Controls & Jobs */}
        <section
          data-testid="research-studio-col-jobs"
          style={{
            display: "grid",
            gap: "14px",
            padding: "14px",
            borderRadius: theme.radii.md,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.background,
          }}
        >
          <h3 style={{ margin: 0, fontSize: "1rem" }}>Research Queue</h3>
          <form
            data-testid="research-start-form"
            onSubmit={handleStartResearch}
            style={{ display: "grid", gap: "10px" }}
          >
            <label style={{ display: "grid", gap: "4px", fontSize: "0.85rem", fontWeight: 600 }}>
              Discovery Event
              <select
                data-testid="research-discovery-select"
                value={selectedDiscoveryId}
                onChange={(e) => setSelectedDiscoveryId(e.target.value)}
                style={{
                  padding: "8px 10px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                }}
              >
                {discoveries.length === 0 && <option value="">No discoveries available</option>}
                {discoveries.map((disc) => (
                  <option key={disc.id} value={disc.id}>
                    [{disc.primary_category}] {disc.title} ({disc.importance_score.toFixed(1)})
                  </option>
                ))}
              </select>
            </label>

            <label style={{ display: "grid", gap: "4px", fontSize: "0.85rem", fontWeight: 600 }}>
              AI Provider / Model
              <select
                data-testid="research-model-select"
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                style={{
                  padding: "8px 10px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                }}
              >
                {MODEL_OPTIONS.map((opt) => (
                  <option key={opt.id} value={opt.id}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label style={{ display: "grid", gap: "4px", fontSize: "0.85rem", fontWeight: 600 }}>
              Research Focus (Optional)
              <input
                data-testid="research-focus-input"
                type="text"
                placeholder="e.g., Verify benchmark claims and architecture"
                value={focusPrompt}
                onChange={(e) => setFocusPrompt(e.target.value)}
                style={{
                  padding: "8px 10px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                }}
              />
            </label>

            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <button
                type="submit"
                data-testid="research-start-btn"
                disabled={submitting || !selectedDiscoveryId}
                style={{
                  flex: 1,
                  padding: "8px 12px",
                  borderRadius: theme.radii.sm,
                  border: "none",
                  backgroundColor: theme.colors.primary,
                  color: theme.colors.surface,
                  fontWeight: 600,
                  cursor: submitting || !selectedDiscoveryId ? "not-allowed" : "pointer",
                }}
              >
                {submitting ? "Running..." : "Start Deep Research"}
              </button>
              <button
                type="button"
                data-testid="research-refresh-btn"
                onClick={() => void loadWorkspaceData()}
                disabled={loading}
                style={{
                  padding: "8px 12px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                  cursor: "pointer",
                }}
              >
                Refresh
              </button>
            </div>
          </form>

          <div style={{ display: "grid", gap: "8px" }}>
            <div style={{ fontSize: "0.85rem", fontWeight: 600 }}>
              Jobs ({jobs.length})
            </div>
            <div data-testid="research-jobs-list" style={{ display: "grid", gap: "8px" }}>
              {jobs.length === 0 ? (
                <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.85rem" }}>
                  No research jobs yet. Select a discovery and start deep research.
                </p>
              ) : (
                jobs.map((job) => {
                  const isSelected = job.id === selectedJobId;
                  const canCancel = job.status === "queued" || job.status === "running";
                  return (
                    <div
                      key={job.id}
                      data-testid={`research-job-${job.id}`}
                      style={{
                        display: "grid",
                        gap: "6px",
                        padding: "10px",
                        borderRadius: theme.radii.sm,
                        border: `1px solid ${isSelected ? theme.colors.primary : theme.colors.border}`,
                        backgroundColor: isSelected ? "#f8fafc" : theme.colors.surface,
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedJobId(job.id);
                          if (job.status === "completed") {
                            void loadReport(job.id);
                          } else {
                            setReport(null);
                          }
                        }}
                        style={{
                          textAlign: "left",
                          border: "none",
                          background: "transparent",
                          padding: 0,
                          cursor: "pointer",
                          display: "grid",
                          gap: "4px",
                        }}
                      >
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            gap: "6px",
                          }}
                        >
                          <span style={{ fontWeight: 600, fontSize: "0.86rem" }}>
                            {job.focus_prompt ? job.focus_prompt : "Full Discovery Verification"}
                          </span>
                          <span
                            data-testid={`research-job-status-${job.id}`}
                            style={{
                              fontSize: "0.72rem",
                              fontWeight: 700,
                              padding: "2px 6px",
                              borderRadius: theme.radii.sm,
                              backgroundColor:
                                job.status === "completed"
                                  ? "#dcfce7"
                                  : job.status === "failed" || job.status === "cancelled"
                                    ? "#fee2e2"
                                    : "#fef3c7",
                              color:
                                job.status === "completed"
                                  ? "#166534"
                                  : job.status === "failed" || job.status === "cancelled"
                                    ? "#991b1b"
                                    : "#92400e",
                            }}
                          >
                            {job.status}
                          </span>
                        </div>
                        <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>
                          {job.model_name} · {job.total_tokens} tok · $
                          {job.estimated_cost_usd.toFixed(5)}
                        </div>
                      </button>
                      {canCancel && (
                        <button
                          type="button"
                          data-testid={`research-cancel-btn-${job.id}`}
                          onClick={() => void handleCancelJob(job.id)}
                          disabled={submitting}
                          style={{
                            padding: "4px 8px",
                            borderRadius: theme.radii.sm,
                            border: "1px solid #fecaca",
                            backgroundColor: "#fef2f2",
                            color: "#991b1b",
                            fontSize: "0.75rem",
                            fontWeight: 600,
                            cursor: "pointer",
                          }}
                        >
                          Cancel Job
                        </button>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </section>

        {/* Column 2: Structured Report & Claim Verification */}
        <section
          data-testid="research-studio-col-report"
          style={{
            display: "grid",
            gap: "14px",
          }}
        >
          {!report ? (
            <div
              style={{
                padding: "24px",
                borderRadius: theme.radii.md,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surface,
                color: theme.colors.textMuted,
              }}
            >
              Select a completed research job or launch a new run to review the structured report.
            </div>
          ) : (
            <article
              data-testid="research-report-view"
              style={{
                padding: "18px",
                borderRadius: theme.radii.md,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surface,
                display: "grid",
                gap: "16px",
              }}
            >
              <header
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  gap: "12px",
                  flexWrap: "wrap",
                }}
              >
                <div style={{ display: "grid", gap: "4px" }}>
                  <h3 style={{ margin: 0 }}>{report.title}</h3>
                  <span
                    data-testid="research-approval-status"
                    style={{
                      display: "inline-block",
                      width: "fit-content",
                      fontSize: "0.75rem",
                      fontWeight: 700,
                      padding: "2px 8px",
                      borderRadius: theme.radii.sm,
                      backgroundColor:
                        report.approval_status === "approved" ? "#dcfce7" : "#fef3c7",
                      color: report.approval_status === "approved" ? "#166534" : "#92400e",
                    }}
                  >
                    Approval: {report.approval_status ?? "pending"}
                  </span>
                </div>
                <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                  <button
                    type="button"
                    data-testid="research-approve-btn"
                    onClick={() => void handleApproveReport("approved")}
                    disabled={submitting || report.approval_status === "approved"}
                    style={{
                      padding: "6px 12px",
                      borderRadius: theme.radii.sm,
                      border: "none",
                      backgroundColor: "#16a34a",
                      color: "#ffffff",
                      fontWeight: 600,
                      fontSize: "0.82rem",
                      cursor:
                        submitting || report.approval_status === "approved"
                          ? "not-allowed"
                          : "pointer",
                    }}
                  >
                    {report.approval_status === "approved" ? "Approved" : "Approve Report"}
                  </button>
                  <Link
                    href="/scripts"
                    style={{
                      padding: "6px 12px",
                      borderRadius: theme.radii.sm,
                      backgroundColor: theme.colors.primary,
                      color: theme.colors.surface,
                      textDecoration: "none",
                      fontSize: "0.82rem",
                      fontWeight: 600,
                    }}
                  >
                    Open Script Studio →
                  </Link>
                </div>
              </header>

              <p style={{ margin: 0, color: theme.colors.textMuted }}>{report.overview}</p>

              <div style={{ display: "grid", gap: "10px" }}>
                <section>
                  <strong>What Happened</strong>
                  <p style={{ margin: "4px 0 0" }}>{report.what_happened}</p>
                </section>
                <section>
                  <strong>Why It Matters</strong>
                  <p style={{ margin: "4px 0 0" }}>{report.why_it_matters}</p>
                </section>
                <section>
                  <strong>How It Works</strong>
                  <p style={{ margin: "4px 0 0" }}>{report.how_it_works}</p>
                </section>
                <section>
                  <strong>Architecture</strong>
                  <p style={{ margin: "4px 0 0" }}>
                    {report.architecture ??
                      "Not disclosed in collected sources (omitted rather than fabricated)."}
                  </p>
                </section>
              </div>

              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
                  gap: "12px",
                }}
              >
                <section>
                  <strong>Features</strong>
                  <ul style={{ margin: "6px 0 0", paddingLeft: "18px" }}>
                    {report.features.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </section>
                <section>
                  <strong>Advantages</strong>
                  <ul style={{ margin: "6px 0 0", paddingLeft: "18px" }}>
                    {report.advantages.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </section>
                <section>
                  <strong>Limitations</strong>
                  <ul style={{ margin: "6px 0 0", paddingLeft: "18px" }}>
                    {report.limitations.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </section>
                <section>
                  <strong>Use Cases</strong>
                  <ul style={{ margin: "6px 0 0", paddingLeft: "18px" }}>
                    {report.use_cases.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </section>
              </div>

              {report.comparisons.length > 0 && (
                <section style={{ display: "grid", gap: "8px" }}>
                  <strong>Comparisons to Related Technologies</strong>
                  {report.comparisons.map((cmp, idx) => (
                    <div
                      key={idx}
                      style={{
                        padding: "10px",
                        borderRadius: theme.radii.sm,
                        border: `1px solid ${theme.colors.border}`,
                        backgroundColor: theme.colors.background,
                      }}
                    >
                      <div style={{ fontWeight: 600 }}>
                        {cmp.name} ({cmp.category}) — {cmp.relationship}
                      </div>
                      <div style={{ fontSize: "0.85rem", color: theme.colors.textMuted }}>
                        {cmp.key_differences.join(" · ")}
                      </div>
                    </div>
                  ))}
                </section>
              )}

              <section data-testid="research-claims-list" style={{ display: "grid", gap: "10px" }}>
                <strong>Claims & Verification Status</strong>
                {report.claims.map((claim) => {
                  const style = CLAIM_STYLE[claim.claim_type];
                  return (
                    <div
                      key={claim.id}
                      data-testid={`research-claim-${claim.claim_type}`}
                      style={{
                        padding: "10px 12px",
                        borderRadius: theme.radii.sm,
                        borderLeft: `4px solid ${style.border}`,
                        backgroundColor: style.bg,
                        display: "grid",
                        gap: "6px",
                      }}
                    >
                      <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                        <span
                          style={{
                            fontSize: "0.75rem",
                            fontWeight: 700,
                            padding: "2px 8px",
                            borderRadius: theme.radii.sm,
                            backgroundColor: style.badgeBg,
                            color: style.badgeText,
                          }}
                        >
                          {style.label} · {claim.verification_status}
                        </span>
                        <span style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>
                          Section: {claim.section}
                        </span>
                      </div>
                      <div style={{ fontSize: "0.92rem", fontWeight: 500 }}>{claim.statement}</div>
                      <div style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
                        {claim.confidence_note}
                      </div>
                      {claim.citations.length > 0 && (
                        <div style={{ fontSize: "0.78rem", color: theme.colors.textMuted }}>
                          Citations:{" "}
                          {claim.citations
                            .map(
                              (c) =>
                                `${c.source_title}${c.publisher ? ` (${c.publisher})` : ""}${c.published_at ? ` · ${c.published_at}` : ""}`
                            )
                            .join("; ")}
                        </div>
                      )}
                    </div>
                  );
                })}
              </section>

              {report.unverified_claims.length > 0 && (
                <section
                  data-testid="research-unverified-claims"
                  style={{
                    padding: "12px",
                    borderRadius: theme.radii.md,
                    border: "1px solid #fecaca",
                    backgroundColor: "#fef2f2",
                    display: "grid",
                    gap: "6px",
                  }}
                >
                  <strong style={{ color: "#991b1b" }}>
                    Unverified Claims (Never Presented as Confirmed Facts)
                  </strong>
                  <ul style={{ margin: 0, paddingLeft: "18px" }}>
                    {report.unverified_claims.map((c) => (
                      <li key={c.id} style={{ color: "#7f1d1d", fontSize: "0.88rem" }}>
                        {c.statement} — <em>{c.confidence_note}</em>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <form
                data-testid="research-followup-form"
                onSubmit={handleFollowupResearch}
                style={{
                  display: "flex",
                  gap: "8px",
                  paddingTop: "12px",
                  borderTop: `1px solid ${theme.colors.border}`,
                }}
              >
                <input
                  data-testid="research-followup-input"
                  type="text"
                  placeholder="Request additional research on a specific angle..."
                  value={followupPrompt}
                  onChange={(e) => setFollowupPrompt(e.target.value)}
                  style={{
                    flex: 1,
                    padding: "8px 10px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                  }}
                />
                <button
                  type="submit"
                  data-testid="research-followup-btn"
                  disabled={submitting || !followupPrompt.trim()}
                  style={{
                    padding: "8px 14px",
                    borderRadius: theme.radii.sm,
                    border: "none",
                    backgroundColor: theme.colors.primary,
                    color: theme.colors.surface,
                    fontWeight: 600,
                    cursor: submitting || !followupPrompt.trim() ? "not-allowed" : "pointer",
                  }}
                >
                  Request Additional Research
                </button>
              </form>
            </article>
          )}
        </section>

        {/* Column 3: Citations, Sources & Provider Observability */}
        <aside
          data-testid="research-studio-col-citations"
          style={{
            display: "grid",
            gap: "14px",
            padding: "14px",
            borderRadius: theme.radii.md,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.background,
          }}
        >
          <h3 style={{ margin: 0, fontSize: "1rem" }}>Citations & Verification</h3>
          {selectedJob && (
            <div
              data-testid="research-observability-card"
              style={{
                padding: "10px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surface,
                display: "grid",
                gap: "4px",
                fontSize: "0.8rem",
              }}
            >
              <strong>Run Observability</strong>
              <div>Model: {selectedJob.model_name}</div>
              <div>
                Tokens: {selectedJob.input_tokens} in / {selectedJob.output_tokens} out (
                {selectedJob.total_tokens} total)
              </div>
              <div>Est. Cost: ${selectedJob.estimated_cost_usd.toFixed(6)}</div>
              <div>Duration: {selectedJob.duration_ms} ms</div>
              <div>
                Steps: {selectedJob.steps_taken}/{selectedJob.max_steps}
              </div>
            </div>
          )}

          {report ? (
            <div data-testid="research-sources-list" style={{ display: "grid", gap: "8px" }}>
              <strong style={{ fontSize: "0.88rem" }}>Sources ({report.sources.length})</strong>
              {report.sources.map((src, idx) => (
                <div
                  key={idx}
                  style={{
                    padding: "10px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: theme.colors.surface,
                    display: "grid",
                    gap: "4px",
                    fontSize: "0.82rem",
                  }}
                >
                  <div style={{ fontWeight: 600 }}>{src.title}</div>
                  <div style={{ color: theme.colors.textMuted }}>
                    {src.source_type} · <strong>{src.verification_status}</strong>
                  </div>
                  <div style={{ color: theme.colors.textMuted }}>
                    {src.publisher ? `${src.publisher} · ` : ""}
                    {src.published_at ?? "Publication date unavailable"}
                  </div>
                  {src.url && (
                    <div style={{ wordBreak: "break-all", color: theme.colors.primary }}>
                      {src.url}
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p style={{ margin: 0, fontSize: "0.85rem", color: theme.colors.textMuted }}>
              Citations and source verification details appear here when a report is loaded.
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}
