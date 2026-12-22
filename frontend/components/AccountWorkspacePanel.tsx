"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

export type AuthTab = "login" | "register" | "verify" | "reset";
export type SettingsSection = "profile" | "preferences" | "workspace" | "members";

export interface AccountWorkspacePanelProps {
  initialAuthTab?: AuthTab;
  initialSection?: SettingsSection;
}

interface IdentityMe {
  user_id: string;
  email: string;
  full_name: string;
  is_verified: boolean;
  bio: string;
  timezone: string;
  preferences: {
    theme?: "light" | "dark" | "system";
    email_notifications?: boolean;
    digest_frequency?: "daily" | "weekly" | "never";
  };
  session_id: string | null;
  workspace_id: string | null;
  role: string | null;
  subscription_plan?: string | null;
  subscription_status?: string | null;
  entitled_features?: string[];
}

interface WorkspaceSummary {
  id: string;
  name: string;
  slug: string;
  owner_id: string;
  role: string;
  is_active: boolean;
  subscription_plan?: string;
  subscription_status?: string;
  entitled_features?: string[];
}

interface SessionSummary {
  id: string;
  user_agent: string;
  ip_address: string;
  last_active_at: string;
  expires_at: string;
  is_current: boolean;
}

interface MemberSummary {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  status: string;
}

const inputStyle: React.CSSProperties = {
  width: "100%",
  padding: "8px 12px",
  borderRadius: theme.radii.sm,
  border: `1px solid ${theme.colors.border}`,
  backgroundColor: theme.colors.surface,
  color: theme.colors.text,
  fontSize: "0.9rem",
  boxSizing: "border-box",
};

const buttonPrimaryStyle: React.CSSProperties = {
  padding: "8px 16px",
  borderRadius: theme.radii.sm,
  border: "none",
  backgroundColor: theme.colors.primary,
  color: theme.colors.surface,
  fontSize: "0.875rem",
  fontWeight: 600,
  cursor: "pointer",
};

const buttonSecondaryStyle: React.CSSProperties = {
  padding: "6px 12px",
  borderRadius: theme.radii.sm,
  border: `1px solid ${theme.colors.border}`,
  backgroundColor: theme.colors.surfaceMuted,
  color: theme.colors.primary,
  fontSize: "0.825rem",
  fontWeight: 600,
  cursor: "pointer",
};

export function AccountWorkspacePanel({
  initialAuthTab = "login",
  initialSection,
}: AccountWorkspacePanelProps = {}) {
  const [token, setToken] = useState<string | null>(null);
  const [authTab, setAuthTab] = useState<AuthTab>(initialAuthTab);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Auth form fields
  const [regName, setRegName] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [verifyToken, setVerifyToken] = useState("");
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [resetEmail, setResetEmail] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [resetNewPassword, setResetNewPassword] = useState("");

  // Authenticated state
  const [me, setMe] = useState<IdentityMe | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [members, setMembers] = useState<MemberSummary[]>([]);

  // Profile & preferences state
  const [profileName, setProfileName] = useState("");
  const [profileBio, setProfileBio] = useState("");
  const [profileTimezone, setProfileTimezone] = useState("UTC");
  const [prefTheme, setPrefTheme] = useState<"light" | "dark" | "system">("system");
  const [prefDigest, setPrefDigest] = useState<"daily" | "weekly" | "never">("weekly");
  const [prefEmailNotifs, setPrefEmailNotifs] = useState(true);

  // Workspace & invite state
  const [newWorkspaceName, setNewWorkspaceName] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("member");
  const [lastInviteToken, setLastInviteToken] = useState<string | null>(null);
  const [acceptInviteToken, setAcceptInviteToken] = useState("");

  // Subscription & account deletion state
  const [subPlan, setSubPlan] = useState<"free" | "pro" | "enterprise">("free");
  const [subStatus, setSubStatus] = useState<"active" | "trialing" | "past_due" | "canceled">("active");
  const [entitledFeatures, setEntitledFeatures] = useState<string[]>([]);
  const [featureCheckResult, setFeatureCheckResult] = useState<string | null>(null);
  const [deletionRequested, setDeletionRequested] = useState(false);
  const [deleteToken, setDeleteToken] = useState("");
  const [deletePhrase, setDeletePhrase] = useState("");
  const [exportedDataJson, setExportedDataJson] = useState<string | null>(null);

  const clearFeedback = () => {
    setStatusMessage(null);
    setErrorMessage(null);
  };

  const apiFetch = useCallback(
    async (path: string, init?: RequestInit, overrideToken?: string | null, wsId?: string | null) => {
      const headers = new Headers(init?.headers);
      if (!headers.has("Content-Type") && init?.body) {
        headers.set("Content-Type", "application/json");
      }
      const authToken = overrideToken !== undefined ? overrideToken : token;
      if (authToken) {
        headers.set("Authorization", `Bearer ${authToken}`);
      }
      const targetWs = wsId !== undefined ? wsId : activeWorkspaceId;
      if (targetWs) {
        headers.set("X-Workspace-ID", targetWs);
      }
      const res = await fetch(path, { ...init, headers, cache: "no-store" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg =
          data?.error?.message || data?.detail || `Request failed with status ${res.status}`;
        const err = new Error(msg) as Error & { status?: number };
        err.status = res.status;
        throw err;
      }
      return data;
    },
    [token, activeWorkspaceId]
  );

  const loadAccountData = useCallback(
    async (authToken: string, preferredWsId?: string | null) => {
      try {
        const meData: IdentityMe = await apiFetch(
          "/api/v1/identity/me",
          undefined,
          authToken,
          preferredWsId ?? null
        );
        const wsList: WorkspaceSummary[] = await apiFetch(
          "/api/v1/identity/workspaces",
          undefined,
          authToken,
          null
        );
        const sessionList: SessionSummary[] = await apiFetch(
          "/api/v1/identity/sessions",
          undefined,
          authToken,
          null
        );

        const resolvedWsId = preferredWsId || meData.workspace_id || wsList[0]?.id || null;
        setMe(meData);
        setWorkspaces(wsList);
        setSessions(sessionList);
        setActiveWorkspaceId(resolvedWsId);

        setProfileName(meData.full_name || "");
        setProfileBio(meData.bio || "");
        setProfileTimezone(meData.timezone || "UTC");
        setPrefTheme(meData.preferences?.theme || "system");
        setPrefDigest(meData.preferences?.digest_frequency || "weekly");
        setPrefEmailNotifs(meData.preferences?.email_notifications ?? true);

        if (resolvedWsId) {
          const memberList: MemberSummary[] = await apiFetch(
            `/api/v1/identity/workspaces/${resolvedWsId}/members`,
            undefined,
            authToken,
            resolvedWsId
          );
          setMembers(memberList);

          const subData = await apiFetch(
            `/api/v1/identity/workspaces/${resolvedWsId}/subscription`,
            undefined,
            authToken,
            resolvedWsId
          );
          setSubPlan(subData.plan || "free");
          setSubStatus(subData.status || "active");
          setEntitledFeatures(subData.entitled_features || []);
        } else {
          setMembers([]);
          setEntitledFeatures([]);
        }
      } catch (err) {
        const status = (err as { status?: number } | null)?.status;
        if (status === 401 || status === 403) {
          if (typeof window !== "undefined" && typeof window.localStorage?.removeItem === "function") {
            window.localStorage.removeItem(TOKEN_STORAGE_KEY);
          }
          setToken(null);
          setMe(null);
        }
      }
    },
    [apiFetch]
  );

  const hasInitializedRef = useRef(false);

  useEffect(() => {
    if (hasInitializedRef.current) return;
    hasInitializedRef.current = true;
    const saved =
      typeof window !== "undefined" && typeof window.localStorage?.getItem === "function"
        ? window.localStorage.getItem(TOKEN_STORAGE_KEY)
        : null;
    if (saved) {
      setToken(saved);
      void loadAccountData(saved);
    }
  }, [loadAccountData]);

  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const data = await apiFetch(
        "/api/v1/auth/register",
        {
          method: "POST",
          body: JSON.stringify({
            email: regEmail,
            password: regPassword,
            full_name: regName,
          }),
        },
        null,
        null
      );
      setStatusMessage(data.message || "Account created. Verify your email.");
      if (data.verification_token) {
        setVerifyToken(data.verification_token);
        setAuthTab("verify");
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Registration failed");
    }
  };

  const handleVerifyEmail = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const data = await apiFetch(
        "/api/v1/auth/verify-email",
        {
          method: "POST",
          body: JSON.stringify({ token: verifyToken }),
        },
        null,
        null
      );
      setStatusMessage(
        `Email verified. Default workspace "${data.default_workspace_name}" is ready. You can now sign in.`
      );
      setLoginEmail(data.email || regEmail);
      setAuthTab("login");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Verification failed");
    }
  };

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const data = await apiFetch(
        "/api/v1/auth/login",
        {
          method: "POST",
          body: JSON.stringify({ email: loginEmail, password: loginPassword }),
        },
        null,
        null
      );
      if (typeof window !== "undefined" && typeof window.localStorage?.setItem === "function") {
        window.localStorage.setItem(TOKEN_STORAGE_KEY, data.access_token);
      }
      setToken(data.access_token);
      setStatusMessage("Signed in successfully.");
      await loadAccountData(data.access_token, data.workspace_id);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Login failed");
    }
  };

  const handleLogout = async () => {
    clearFeedback();
    try {
      await apiFetch("/api/v1/auth/logout", { method: "POST" });
    } catch {
      // Ignore logout network error and clear local session
    }
    if (typeof window !== "undefined" && typeof window.localStorage?.removeItem === "function") {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
    setToken(null);
    setMe(null);
    setWorkspaces([]);
    setSessions([]);
    setMembers([]);
    setActiveWorkspaceId(null);
    setStatusMessage("Signed out.");
  };

  const handleRequestReset = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const data = await apiFetch(
        "/api/v1/auth/password-reset/request",
        {
          method: "POST",
          body: JSON.stringify({ email: resetEmail }),
        },
        null,
        null
      );
      setStatusMessage(data.message);
      if (data.reset_token) {
        setResetToken(data.reset_token);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Password reset request failed");
    }
  };

  const handleConfirmReset = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const data = await apiFetch(
        "/api/v1/auth/password-reset/confirm",
        {
          method: "POST",
          body: JSON.stringify({ token: resetToken, new_password: resetNewPassword }),
        },
        null,
        null
      );
      setStatusMessage(data.message);
      setAuthTab("login");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Password reset confirmation failed");
    }
  };

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const updated: IdentityMe = await apiFetch("/api/v1/identity/me/profile", {
        method: "PATCH",
        body: JSON.stringify({
          full_name: profileName,
          bio: profileBio,
          timezone: profileTimezone,
        }),
      });
      setMe(updated);
      setStatusMessage("Profile updated.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to update profile");
    }
  };

  const handleSavePreferences = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const updated: IdentityMe = await apiFetch("/api/v1/identity/me/preferences", {
        method: "PATCH",
        body: JSON.stringify({
          theme: prefTheme,
          digest_frequency: prefDigest,
          email_notifications: prefEmailNotifs,
        }),
      });
      setMe(updated);
      setStatusMessage("Preferences saved.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to update preferences");
    }
  };

  const handleRevokeSession = async (sessionId: string) => {
    clearFeedback();
    try {
      await apiFetch(`/api/v1/identity/sessions/${sessionId}`, { method: "DELETE" });
      if (token) {
        await loadAccountData(token, activeWorkspaceId);
      }
      setStatusMessage("Session revoked.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to revoke session");
    }
  };

  const handleCreateWorkspace = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const ws: WorkspaceSummary = await apiFetch("/api/v1/identity/workspaces", {
        method: "POST",
        body: JSON.stringify({ name: newWorkspaceName }),
      });
      setNewWorkspaceName("");
      setStatusMessage(`Workspace "${ws.name}" created.`);
      if (token) {
        await loadAccountData(token, ws.id);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to create workspace");
    }
  };

  const handleInviteMember = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    if (!activeWorkspaceId) return;
    try {
      const inv = await apiFetch(`/api/v1/identity/workspaces/${activeWorkspaceId}/invitations`, {
        method: "POST",
        body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
      });
      setInviteEmail("");
      setLastInviteToken(inv.invitation_token || null);
      setStatusMessage(`Invitation sent to ${inv.email} as ${inv.role}.`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to invite member");
    }
  };

  const handleAcceptInvitation = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const ws: WorkspaceSummary = await apiFetch("/api/v1/identity/invitations/accept", {
        method: "POST",
        body: JSON.stringify({ token: acceptInviteToken }),
      });
      setAcceptInviteToken("");
      setStatusMessage(`Joined workspace "${ws.name}" as ${ws.role}.`);
      if (token) {
        await loadAccountData(token, ws.id);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to accept invitation");
    }
  };

  const handleUpdateSubscription = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    if (!activeWorkspaceId) return;
    try {
      const subData = await apiFetch(
        `/api/v1/identity/workspaces/${activeWorkspaceId}/subscription`,
        {
          method: "PATCH",
          body: JSON.stringify({ plan: subPlan, status: subStatus }),
        }
      );
      setSubPlan(subData.plan);
      setSubStatus(subData.status);
      setEntitledFeatures(subData.entitled_features || []);
      setFeatureCheckResult(null);
      setStatusMessage(`Subscription updated to ${subData.plan} (${subData.status}).`);
      if (token) {
        await loadAccountData(token, activeWorkspaceId);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to update subscription");
    }
  };

  const handleCheckFeatureAccess = async (featureKey: string) => {
    clearFeedback();
    if (!activeWorkspaceId) return;
    try {
      const res = await apiFetch(
        `/api/v1/identity/workspaces/${activeWorkspaceId}/features/${featureKey}`
      );
      setFeatureCheckResult(`${res.feature}: Unlocked (${res.plan}/${res.status})`);
    } catch (err) {
      setFeatureCheckResult(
        `${featureKey}: Locked (${err instanceof Error ? err.message : "Upgrade required"})`
      );
    }
  };

  const handleExportAccountData = async () => {
    clearFeedback();
    try {
      const exportPayload = await apiFetch("/api/v1/identity/me/export");
      const formatted = JSON.stringify(exportPayload, null, 2);
      setExportedDataJson(formatted);
      if (typeof window !== "undefined" && typeof Blob !== "undefined" && typeof URL.createObjectURL === "function") {
        const blob = new Blob([formatted], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = "discoverx-account-export.json";
        anchor.click();
        URL.revokeObjectURL(url);
      }
      setStatusMessage("Account data export is ready.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to export account data");
    }
  };

  const handleRequestAccountDeletion = async () => {
    clearFeedback();
    try {
      const res = await apiFetch("/api/v1/identity/me/delete-request", {
        method: "POST",
      });
      setDeletionRequested(true);
      if (res.confirmation_token) {
        setDeleteToken(res.confirmation_token);
      }
      setStatusMessage(
        res.message || "Account deletion requested. Download your data export before confirming."
      );
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to request account deletion");
    }
  };

  const handleConfirmAccountDeletion = async (e: FormEvent) => {
    e.preventDefault();
    clearFeedback();
    try {
      const res = await apiFetch("/api/v1/identity/me/delete-confirm", {
        method: "POST",
        body: JSON.stringify({
          confirmation_token: deleteToken,
          confirmation_phrase: deletePhrase,
        }),
      });
      if (res.data_export) {
        setExportedDataJson(JSON.stringify(res.data_export, null, 2));
      }
      if (typeof window !== "undefined" && typeof window.localStorage?.removeItem === "function") {
        window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      }
      setToken(null);
      setMe(null);
      setWorkspaces([]);
      setSessions([]);
      setMembers([]);
      setActiveWorkspaceId(null);
      setDeletionRequested(false);
      setDeleteToken("");
      setDeletePhrase("");
      setAuthTab("login");
      setStatusMessage("Account deleted. Your final data export was generated.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to confirm account deletion");
    }
  };

  return (
    <div data-testid="account-workspace-panel" style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
      {statusMessage ? (
        <div
          data-testid="settings-status-banner"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: theme.colors.surfaceMuted,
            border: "1px solid #15803d",
            color: "#15803d",
            fontSize: "0.875rem",
          }}
        >
          {statusMessage}
        </div>
      ) : null}

      {errorMessage ? (
        <div
          data-testid="settings-error-banner"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: theme.colors.surfaceMuted,
            border: "1px solid #b91c1c",
            color: "#b91c1c",
            fontSize: "0.875rem",
          }}
        >
          {errorMessage}
        </div>
      ) : null}

      {!me ? (
        <div data-testid="auth-portal" style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
            {(
              [
                ["login", "Sign In"],
                ["register", "Register"],
                ["verify", "Verify Email"],
                ["reset", "Reset Password"],
              ] as const
            ).map(([tabKey, label]) => (
              <button
                key={tabKey}
                type="button"
                data-testid={`auth-tab-${tabKey}`}
                onClick={() => {
                  clearFeedback();
                  setAuthTab(tabKey);
                }}
                style={authTab === tabKey ? buttonPrimaryStyle : buttonSecondaryStyle}
              >
                {label}
              </button>
            ))}
          </div>

          {authTab === "login" ? (
            <form onSubmit={(e) => void handleLogin(e)} data-testid="login-form" style={{ display: "flex", flexDirection: "column", gap: "12px", maxWidth: "420px" }}>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Email
                <input
                  type="email"
                  required
                  value={loginEmail}
                  onChange={(e) => setLoginEmail(e.target.value)}
                  placeholder="you@example.com"
                  style={inputStyle}
                />
              </label>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Password
                <input
                  type="password"
                  required
                  value={loginPassword}
                  onChange={(e) => setLoginPassword(e.target.value)}
                  style={inputStyle}
                />
              </label>
              <button type="submit" style={buttonPrimaryStyle}>
                Sign In
              </button>
            </form>
          ) : null}

          {authTab === "register" ? (
            <form onSubmit={(e) => void handleRegister(e)} data-testid="register-form" style={{ display: "flex", flexDirection: "column", gap: "12px", maxWidth: "420px" }}>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Full Name
                <input
                  type="text"
                  required
                  value={regName}
                  onChange={(e) => setRegName(e.target.value)}
                  placeholder="Alex Rivera"
                  style={inputStyle}
                />
              </label>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Email
                <input
                  type="email"
                  required
                  value={regEmail}
                  onChange={(e) => setRegEmail(e.target.value)}
                  placeholder="alex@example.com"
                  style={inputStyle}
                />
              </label>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Password (min 8 chars)
                <input
                  type="password"
                  required
                  minLength={8}
                  value={regPassword}
                  onChange={(e) => setRegPassword(e.target.value)}
                  style={inputStyle}
                />
              </label>
              <button type="submit" style={buttonPrimaryStyle}>
                Create Account
              </button>
            </form>
          ) : null}

          {authTab === "verify" ? (
            <form onSubmit={(e) => void handleVerifyEmail(e)} data-testid="verify-form" style={{ display: "flex", flexDirection: "column", gap: "12px", maxWidth: "420px" }}>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Verification Token
                <input
                  type="text"
                  required
                  value={verifyToken}
                  onChange={(e) => setVerifyToken(e.target.value)}
                  placeholder="Paste verification token"
                  style={inputStyle}
                />
              </label>
              <button type="submit" style={buttonPrimaryStyle}>
                Verify Email
              </button>
            </form>
          ) : null}

          {authTab === "reset" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "16px", maxWidth: "420px" }}>
              <form onSubmit={(e) => void handleRequestReset(e)} data-testid="reset-request-form" style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
                <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                  Account Email
                  <input
                    type="email"
                    required
                    value={resetEmail}
                    onChange={(e) => setResetEmail(e.target.value)}
                    style={inputStyle}
                  />
                </label>
                <button type="submit" style={buttonSecondaryStyle}>
                  Send Reset Link
                </button>
              </form>

              <form onSubmit={(e) => void handleConfirmReset(e)} data-testid="reset-confirm-form" style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
                <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                  Reset Token
                  <input
                    type="text"
                    required
                    value={resetToken}
                    onChange={(e) => setResetToken(e.target.value)}
                    style={inputStyle}
                  />
                </label>
                <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                  New Password
                  <input
                    type="password"
                    required
                    minLength={8}
                    value={resetNewPassword}
                    onChange={(e) => setResetNewPassword(e.target.value)}
                    style={inputStyle}
                  />
                </label>
                <button type="submit" style={buttonPrimaryStyle}>
                  Set New Password
                </button>
              </form>
            </div>
          ) : null}
        </div>
      ) : (
        <div
          data-testid="authenticated-account-view"
          data-active-section={initialSection ?? "all"}
          style={{ display: "flex", flexDirection: "column", gap: "24px" }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "12px", paddingBottom: "12px", borderBottom: `1px solid ${theme.colors.border}` }}>
            <div>
              <strong data-testid="signed-in-email">{me.email}</strong>
              <span style={{ marginLeft: "8px", fontSize: "0.8rem", color: theme.colors.textMuted }}>
                ({me.role || "member"})
              </span>
            </div>
            <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
              {(
                [
                  ["profile", "/settings/profile", "Profile"],
                  ["preferences", "/settings/preferences", "Preferences"],
                  ["workspace", "/settings/workspace", "Workspace"],
                  ["members", "/settings/members", "Members"],
                ] as const
              ).map(([secKey, href, label]) => (
                <Link
                  key={secKey}
                  href={href}
                  data-testid={`settings-section-link-${secKey}`}
                  style={{
                    ...buttonSecondaryStyle,
                    textDecoration: "none",
                    borderColor: initialSection === secKey ? theme.colors.primary : theme.colors.border,
                    backgroundColor: initialSection === secKey ? theme.colors.primary : theme.colors.surfaceMuted,
                    color: initialSection === secKey ? theme.colors.surface : theme.colors.primary,
                  }}
                >
                  {label}
                </Link>
              ))}
              <button type="button" data-testid="logout-button" onClick={() => void handleLogout()} style={buttonSecondaryStyle}>
                Log Out
              </button>
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: "20px" }}>
            <form onSubmit={(e) => void handleSaveProfile(e)} data-testid="profile-form" style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
              <h3 style={{ margin: 0, fontSize: "1rem", color: theme.colors.primary }}>Profile</h3>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Full Name
                <input type="text" required value={profileName} onChange={(e) => setProfileName(e.target.value)} style={inputStyle} />
              </label>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Bio
                <input type="text" value={profileBio} onChange={(e) => setProfileBio(e.target.value)} style={inputStyle} />
              </label>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Timezone
                <input type="text" required value={profileTimezone} onChange={(e) => setProfileTimezone(e.target.value)} style={inputStyle} />
              </label>
              <button type="submit" style={buttonPrimaryStyle}>
                Save Profile
              </button>
            </form>

            <form onSubmit={(e) => void handleSavePreferences(e)} data-testid="preferences-form" style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
              <h3 style={{ margin: 0, fontSize: "1rem", color: theme.colors.primary }}>Preferences</h3>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Theme
                <select value={prefTheme} onChange={(e) => setPrefTheme(e.target.value as "light" | "dark" | "system")} style={inputStyle}>
                  <option value="system">system</option>
                  <option value="light">light</option>
                  <option value="dark">dark</option>
                </select>
              </label>
              <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                Digest Frequency
                <select value={prefDigest} onChange={(e) => setPrefDigest(e.target.value as "daily" | "weekly" | "never")} style={inputStyle}>
                  <option value="daily">daily</option>
                  <option value="weekly">weekly</option>
                  <option value="never">never</option>
                </select>
              </label>
              <label style={{ display: "flex", alignItems: "center", gap: "8px", fontSize: "0.85rem", fontWeight: 600 }}>
                <input type="checkbox" checked={prefEmailNotifs} onChange={(e) => setPrefEmailNotifs(e.target.checked)} />
                Email Notifications
              </label>
              <button type="submit" style={buttonPrimaryStyle}>
                Save Preferences
              </button>
            </form>
          </div>

          <div data-testid="sessions-section" style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
            <h3 style={{ margin: 0, fontSize: "1rem", color: theme.colors.primary }}>Active Sessions</h3>
            {sessions.map((sess) => (
              <div
                key={sess.id}
                data-testid={`session-row-${sess.id}`}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "10px 12px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surfaceMuted,
                }}
              >
                <div style={{ fontSize: "0.85rem" }}>
                  <strong>{sess.is_current ? "Current Session" : "Active Session"}</strong>
                  <div style={{ color: theme.colors.textMuted }}>{sess.user_agent || "Browser"}</div>
                </div>
                <button type="button" onClick={() => void handleRevokeSession(sess.id)} style={buttonSecondaryStyle}>
                  Revoke
                </button>
              </div>
            ))}
          </div>

          <div data-testid="workspaces-section" style={{ display: "flex", flexDirection: "column", gap: "14px" }}>
            <h3 style={{ margin: 0, fontSize: "1rem", color: theme.colors.primary }}>Workspaces &amp; Members</h3>

            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              {workspaces.map((ws) => (
                <button
                  key={ws.id}
                  type="button"
                  data-testid={`workspace-chip-${ws.id}`}
                  onClick={() => token && void loadAccountData(token, ws.id)}
                  style={ws.id === activeWorkspaceId ? buttonPrimaryStyle : buttonSecondaryStyle}
                >
                  {ws.name} ({ws.role})
                </button>
              ))}
            </div>

            <form onSubmit={(e) => void handleCreateWorkspace(e)} data-testid="create-workspace-form" style={{ display: "flex", gap: "8px", maxWidth: "460px" }}>
              <input
                type="text"
                required
                minLength={2}
                value={newWorkspaceName}
                onChange={(e) => setNewWorkspaceName(e.target.value)}
                placeholder="New workspace name"
                style={inputStyle}
              />
              <button type="submit" style={buttonPrimaryStyle}>
                Create Workspace
              </button>
            </form>

            {activeWorkspaceId ? (
              <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
                <form onSubmit={(e) => void handleInviteMember(e)} data-testid="invite-member-form" style={{ display: "flex", gap: "8px", flexWrap: "wrap", maxWidth: "560px" }}>
                  <input
                    type="email"
                    required
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    placeholder="teammate@example.com"
                    style={{ ...inputStyle, flex: 1, minWidth: "180px" }}
                  />
                  <select value={inviteRole} onChange={(e) => setInviteRole(e.target.value)} style={{ ...inputStyle, width: "130px" }}>
                    <option value="member">member</option>
                    <option value="owner">owner</option>
                    <option value="admin">admin</option>
                    <option value="editor">editor</option>
                    <option value="viewer">viewer</option>
                  </select>
                  <button type="submit" style={buttonPrimaryStyle}>
                    Invite Member
                  </button>
                </form>

                {lastInviteToken ? (
                  <p data-testid="last-invite-token" style={{ margin: 0, fontSize: "0.8rem", color: theme.colors.textMuted }}>
                    Invitation token: <code>{lastInviteToken}</code>
                  </p>
                ) : null}

                <div data-testid="workspace-members-list" style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                  {members.map((m) => (
                    <div
                      key={m.id}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        padding: "8px 12px",
                        borderRadius: theme.radii.sm,
                        border: `1px solid ${theme.colors.border}`,
                        fontSize: "0.85rem",
                      }}
                    >
                      <span>{m.email}</span>
                      <strong>{m.role}</strong>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            <form onSubmit={(e) => void handleAcceptInvitation(e)} data-testid="accept-invite-form" style={{ display: "flex", gap: "8px", maxWidth: "460px" }}>
              <input
                type="text"
                required
                value={acceptInviteToken}
                onChange={(e) => setAcceptInviteToken(e.target.value)}
                placeholder="Paste invitation token to join workspace"
                style={inputStyle}
              />
              <button type="submit" style={buttonSecondaryStyle}>
                Accept Invitation
              </button>
            </form>
          </div>

          {activeWorkspaceId ? (
            <div data-testid="subscription-section" style={{ display: "flex", flexDirection: "column", gap: "12px", paddingTop: "12px", borderTop: `1px solid ${theme.colors.border}` }}>
              <h3 style={{ margin: 0, fontSize: "1rem", color: theme.colors.primary }}>Workspace Subscription &amp; Feature Access</h3>
              <div data-testid="entitled-features-list" style={{ fontSize: "0.85rem", color: theme.colors.textMuted }}>
                Plan: <strong>{subPlan}</strong> ({subStatus}) &middot; Entitled features:{" "}
                <span>{entitledFeatures.join(", ") || "none"}</span>
              </div>

              <form onSubmit={(e) => void handleUpdateSubscription(e)} data-testid="subscription-form" style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center", maxWidth: "560px" }}>
                <select
                  aria-label="Subscription Plan"
                  value={subPlan}
                  onChange={(e) => setSubPlan(e.target.value as "free" | "pro" | "enterprise")}
                  style={{ ...inputStyle, width: "150px" }}
                >
                  <option value="free">free</option>
                  <option value="pro">pro</option>
                  <option value="enterprise">enterprise</option>
                </select>
                <select
                  aria-label="Subscription Status"
                  value={subStatus}
                  onChange={(e) => setSubStatus(e.target.value as "active" | "trialing" | "past_due" | "canceled")}
                  style={{ ...inputStyle, width: "150px" }}
                >
                  <option value="active">active</option>
                  <option value="trialing">trialing</option>
                  <option value="past_due">past_due</option>
                  <option value="canceled">canceled</option>
                </select>
                <button type="submit" style={buttonPrimaryStyle}>
                  Update Subscription
                </button>
              </form>

              <div style={{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap" }}>
                <button
                  type="button"
                  data-testid="feature-access-check-button"
                  onClick={() => void handleCheckFeatureAccess("video_studio")}
                  style={buttonSecondaryStyle}
                >
                  Check Video Studio Access
                </button>
                {featureCheckResult ? (
                  <span data-testid="feature-access-status" style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                    {featureCheckResult}
                  </span>
                ) : null}
              </div>
            </div>
          ) : null}

          <div data-testid="account-deletion-section" style={{ display: "flex", flexDirection: "column", gap: "12px", paddingTop: "12px", borderTop: `1px solid ${theme.colors.border}` }}>
            <h3 style={{ margin: 0, fontSize: "1rem", color: "#b91c1c" }}>Data Export &amp; Account Deletion</h3>
            <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
              <button
                type="button"
                data-testid="export-data-button"
                onClick={() => void handleExportAccountData()}
                style={buttonSecondaryStyle}
              >
                Download Data Export
              </button>
              <button
                type="button"
                data-testid="request-delete-account-button"
                onClick={() => void handleRequestAccountDeletion()}
                style={{ ...buttonSecondaryStyle, borderColor: "#b91c1c", color: "#b91c1c" }}
              >
                Request Account Deletion
              </button>
            </div>

            {deletionRequested ? (
              <form
                onSubmit={(e) => void handleConfirmAccountDeletion(e)}
                data-testid="confirm-delete-account-form"
                style={{ display: "flex", flexDirection: "column", gap: "10px", maxWidth: "460px" }}
              >
                <p data-testid="delete-export-offer" style={{ margin: 0, fontSize: "0.85rem", color: theme.colors.textMuted }}>
                  Download your data export above before confirming permanent deletion.
                </p>
                <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                  Deletion Confirmation Token
                  <input
                    type="text"
                    required
                    value={deleteToken}
                    onChange={(e) => setDeleteToken(e.target.value)}
                    placeholder="Confirmation token"
                    style={inputStyle}
                  />
                </label>
                <label style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                  Type DELETE to confirm
                  <input
                    type="text"
                    required
                    value={deletePhrase}
                    onChange={(e) => setDeletePhrase(e.target.value)}
                    placeholder="DELETE"
                    style={inputStyle}
                  />
                </label>
                <button
                  type="submit"
                  data-testid="confirm-delete-account-button"
                  style={{ ...buttonPrimaryStyle, backgroundColor: "#b91c1c" }}
                >
                  Confirm Account Deletion
                </button>
              </form>
            ) : null}

            {exportedDataJson ? (
              <pre
                data-testid="exported-data-preview"
                style={{
                  margin: 0,
                  padding: "10px",
                  borderRadius: theme.radii.sm,
                  backgroundColor: theme.colors.surfaceMuted,
                  border: `1px solid ${theme.colors.border}`,
                  fontSize: "0.75rem",
                  maxHeight: "180px",
                  overflow: "auto",
                }}
              >
                {exportedDataJson}
              </pre>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
