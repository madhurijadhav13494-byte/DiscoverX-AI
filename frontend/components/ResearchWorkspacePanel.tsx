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
  status: "queued" | "running" | "completed" | "failed";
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

export function ResearchWorkspacePanel() {
  const [token, setToken] = useState<string | null>(null);
  const [discoveries, setDiscoveries] = useState<ResearchDiscoveryOption[]>([]);
  const [selectedDiscoveryId, setSelectedDiscoveryId] = useState("");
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
            textDecoration: "underline",
          }}
        >
          Go to Settings to Sign In
        </Link>
      </div>
    );
  }

  return (
    <div data-testid="research-workspace-panel" style={{ display: "grid", gap: "20px" }}>
      <form
        data-testid="research-start-form"
        onSubmit={handleStartResearch}
        style={{
          display: "grid",
          gap: "12px",
          padding: "16px",
          borderRadius: theme.radii.md,
          border: `1px solid ${theme.colors.border}`,
          backgroundColor: theme.colors.surfaceMuted,
        }}
      >
        <div style={{ fontWeight: 600, color: theme.colors.primary }}>
          Launch Verified Research Job
        </div>
        <div style={{ display: "grid", gap: "8px" }}>
          <label htmlFor="research-discovery-select" style={{ fontSize: "0.85rem", fontWeight: 500 }}>
            Select Discovery
          </label>
          <select
            id="research-discovery-select"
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
            {discoveries.length === 0 ? (
              <option value="">No discoveries in workspace yet</option>
            ) : (
              discoveries.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title} ({d.primary_category} · {d.importance_score.toFixed(1)})
                </option>
              ))
            )}
          </select>
        </div>

        <div style={{ display: "grid", gap: "8px" }}>
          <label htmlFor="research-focus-input" style={{ fontSize: "0.85rem", fontWeight: 500 }}>
            Research Focus (optional)
          </label>
          <input
            id="research-focus-input"
            data-testid="research-focus-input"
            type="text"
            placeholder="e.g. Architecture, limitations, and developer adoption"
            value={focusPrompt}
            onChange={(e) => setFocusPrompt(e.target.value)}
            style={{
              padding: "8px 10px",
              borderRadius: theme.radii.sm,
              border: `1px solid ${theme.colors.border}`,
              backgroundColor: theme.colors.surface,
            }}
          />
        </div>

        <div style={{ display: "flex", gap: "10px", alignItems: "center" }}>
          <button
            type="submit"
            data-testid="research-start-btn"
            disabled={submitting || !selectedDiscoveryId}
            style={{
              padding: "8px 16px",
              borderRadius: theme.radii.sm,
              border: "none",
              backgroundColor: theme.colors.primary,
              color: theme.colors.surface,
              fontWeight: 600,
              cursor: submitting || !selectedDiscoveryId ? "not-allowed" : "pointer",
            }}
          >
            {submitting ? "Dispatching..." : "Start Research"}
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

      {errorMessage && (
        <div
          role="alert"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#fef2f2",
            border: "1px solid #fecaca",
            color: "#991b1b",
            fontSize: "0.9rem",
          }}
        >
          {errorMessage}
        </div>
      )}

      <section style={{ display: "grid", gap: "10px" }}>
        <h2 style={{ margin: 0, fontSize: "1.1rem", color: theme.colors.primary }}>
          Research Jobs & Observability ({jobs.length})
        </h2>
        <div data-testid="research-jobs-list" style={{ display: "grid", gap: "8px" }}>
          {jobs.length === 0 ? (
            <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.9rem" }}>
              No research jobs yet. Select a discovery above to start a verified research run.
            </p>
          ) : (
            jobs.map((job) => {
              const isSelected = job.id === selectedJobId;
              return (
                <button
                  key={job.id}
                  type="button"
                  data-testid={`research-job-${job.id}`}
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
                    padding: "12px",
                    borderRadius: theme.radii.md,
                    border: isSelected
                      ? `2px solid ${theme.colors.primary}`
                      : `1px solid ${theme.colors.border}`,
                    backgroundColor: theme.colors.surface,
                    cursor: "pointer",
                    display: "grid",
                    gap: "4px",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: "8px" }}>
                    <strong style={{ fontSize: "0.9rem" }}>Job {job.id.slice(0, 8)}</strong>
                    <span
                      data-testid={`research-job-status-${job.id}`}
                      style={{
                        fontSize: "0.78rem",
                        fontWeight: 600,
                        textTransform: "uppercase",
                        padding: "2px 8px",
                        borderRadius: theme.radii.sm,
                        backgroundColor: theme.colors.surfaceMuted,
                      }}
                    >
                      {job.status}
                    </span>
                  </div>
                  <div style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
                    Model: {job.model_name} · Tokens: {job.total_tokens} (in {job.input_tokens} /
                    out {job.output_tokens}) · Est. Cost: ${job.estimated_cost_usd.toFixed(6)} ·
                    Duration: {job.duration_ms}ms
                  </div>
                  <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>
                    Created: {job.created_at}
                    {job.started_at ? ` · Started: ${job.started_at}` : ""}
                    {job.completed_at ? ` · Completed: ${job.completed_at}` : ""}
                  </div>
                  {job.error_message && (
                    <div style={{ fontSize: "0.8rem", color: "#991b1b" }}>
                      Error: {job.error_message}
                    </div>
                  )}
                </button>
              );
            })
          )}
        </div>
      </section>

      {report && (
        <article
          data-testid="research-report-view"
          style={{
            display: "grid",
            gap: "16px",
            padding: "20px",
            borderRadius: theme.radii.lg,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.surface,
          }}
        >
          <header style={{ borderBottom: `1px solid ${theme.colors.border}`, paddingBottom: "12px" }}>
            <h2 style={{ margin: 0, color: theme.colors.primary }}>{report.title}</h2>
            <p style={{ margin: "6px 0 0", color: theme.colors.text }}>{report.overview}</p>
          </header>

          <div style={{ display: "grid", gap: "10px" }}>
            <div>
              <strong>What Happened:</strong> {report.what_happened}
            </div>
            <div>
              <strong>Why It Matters:</strong> {report.why_it_matters}
            </div>
            <div>
              <strong>How It Works:</strong> {report.how_it_works}
            </div>
            <div>
              <strong>Architecture:</strong>{" "}
              {report.architecture ?? "Not disclosed in collected verified sources."}
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px" }}>
            <div>
              <strong>Features</strong>
              <ul>
                {report.features.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
            <div>
              <strong>Advantages</strong>
              <ul>
                {report.advantages.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
            <div>
              <strong>Limitations</strong>
              <ul>
                {report.limitations.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
            <div>
              <strong>Use Cases</strong>
              <ul>
                {report.use_cases.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          </div>

          <div>
            <strong>Developer Opportunities</strong>
            <ul>
              {report.developer_opportunities.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>

          {report.comparisons.length > 0 && (
            <div>
              <strong>Related Technology Comparisons</strong>
              <ul>
                {report.comparisons.map((comp, idx) => (
                  <li key={idx}>
                    <strong>{comp.name}</strong> ({comp.category} — {comp.relationship}):{" "}
                    {comp.key_differences.join("; ")}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <section data-testid="research-claims-list" style={{ display: "grid", gap: "10px" }}>
            <h3 style={{ margin: 0, fontSize: "1rem", color: theme.colors.primary }}>
              Claims & Verification Status
            </h3>
            {report.claims.map((claim) => {
              const style = CLAIM_STYLE[claim.claim_type];
              return (
                <div
                  key={claim.id}
                  data-testid={`research-claim-${claim.claim_type}`}
                  style={{
                    padding: "12px",
                    borderRadius: theme.radii.md,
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

          <section style={{ display: "grid", gap: "6px" }}>
            <strong>Sources ({report.sources.length})</strong>
            <ul style={{ margin: 0, paddingLeft: "18px" }}>
              {report.sources.map((src, idx) => (
                <li key={idx} style={{ fontSize: "0.85rem" }}>
                  <strong>{src.title}</strong> ({src.source_type} · {src.verification_status})
                  {src.publisher ? ` · ${src.publisher}` : ""}
                  {src.published_at ? ` · ${src.published_at}` : " · Publication date unavailable"}
                  {src.url ? ` · ${src.url}` : ""}
                </li>
              ))}
            </ul>
          </section>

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
    </div>
  );
}
