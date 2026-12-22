"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

type AdminTab = "accounts" | "pipelines" | "observability";

interface AdminOverview {
  users_count: number;
  active_users_count: number;
  workspaces_count: number;
  active_subscriptions_count: number;
  sources_count: number;
  unhealthy_sources_count: number;
  failed_jobs_count: number;
  total_ai_cost_usd: number;
  audit_logs_count: number;
}

interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_superuser: boolean;
  is_verified: boolean;
  workspace_count: number;
  created_at: string;
}

interface AdminWorkspace {
  id: string;
  name: string;
  slug: string;
  owner_id: string;
  owner_email: string | null;
  is_active: boolean;
  member_count: number;
  subscription_plan: "free" | "creator" | "pro" | "agency";
  subscription_status: "active" | "past_due" | "canceled" | "trialing";
  monthly_credit_limit: number;
  credits_used: number;
  created_at: string;
}

interface AdminSource {
  id: string;
  workspace_id: string;
  workspace_name: string;
  name: string;
  connector_type: string;
  endpoint_url: string;
  is_active: boolean;
  health_status: string;
  verification_status: string;
  consecutive_failures: number;
  total_failures: number;
  last_error: string | null;
  last_polled_at: string | null;
}

interface AdminIngestionRun {
  id: string;
  source_id: string;
  source_name: string;
  status: string;
  outcome: string;
  fetched_count: number;
  new_count: number;
  duplicate_count: number;
  error_message: string | null;
  started_at: string;
}

interface AdminJobItem {
  id: string;
  job_type: string;
  workspace_id: string;
  title_or_name: string;
  status: string;
  model_or_provider: string | null;
  estimated_cost_usd: number;
  error_message: string | null;
  created_at: string;
}

interface AdminJobsPayload {
  research_jobs: AdminJobItem[];
  video_jobs: AdminJobItem[];
  agent_runs: AdminJobItem[];
  failed_jobs: AdminJobItem[];
}

interface AdminProviderCostSummary {
  model_name: string;
  operation_type: string;
  usage_count: number;
  input_tokens: number;
  output_tokens: number;
  credits_charged: number;
  estimated_cost_usd: number;
}

interface AdminCostMonitoring {
  total_estimated_cost_usd: number;
  total_credits_charged: number;
  total_input_tokens: number;
  total_output_tokens: number;
  by_model: AdminProviderCostSummary[];
}

interface AdminSocialIntegration {
  id: string;
  platform: string;
  account_handle: string;
  display_name: string;
  status: string;
  official_api_name: string;
}

interface AdminConnectorSummary {
  connector_type: string;
  total_sources: number;
  active_sources: number;
  healthy_sources: number;
  degraded_or_failing_sources: number;
}

interface AdminIntegrations {
  social_accounts: AdminSocialIntegration[];
  connector_summaries: AdminConnectorSummary[];
}

interface AdminErrorLog {
  source_kind: string;
  source_id: string;
  title: string;
  error_message: string;
  occurred_at: string;
}

interface AdminAuditLog {
  id: string;
  actor_email: string;
  action: string;
  target_type: string;
  target_id: string;
  summary: string;
  created_at: string;
}

const cardStyle: React.CSSProperties = {
  padding: "16px",
  borderRadius: theme.radii.md,
  border: `1px solid ${theme.colors.border}`,
  backgroundColor: theme.colors.surface,
};

const buttonSecondaryStyle: React.CSSProperties = {
  padding: "6px 12px",
  borderRadius: theme.radii.sm,
  border: `1px solid ${theme.colors.border}`,
  backgroundColor: theme.colors.surfaceMuted,
  color: theme.colors.primary,
  fontSize: "0.8rem",
  fontWeight: 600,
  cursor: "pointer",
};

const buttonPrimaryStyle: React.CSSProperties = {
  padding: "8px 14px",
  borderRadius: theme.radii.sm,
  border: "none",
  backgroundColor: theme.colors.primary,
  color: theme.colors.surface,
  fontSize: "0.85rem",
  fontWeight: 600,
  cursor: "pointer",
};

const tableStyle: React.CSSProperties = {
  width: "100%",
  borderCollapse: "collapse",
  fontSize: "0.825rem",
};

const thStyle: React.CSSProperties = {
  textAlign: "left",
  padding: "8px 10px",
  borderBottom: `1px solid ${theme.colors.border}`,
  color: theme.colors.textMuted,
  fontWeight: 600,
};

const tdStyle: React.CSSProperties = {
  padding: "8px 10px",
  borderBottom: `1px solid ${theme.colors.border}`,
  color: theme.colors.text,
  verticalAlign: "middle",
};

export function AdminDashboardPanel() {
  const [token, setToken] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<AdminTab>("accounts");
  const [forbidden, setForbidden] = useState(false);
  const [loading, setLoading] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [workspaces, setWorkspaces] = useState<AdminWorkspace[]>([]);
  const [sources, setSources] = useState<AdminSource[]>([]);
  const [ingestionRuns, setIngestionRuns] = useState<AdminIngestionRun[]>([]);
  const [jobs, setJobs] = useState<AdminJobsPayload | null>(null);
  const [costs, setCosts] = useState<AdminCostMonitoring | null>(null);
  const [integrations, setIntegrations] = useState<AdminIntegrations | null>(null);
  const [errors, setErrors] = useState<AdminErrorLog[]>([]);
  const [auditLogs, setAuditLogs] = useState<AdminAuditLog[]>([]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      setToken(window.localStorage.getItem(TOKEN_STORAGE_KEY));
    }
  }, []);

  const loadAdminData = useCallback(async (authToken: string) => {
    setLoading(true);
    setErrorMessage(null);
    const headers = { Authorization: `Bearer ${authToken}` };

    try {
      const overviewRes = await fetch("/api/v1/admin/overview", { headers });
      if (overviewRes.status === 403) {
        setForbidden(true);
        setLoading(false);
        return;
      }
      if (!overviewRes.ok) {
        throw new Error(`Failed to load admin overview (${overviewRes.status})`);
      }

      setForbidden(false);
      const [
        overviewData,
        usersRes,
        workspacesRes,
        sourcesRes,
        runsRes,
        jobsRes,
        costsRes,
        integrationsRes,
        errorsRes,
        auditRes,
      ] = await Promise.all([
        overviewRes.json() as Promise<AdminOverview>,
        fetch("/api/v1/admin/users", { headers }),
        fetch("/api/v1/admin/workspaces", { headers }),
        fetch("/api/v1/admin/sources", { headers }),
        fetch("/api/v1/admin/ingestion-runs", { headers }),
        fetch("/api/v1/admin/jobs", { headers }),
        fetch("/api/v1/admin/costs", { headers }),
        fetch("/api/v1/admin/integrations", { headers }),
        fetch("/api/v1/admin/errors", { headers }),
        fetch("/api/v1/admin/audit-logs", { headers }),
      ]);

      setOverview(overviewData);
      if (usersRes.ok) setUsers((await usersRes.json()) as AdminUser[]);
      if (workspacesRes.ok) setWorkspaces((await workspacesRes.json()) as AdminWorkspace[]);
      if (sourcesRes.ok) setSources((await sourcesRes.json()) as AdminSource[]);
      if (runsRes.ok) setIngestionRuns((await runsRes.json()) as AdminIngestionRun[]);
      if (jobsRes.ok) setJobs((await jobsRes.json()) as AdminJobsPayload);
      if (costsRes.ok) setCosts((await costsRes.json()) as AdminCostMonitoring);
      if (integrationsRes.ok) setIntegrations((await integrationsRes.json()) as AdminIntegrations);
      if (errorsRes.ok) setErrors((await errorsRes.json()) as AdminErrorLog[]);
      if (auditRes.ok) setAuditLogs((await auditRes.json()) as AdminAuditLog[]);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load admin dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (token) {
      void loadAdminData(token);
    }
  }, [token, loadAdminData]);

  const handleBootstrapAdmin = async () => {
    if (!token) return;
    setErrorMessage(null);
    setStatusMessage(null);
    const res = await fetch("/api/v1/admin/bootstrap", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      setErrorMessage(`Could not activate admin privileges (${res.status})`);
      return;
    }
    setStatusMessage("Platform admin privileges activated.");
    await loadAdminData(token);
  };

  const handleUpdateUser = async (
    userId: string,
    patch: { is_active?: boolean; is_superuser?: boolean },
  ) => {
    if (!token) return;
    setErrorMessage(null);
    const res = await fetch(`/api/v1/admin/users/${userId}`, {
      method: "PATCH",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(patch),
    });
    if (!res.ok) {
      setErrorMessage(`Failed to update user (${res.status})`);
      return;
    }
    setStatusMessage("User updated and recorded in audit log.");
    await loadAdminData(token);
  };

  const handleUpdateWorkspace = async (
    workspaceId: string,
    patch: {
      is_active?: boolean;
      subscription_plan?: string;
      subscription_status?: string;
    },
  ) => {
    if (!token) return;
    setErrorMessage(null);
    const res = await fetch(`/api/v1/admin/workspaces/${workspaceId}`, {
      method: "PATCH",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(patch),
    });
    if (!res.ok) {
      setErrorMessage(`Failed to update workspace (${res.status})`);
      return;
    }
    setStatusMessage("Workspace subscription updated and recorded in audit log.");
    await loadAdminData(token);
  };

  const handleUpdateSource = async (
    sourceId: string,
    patch: { is_active?: boolean; reset_health?: boolean },
  ) => {
    if (!token) return;
    setErrorMessage(null);
    const res = await fetch(`/api/v1/admin/sources/${sourceId}`, {
      method: "PATCH",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(patch),
    });
    if (!res.ok) {
      setErrorMessage(`Failed to update source (${res.status})`);
      return;
    }
    setStatusMessage("Source updated and recorded in audit log.");
    await loadAdminData(token);
  };

  if (!token) {
    return (
      <section data-testid="admin-dashboard-panel" style={cardStyle}>
        <div data-testid="admin-auth-required">
          <h2 style={{ margin: "0 0 8px", fontSize: "1.1rem", color: theme.colors.primary }}>
            Platform Admin Dashboard
          </h2>
          <p style={{ margin: "0 0 12px", fontSize: "0.9rem", color: theme.colors.textMuted }}>
            Sign in with a platform administrator account to manage users, workspaces,
            subscriptions, pipelines, AI costs, and audit logs.
          </p>
          <Link href="/settings" style={{ ...buttonPrimaryStyle, textDecoration: "none" }}>
            Go to Settings &amp; Sign In
          </Link>
        </div>
      </section>
    );
  }

  if (forbidden) {
    return (
      <section data-testid="admin-dashboard-panel" style={cardStyle}>
        <div data-testid="admin-privileges-required">
          <h2 style={{ margin: "0 0 8px", fontSize: "1.1rem", color: theme.colors.primary }}>
            Platform Admin Privileges Required
          </h2>
          <p style={{ margin: "0 0 12px", fontSize: "0.9rem", color: theme.colors.textMuted }}>
            Your current account does not have platform admin (`is_superuser`) privileges.
          </p>
          <button
            type="button"
            data-testid="admin-bootstrap-btn"
            onClick={() => void handleBootstrapAdmin()}
            style={buttonPrimaryStyle}
          >
            Activate Platform Admin (Dev/Test)
          </button>
          {errorMessage && (
            <p style={{ margin: "10px 0 0", color: "#b91c1c", fontSize: "0.85rem" }}>
              {errorMessage}
            </p>
          )}
        </div>
      </section>
    );
  }

  return (
    <section
      data-testid="admin-dashboard-panel"
      style={{ display: "flex", flexDirection: "column", gap: "18px" }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <h2 style={{ margin: 0, fontSize: "1.15rem", fontWeight: 700, color: theme.colors.primary }}>
            Platform Admin Control Center
          </h2>
          <p style={{ margin: "4px 0 0", fontSize: "0.85rem", color: theme.colors.textMuted }}>
            Operate users, workspaces, subscriptions, ingestion pipelines, AI spend, and audit logs
          </p>
        </div>
        <button
          type="button"
          data-testid="admin-refresh-btn"
          onClick={() => token && void loadAdminData(token)}
          style={buttonSecondaryStyle}
          disabled={loading}
        >
          {loading ? "Refreshing..." : "Refresh"}
        </button>
      </div>

      {statusMessage && (
        <div
          data-testid="admin-status-banner"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#ecfdf5",
            color: "#065f46",
            fontSize: "0.85rem",
          }}
        >
          {statusMessage}
        </div>
      )}

      {errorMessage && (
        <div
          data-testid="admin-error-banner"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#fef2f2",
            color: "#991b1b",
            fontSize: "0.85rem",
          }}
        >
          {errorMessage}
        </div>
      )}

      {overview && (
        <div
          data-testid="admin-overview-cards"
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))",
            gap: "12px",
          }}
        >
          <div style={cardStyle}>
            <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>Users (Active)</div>
            <div style={{ fontSize: "1.35rem", fontWeight: 700, color: theme.colors.primary }}>
              {overview.users_count} ({overview.active_users_count})
            </div>
          </div>
          <div style={cardStyle}>
            <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>
              Workspaces (Active Subs)
            </div>
            <div style={{ fontSize: "1.35rem", fontWeight: 700, color: theme.colors.primary }}>
              {overview.workspaces_count} ({overview.active_subscriptions_count})
            </div>
          </div>
          <div style={cardStyle}>
            <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>
              Sources (Unhealthy)
            </div>
            <div style={{ fontSize: "1.35rem", fontWeight: 700, color: theme.colors.primary }}>
              {overview.sources_count} ({overview.unhealthy_sources_count})
            </div>
          </div>
          <div style={cardStyle}>
            <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>Failed Jobs</div>
            <div style={{ fontSize: "1.35rem", fontWeight: 700, color: "#b91c1c" }}>
              {overview.failed_jobs_count}
            </div>
          </div>
          <div style={cardStyle}>
            <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>Total AI Cost</div>
            <div style={{ fontSize: "1.35rem", fontWeight: 700, color: theme.colors.primary }}>
              ${overview.total_ai_cost_usd.toFixed(4)}
            </div>
          </div>
          <div style={cardStyle}>
            <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>Audit Entries</div>
            <div style={{ fontSize: "1.35rem", fontWeight: 700, color: theme.colors.primary }}>
              {overview.audit_logs_count}
            </div>
          </div>
        </div>
      )}

      <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
        <button
          type="button"
          data-testid="admin-tab-accounts"
          onClick={() => setActiveTab("accounts")}
          style={activeTab === "accounts" ? buttonPrimaryStyle : buttonSecondaryStyle}
        >
          Users, Workspaces &amp; Subscriptions
        </button>
        <button
          type="button"
          data-testid="admin-tab-pipelines"
          onClick={() => setActiveTab("pipelines")}
          style={activeTab === "pipelines" ? buttonPrimaryStyle : buttonSecondaryStyle}
        >
          Sources, Connectors &amp; Jobs
        </button>
        <button
          type="button"
          data-testid="admin-tab-observability"
          onClick={() => setActiveTab("observability")}
          style={activeTab === "observability" ? buttonPrimaryStyle : buttonSecondaryStyle}
        >
          AI Costs, Integrations, Errors &amp; Audit
        </button>
      </div>

      {activeTab === "accounts" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
          <div data-testid="admin-users-section" style={cardStyle}>
            <h3 style={{ margin: "0 0 10px", fontSize: "1rem", color: theme.colors.primary }}>
              Users ({users.length})
            </h3>
            <div style={{ overflowX: "auto" }}>
              <table style={tableStyle}>
                <thead>
                  <tr>
                    <th style={thStyle}>Email</th>
                    <th style={thStyle}>Name</th>
                    <th style={thStyle}>Workspaces</th>
                    <th style={thStyle}>Status</th>
                    <th style={thStyle}>Role</th>
                    <th style={thStyle}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <tr key={u.id} data-testid={`admin-user-row-${u.email}`}>
                      <td style={tdStyle}>{u.email}</td>
                      <td style={tdStyle}>{u.full_name}</td>
                      <td style={tdStyle}>{u.workspace_count}</td>
                      <td style={tdStyle}>{u.is_active ? "active" : "suspended"}</td>
                      <td style={tdStyle}>{u.is_superuser ? "platform_admin" : "user"}</td>
                      <td style={{ ...tdStyle, display: "flex", gap: "6px" }}>
                        <button
                          type="button"
                          data-testid={`admin-toggle-user-active-${u.id}`}
                          onClick={() => void handleUpdateUser(u.id, { is_active: !u.is_active })}
                          style={buttonSecondaryStyle}
                        >
                          {u.is_active ? "Suspend" : "Activate"}
                        </button>
                        <button
                          type="button"
                          data-testid={`admin-toggle-user-admin-${u.id}`}
                          onClick={() =>
                            void handleUpdateUser(u.id, { is_superuser: !u.is_superuser })
                          }
                          style={buttonSecondaryStyle}
                        >
                          {u.is_superuser ? "Revoke Admin" : "Grant Admin"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div data-testid="admin-workspaces-section" style={cardStyle}>
            <h3 style={{ margin: "0 0 10px", fontSize: "1rem", color: theme.colors.primary }}>
              Workspaces &amp; Subscriptions ({workspaces.length})
            </h3>
            <div style={{ overflowX: "auto" }}>
              <table style={tableStyle}>
                <thead>
                  <tr>
                    <th style={thStyle}>Workspace</th>
                    <th style={thStyle}>Owner</th>
                    <th style={thStyle}>Members</th>
                    <th style={thStyle}>Plan</th>
                    <th style={thStyle}>Sub Status</th>
                    <th style={thStyle}>Credits</th>
                    <th style={thStyle}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {workspaces.map((ws) => (
                    <tr key={ws.id} data-testid={`admin-workspace-row-${ws.slug}`}>
                      <td style={tdStyle}>
                        {ws.name} ({ws.is_active ? "active" : "disabled"})
                      </td>
                      <td style={tdStyle}>{ws.owner_email ?? ws.owner_id}</td>
                      <td style={tdStyle}>{ws.member_count}</td>
                      <td style={tdStyle}>
                        <select
                          aria-label={`Plan for ${ws.name}`}
                          data-testid={`admin-ws-plan-${ws.id}`}
                          value={ws.subscription_plan}
                          onChange={(e) =>
                            void handleUpdateWorkspace(ws.id, {
                              subscription_plan: e.target.value,
                            })
                          }
                          style={{ padding: "4px 8px", borderRadius: theme.radii.sm }}
                        >
                          <option value="free">free</option>
                          <option value="creator">creator</option>
                          <option value="pro">pro</option>
                          <option value="agency">agency</option>
                        </select>
                      </td>
                      <td style={tdStyle}>
                        <select
                          aria-label={`Subscription status for ${ws.name}`}
                          data-testid={`admin-ws-sub-status-${ws.id}`}
                          value={ws.subscription_status}
                          onChange={(e) =>
                            void handleUpdateWorkspace(ws.id, {
                              subscription_status: e.target.value,
                            })
                          }
                          style={{ padding: "4px 8px", borderRadius: theme.radii.sm }}
                        >
                          <option value="active">active</option>
                          <option value="trialing">trialing</option>
                          <option value="past_due">past_due</option>
                          <option value="canceled">canceled</option>
                        </select>
                      </td>
                      <td style={tdStyle}>
                        {ws.credits_used} / {ws.monthly_credit_limit}
                      </td>
                      <td style={tdStyle}>
                        <button
                          type="button"
                          data-testid={`admin-toggle-ws-active-${ws.id}`}
                          onClick={() =>
                            void handleUpdateWorkspace(ws.id, { is_active: !ws.is_active })
                          }
                          style={buttonSecondaryStyle}
                        >
                          {ws.is_active ? "Disable" : "Enable"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {activeTab === "pipelines" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
          <div data-testid="admin-sources-section" style={cardStyle}>
            <h3 style={{ margin: "0 0 10px", fontSize: "1rem", color: theme.colors.primary }}>
              Sources &amp; Connector Health ({sources.length})
            </h3>
            {sources.length === 0 ? (
              <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.85rem" }}>
                No sources registered yet.
              </p>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table style={tableStyle}>
                  <thead>
                    <tr>
                      <th style={thStyle}>Source</th>
                      <th style={thStyle}>Workspace</th>
                      <th style={thStyle}>Connector</th>
                      <th style={thStyle}>Health</th>
                      <th style={thStyle}>Failures</th>
                      <th style={thStyle}>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sources.map((src) => (
                      <tr key={src.id}>
                        <td style={tdStyle}>
                          {src.name} ({src.is_active ? "active" : "paused"})
                        </td>
                        <td style={tdStyle}>{src.workspace_name}</td>
                        <td style={tdStyle}>{src.connector_type}</td>
                        <td style={tdStyle}>{src.health_status}</td>
                        <td style={tdStyle}>
                          {src.consecutive_failures} / {src.total_failures}
                        </td>
                        <td style={{ ...tdStyle, display: "flex", gap: "6px" }}>
                          <button
                            type="button"
                            data-testid={`admin-toggle-source-${src.id}`}
                            onClick={() =>
                              void handleUpdateSource(src.id, { is_active: !src.is_active })
                            }
                            style={buttonSecondaryStyle}
                          >
                            {src.is_active ? "Pause" : "Enable"}
                          </button>
                          <button
                            type="button"
                            data-testid={`admin-reset-source-health-${src.id}`}
                            onClick={() =>
                              void handleUpdateSource(src.id, { reset_health: true })
                            }
                            style={buttonSecondaryStyle}
                          >
                            Reset Health
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div data-testid="admin-ingestion-section" style={cardStyle}>
            <h3 style={{ margin: "0 0 10px", fontSize: "1rem", color: theme.colors.primary }}>
              Ingestion History ({ingestionRuns.length})
            </h3>
            {ingestionRuns.length === 0 ? (
              <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.85rem" }}>
                No ingestion runs recorded yet.
              </p>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table style={tableStyle}>
                  <thead>
                    <tr>
                      <th style={thStyle}>Source</th>
                      <th style={thStyle}>Status</th>
                      <th style={thStyle}>Outcome</th>
                      <th style={thStyle}>Fetched / New / Dup</th>
                      <th style={thStyle}>Error</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ingestionRuns.map((run) => (
                      <tr key={run.id}>
                        <td style={tdStyle}>{run.source_name}</td>
                        <td style={tdStyle}>{run.status}</td>
                        <td style={tdStyle}>{run.outcome}</td>
                        <td style={tdStyle}>
                          {run.fetched_count} / {run.new_count} / {run.duplicate_count}
                        </td>
                        <td style={tdStyle}>{run.error_message ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div data-testid="admin-jobs-section" style={cardStyle}>
            <h3 style={{ margin: "0 0 10px", fontSize: "1rem", color: theme.colors.primary }}>
              Pipeline Jobs (Research, Video &amp; Failed Jobs)
            </h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "12px" }}>
              <div>
                <h4 style={{ margin: "0 0 6px", fontSize: "0.875rem", color: theme.colors.primary }}>
                  Research Jobs ({jobs?.research_jobs.length ?? 0})
                </h4>
                {(jobs?.research_jobs ?? []).slice(0, 5).map((j) => (
                  <div key={j.id} style={{ fontSize: "0.8rem", marginBottom: "4px" }}>
                    {j.title_or_name} — <strong>{j.status}</strong>
                  </div>
                ))}
              </div>
              <div>
                <h4 style={{ margin: "0 0 6px", fontSize: "0.875rem", color: theme.colors.primary }}>
                  Video Generation Jobs ({jobs?.video_jobs.length ?? 0})
                </h4>
                {(jobs?.video_jobs ?? []).slice(0, 5).map((j) => (
                  <div key={j.id} style={{ fontSize: "0.8rem", marginBottom: "4px" }}>
                    {j.title_or_name} — <strong>{j.status}</strong>
                  </div>
                ))}
              </div>
              <div>
                <h4 style={{ margin: "0 0 6px", fontSize: "0.875rem", color: "#b91c1c" }}>
                  Failed Jobs ({jobs?.failed_jobs.length ?? 0})
                </h4>
                {(jobs?.failed_jobs ?? []).slice(0, 5).map((j) => (
                  <div key={j.id} style={{ fontSize: "0.8rem", marginBottom: "4px", color: "#b91c1c" }}>
                    [{j.job_type}] {j.title_or_name}: {j.error_message ?? j.status}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {activeTab === "observability" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
          <div data-testid="admin-costs-section" style={cardStyle}>
            <h3 style={{ margin: "0 0 10px", fontSize: "1rem", color: theme.colors.primary }}>
              AI Provider Usage &amp; Cost Monitoring
            </h3>
            <p style={{ margin: "0 0 10px", fontSize: "0.85rem", color: theme.colors.textMuted }}>
              Total Spend: <strong>${(costs?.total_estimated_cost_usd ?? 0).toFixed(4)}</strong> |
              Credits Charged: <strong>{costs?.total_credits_charged ?? 0}</strong> | Tokens:{" "}
              <strong>
                {(costs?.total_input_tokens ?? 0) + (costs?.total_output_tokens ?? 0)}
              </strong>
            </p>
            {(costs?.by_model.length ?? 0) > 0 && (
              <div style={{ overflowX: "auto" }}>
                <table style={tableStyle}>
                  <thead>
                    <tr>
                      <th style={thStyle}>Model</th>
                      <th style={thStyle}>Operation</th>
                      <th style={thStyle}>Calls</th>
                      <th style={thStyle}>Tokens (In/Out)</th>
                      <th style={thStyle}>Credits</th>
                      <th style={thStyle}>Cost (USD)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {costs?.by_model.map((row) => (
                      <tr key={`${row.model_name}-${row.operation_type}`}>
                        <td style={tdStyle}>{row.model_name}</td>
                        <td style={tdStyle}>{row.operation_type}</td>
                        <td style={tdStyle}>{row.usage_count}</td>
                        <td style={tdStyle}>
                          {row.input_tokens} / {row.output_tokens}
                        </td>
                        <td style={tdStyle}>{row.credits_charged}</td>
                        <td style={tdStyle}>${row.estimated_cost_usd.toFixed(4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div data-testid="admin-integrations-section" style={cardStyle}>
            <h3 style={{ margin: "0 0 10px", fontSize: "1rem", color: theme.colors.primary }}>
              Platform Integration Status
            </h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: "12px" }}>
              <div>
                <h4 style={{ margin: "0 0 6px", fontSize: "0.875rem", color: theme.colors.primary }}>
                  Social Integrations ({integrations?.social_accounts.length ?? 0})
                </h4>
                {(integrations?.social_accounts ?? []).map((acc) => (
                  <div key={acc.id} style={{ fontSize: "0.8rem", marginBottom: "4px" }}>
                    {acc.platform} (@{acc.account_handle}) — <strong>{acc.status}</strong>
                  </div>
                ))}
              </div>
              <div>
                <h4 style={{ margin: "0 0 6px", fontSize: "0.875rem", color: theme.colors.primary }}>
                  Ingestion Connectors ({integrations?.connector_summaries.length ?? 0})
                </h4>
                {(integrations?.connector_summaries ?? []).map((c) => (
                  <div key={c.connector_type} style={{ fontSize: "0.8rem", marginBottom: "4px" }}>
                    {c.connector_type}: {c.healthy_sources}/{c.total_sources} healthy (
                    {c.active_sources} active)
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div data-testid="admin-errors-section" style={cardStyle}>
            <h3 style={{ margin: "0 0 10px", fontSize: "1rem", color: theme.colors.primary }}>
              Error Logs ({errors.length})
            </h3>
            {errors.length === 0 ? (
              <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.85rem" }}>
                No platform errors recorded.
              </p>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                {errors.slice(0, 20).map((err) => (
                  <div
                    key={`${err.source_kind}-${err.source_id}`}
                    style={{
                      padding: "8px 10px",
                      borderRadius: theme.radii.sm,
                      backgroundColor: "#fef2f2",
                      color: "#991b1b",
                      fontSize: "0.8rem",
                    }}
                  >
                    <strong>[{err.source_kind}]</strong> {err.title}: {err.error_message}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div data-testid="admin-audit-logs-section" style={cardStyle}>
            <h3 style={{ margin: "0 0 10px", fontSize: "1rem", color: theme.colors.primary }}>
              Audit Logs ({auditLogs.length})
            </h3>
            {auditLogs.length === 0 ? (
              <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.85rem" }}>
                No admin audit events recorded yet.
              </p>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table style={tableStyle}>
                  <thead>
                    <tr>
                      <th style={thStyle}>Actor</th>
                      <th style={thStyle}>Action</th>
                      <th style={thStyle}>Target</th>
                      <th style={thStyle}>Summary</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auditLogs.map((log) => (
                      <tr key={log.id}>
                        <td style={tdStyle}>{log.actor_email}</td>
                        <td style={tdStyle}>{log.action}</td>
                        <td style={tdStyle}>
                          {log.target_type}:{log.target_id.slice(0, 8)}
                        </td>
                        <td style={tdStyle}>{log.summary}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
