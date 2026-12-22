"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

interface RegisteredAgentInfo {
  name: string;
  description: string;
  approved_tools: string[];
  requires_human_approval: boolean;
}

interface WorkflowRunItem {
  id: string;
  pipeline_name: string;
  status: string;
  current_step: string | null;
  planned_steps: string[];
  completed_steps: string[];
  require_publish_approval: boolean;
  approval_status: string;
  provider_name: string;
  model_name: string;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cost_usd: number;
  background_job_id: string | null;
  error_message: string | null;
}

interface BackgroundJobItem {
  id: string;
  agent_name: string;
  state: string;
  progress_pct: number;
  progress_message: string | null;
  model_name: string | null;
  total_tokens: number;
  estimated_cost_usd: number;
  retry_count: number;
  output_reference: string | null;
}

export function OrchestrationPanel() {
  const [token, setToken] = useState<string | null>(null);
  const [agents, setAgents] = useState<RegisteredAgentInfo[]>([]);
  const [workflows, setWorkflows] = useState<WorkflowRunItem[]>([]);
  const [jobs, setJobs] = useState<BackgroundJobItem[]>([]);
  const [topic, setTopic] = useState("");
  const [requireApproval, setRequireApproval] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async (authToken: string) => {
    try {
      const headers = { Authorization: `Bearer ${authToken}` };
      const [agentsRes, wfRes, jobsRes] = await Promise.all([
        fetch("/api/v1/orchestration/agents", { headers }),
        fetch("/api/v1/orchestration/workflows", { headers }),
        fetch("/api/v1/jobs", { headers }),
      ]);
      if (agentsRes.ok) {
        setAgents((await agentsRes.json()) as RegisteredAgentInfo[]);
      }
      if (wfRes.ok) {
        const wfBody = (await wfRes.json()) as { items?: WorkflowRunItem[] };
        setWorkflows(wfBody.items ?? []);
      }
      if (jobsRes.ok) {
        const jobsBody = (await jobsRes.json()) as { items?: BackgroundJobItem[] };
        setJobs(jobsBody.items ?? []);
      }
    } catch {
      setError("Failed to load orchestration state.");
    }
  }, []);

  useEffect(() => {
    const stored =
      typeof window !== "undefined" ? window.localStorage.getItem(TOKEN_STORAGE_KEY) : null;
    setToken(stored);
    if (stored) {
      void loadData(stored);
    }
  }, [loadData]);

  async function handleStartWorkflow(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!token || !topic.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/v1/orchestration/workflows", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          topic: topic.trim(),
          target_platforms: ["youtube"],
          require_publish_approval: requireApproval,
        }),
      });
      if (!res.ok) {
        setError("Failed to start orchestration pipeline.");
      } else {
        setTopic("");
        await loadData(token);
      }
    } catch {
      setError("Network error while starting workflow.");
    } finally {
      setLoading(false);
    }
  }

  async function handleApproval(workflowId: string, decision: "approve" | "reject") {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/v1/orchestration/workflows/${workflowId}/approval`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ decision }),
      });
      if (!res.ok) {
        setError(`Failed to ${decision} workflow.`);
      } else {
        await loadData(token);
      }
    } catch {
      setError("Network error while submitting approval.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section
      data-testid="orchestration-panel"
      style={{
        marginTop: "24px",
        padding: "20px",
        borderRadius: theme.radii.md,
        border: `1px solid ${theme.colors.border}`,
        backgroundColor: theme.colors.surface,
        display: "flex",
        flexDirection: "column",
        gap: "16px",
      }}
    >
      <div>
        <h2 style={{ margin: 0, fontSize: "1.125rem", color: theme.colors.primary }}>
          Agent Orchestration &amp; Background Jobs
        </h2>
        <p style={{ margin: "4px 0 0", fontSize: "0.875rem", color: theme.colors.textMuted }}>
          LangGraph pipeline (Discovery → Research → Script → Video → Publishing) with
          human-in-the-loop checkpoints and provider cost tracking.
        </p>
      </div>

      {!token ? (
        <p data-testid="orchestration-auth-hint" style={{ margin: 0, color: theme.colors.textMuted }}>
          Sign in via Settings to launch and monitor agent orchestration workflows.
        </p>
      ) : (
        <>
          <form
            data-testid="orchestration-start-form"
            onSubmit={handleStartWorkflow}
            style={{ display: "flex", flexWrap: "wrap", gap: "12px", alignItems: "center" }}
          >
            <input
              data-testid="orchestration-topic-input"
              type="text"
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="Pipeline topic (e.g., LangGraph Multi-Agent Workflows)"
              style={{
                flex: "1 1 260px",
                padding: "8px 12px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                fontSize: "0.9rem",
              }}
            />
            <label style={{ display: "flex", alignItems: "center", gap: "6px", fontSize: "0.85rem" }}>
              <input
                type="checkbox"
                checked={requireApproval}
                onChange={(e) => setRequireApproval(e.target.checked)}
              />
              Require publish approval
            </label>
            <button
              data-testid="orchestration-start-btn"
              type="submit"
              disabled={loading || !topic.trim()}
              style={{
                padding: "8px 16px",
                borderRadius: theme.radii.sm,
                border: "none",
                backgroundColor: theme.colors.primary,
                color: "#fff",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Run Pipeline
            </button>
          </form>

          {error && (
            <p role="alert" style={{ margin: 0, color: "#b91c1c", fontSize: "0.85rem" }}>
              {error}
            </p>
          )}

          {agents.length > 0 && (
            <div data-testid="orchestration-agents-list" style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              {agents.map((agent) => (
                <span
                  key={agent.name}
                  style={{
                    padding: "4px 10px",
                    borderRadius: "999px",
                    fontSize: "0.78rem",
                    backgroundColor: theme.colors.surfaceMuted,
                    border: `1px solid ${theme.colors.border}`,
                  }}
                >
                  {agent.name}
                  {agent.requires_human_approval ? " (HITL)" : ""}
                </span>
              ))}
            </div>
          )}

          <div data-testid="orchestration-workflows-list" style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
            {workflows.map((wf) => (
              <div
                key={wf.id}
                data-testid={`workflow-card-${wf.id}`}
                style={{
                  padding: "12px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surfaceMuted,
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: "12px",
                  flexWrap: "wrap",
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>
                    {wf.pipeline_name} · {wf.status}
                  </div>
                  <div style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
                    Steps: {wf.completed_steps.join(" → ") || "pending"} | Model: {wf.model_name} |
                    Tokens: {wf.total_input_tokens + wf.total_output_tokens} | Cost: $
                    {wf.total_cost_usd.toFixed(5)}
                  </div>
                </div>
                {wf.status === "waiting_approval" && (
                  <div style={{ display: "flex", gap: "8px" }}>
                    <button
                      type="button"
                      data-testid={`approve-workflow-${wf.id}`}
                      onClick={() => void handleApproval(wf.id, "approve")}
                      style={{
                        padding: "6px 12px",
                        borderRadius: theme.radii.sm,
                        border: "none",
                        backgroundColor: "#15803d",
                        color: "#fff",
                        cursor: "pointer",
                      }}
                    >
                      Approve Publish
                    </button>
                    <button
                      type="button"
                      data-testid={`reject-workflow-${wf.id}`}
                      onClick={() => void handleApproval(wf.id, "reject")}
                      style={{
                        padding: "6px 12px",
                        borderRadius: theme.radii.sm,
                        border: `1px solid ${theme.colors.border}`,
                        backgroundColor: "#fff",
                        cursor: "pointer",
                      }}
                    >
                      Reject
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>

          {jobs.length > 0 && (
            <div data-testid="background-jobs-list" style={{ fontSize: "0.8rem", color: theme.colors.textMuted }}>
              Tracked background jobs: {jobs.length} (latest: {jobs[0]?.agent_name} · {jobs[0]?.state} ·{" "}
              {jobs[0]?.progress_pct}%)
            </div>
          )}
        </>
      )}
    </section>
  );
}
