"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

export interface SocialAccountItem {
  id: string;
  workspace_id: string;
  platform: "youtube" | "instagram" | "linkedin";
  external_account_id: string;
  account_handle: string;
  display_name: string;
  status: "connected" | "disconnected";
  granted_scopes: string[];
  official_api_name: string;
  supported_capabilities: string[];
  has_access_token: boolean;
  has_refresh_token: boolean;
  token_expires_at: string | null;
  last_refreshed_at: string | null;
}

const inputStyle: React.CSSProperties = {
  width: "100%",
  padding: "8px 12px",
  borderRadius: theme.radii.sm,
  border: `1px solid ${theme.colors.border}`,
  backgroundColor: theme.colors.surface,
  color: theme.colors.text,
  fontSize: "0.9rem",
};

const labelStyle: React.CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: "6px",
  fontSize: "0.82rem",
  fontWeight: 600,
  color: theme.colors.textMuted,
};

export function SocialAccountsPanel() {
  const [token, setToken] = useState<string | null>(null);
  const [accounts, setAccounts] = useState<SocialAccountItem[]>([]);
  const [platform, setPlatform] = useState<"youtube" | "instagram" | "linkedin">("youtube");
  const [accountHandle, setAccountHandle] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [refreshToken, setRefreshToken] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      setToken(window.localStorage.getItem(TOKEN_STORAGE_KEY));
    }
  }, []);

  const authHeaders = useCallback((): Record<string, string> => {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    return headers;
  }, [token]);

  const loadAccounts = useCallback(async () => {
    if (!token) {
      setAccounts([]);
      return;
    }
    setLoading(true);
    try {
      const res = await fetch("/api/v1/social/accounts", { headers: authHeaders() });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        setError(body?.error?.message || "Failed to load connected social accounts.");
        return;
      }
      const data: SocialAccountItem[] = await res.json();
      setAccounts(data);
    } catch {
      setError("Network error while loading social accounts.");
    } finally {
      setLoading(false);
    }
  }, [token, authHeaders]);

  useEffect(() => {
    void loadAccounts();
  }, [loadAccounts]);

  async function handleConnect(e: FormEvent) {
    e.preventDefault();
    if (!token) {
      setError("Sign in on Settings to connect social accounts.");
      return;
    }
    setError(null);
    setMessage(null);
    try {
      const res = await fetch("/api/v1/social/accounts/connect", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
          platform,
          account_handle: accountHandle,
          display_name: displayName,
          access_token: accessToken,
          refresh_token: refreshToken || undefined,
        }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(body?.error?.message || "Failed to connect social account.");
        return;
      }
      setAccountHandle("");
      setDisplayName("");
      setAccessToken("");
      setRefreshToken("");
      setMessage(`Connected ${body.display_name} (${body.official_api_name}).`);
      await loadAccounts();
    } catch {
      setError("Network error while connecting social account.");
    }
  }

  async function handleRefresh(accountId: string) {
    setError(null);
    setMessage(null);
    const res = await fetch(`/api/v1/social/accounts/${accountId}/refresh`, {
      method: "POST",
      headers: authHeaders(),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(body?.error?.message || "Failed to refresh OAuth token.");
      return;
    }
    setMessage(`Refreshed OAuth token for ${body.display_name}.`);
    await loadAccounts();
  }

  async function handleDisconnect(accountId: string) {
    setError(null);
    setMessage(null);
    const res = await fetch(`/api/v1/social/accounts/${accountId}`, {
      method: "DELETE",
      headers: authHeaders(),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(body?.error?.message || "Failed to disconnect social account.");
      return;
    }
    setMessage(
      `Disconnected ${body.platform} account. Tokens removed and ${body.stopped_post_count} pending post(s) stopped.`
    );
    await loadAccounts();
  }

  return (
    <section
      data-testid="social-accounts-panel"
      style={{
        marginTop: "28px",
        paddingTop: "24px",
        borderTop: `1px solid ${theme.colors.border}`,
        display: "flex",
        flexDirection: "column",
        gap: "16px",
      }}
    >
      <div>
        <h2
          style={{
            margin: 0,
            fontFamily: theme.typography.headingFont,
            fontSize: "1.25rem",
            color: theme.colors.primary,
          }}
        >
          Social Publishing Accounts
        </h2>
        <p style={{ margin: "6px 0 0", fontSize: "0.9rem", color: theme.colors.textMuted }}>
          Connect YouTube, Instagram, and LinkedIn OAuth accounts. Tokens are encrypted at rest and
          never returned by the API.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          data-testid="social-accounts-error"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#FEF2F2",
            border: "1px solid #FECACA",
            color: "#991B1B",
            fontSize: "0.88rem",
          }}
        >
          {error}
        </div>
      )}

      {message && (
        <div
          data-testid="social-accounts-message"
          style={{
            padding: "10px 14px",
            borderRadius: theme.radii.sm,
            backgroundColor: "#ECFDF5",
            border: "1px solid #A7F3D0",
            color: "#065F46",
            fontSize: "0.88rem",
          }}
        >
          {message}
        </div>
      )}

      <form
        onSubmit={handleConnect}
        data-testid="connect-social-account-form"
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
          gap: "12px",
          padding: "16px",
          borderRadius: theme.radii.md,
          border: `1px solid ${theme.colors.border}`,
          backgroundColor: theme.colors.background,
        }}
      >
        <label style={labelStyle}>
          Platform
          <select
            data-testid="social-platform-select"
            value={platform}
            onChange={(e) => setPlatform(e.target.value as "youtube" | "instagram" | "linkedin")}
            style={inputStyle}
          >
            <option value="youtube">YouTube (Data API v3)</option>
            <option value="instagram">Instagram (Graph API)</option>
            <option value="linkedin">LinkedIn (Posts &amp; Videos API)</option>
          </select>
        </label>

        <label style={labelStyle}>
          Account Handle
          <input
            data-testid="social-handle-input"
            type="text"
            required
            placeholder="@discoverx"
            value={accountHandle}
            onChange={(e) => setAccountHandle(e.target.value)}
            style={inputStyle}
          />
        </label>

        <label style={labelStyle}>
          Display Name
          <input
            data-testid="social-display-name-input"
            type="text"
            required
            placeholder="DiscoverX Official"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            style={inputStyle}
          />
        </label>

        <label style={labelStyle}>
          OAuth Access Token
          <input
            data-testid="social-access-token-input"
            type="password"
            required
            minLength={8}
            placeholder="Paste OAuth access token"
            value={accessToken}
            onChange={(e) => setAccessToken(e.target.value)}
            style={inputStyle}
          />
        </label>

        <label style={labelStyle}>
          OAuth Refresh Token
          <input
            data-testid="social-refresh-token-input"
            type="password"
            placeholder="Optional refresh token"
            value={refreshToken}
            onChange={(e) => setRefreshToken(e.target.value)}
            style={inputStyle}
          />
        </label>

        <div style={{ display: "flex", alignItems: "flex-end" }}>
          <button
            type="submit"
            data-testid="connect-social-account-button"
            style={{
              padding: "9px 16px",
              borderRadius: theme.radii.sm,
              border: "none",
              backgroundColor: theme.colors.primary,
              color: "#FFFFFF",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Connect Account
          </button>
        </div>
      </form>

      <div data-testid="connected-social-accounts-list" style={{ display: "grid", gap: "10px" }}>
        {loading && (
          <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.88rem" }}>
            Loading connected accounts...
          </p>
        )}
        {!loading && accounts.length === 0 && (
          <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.88rem" }}>
            No social accounts connected yet.
          </p>
        )}
        {accounts.map((acc) => (
          <div
            key={acc.id}
            data-testid={`social-account-card-${acc.id}`}
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: "12px",
              padding: "14px 16px",
              borderRadius: theme.radii.md,
              border: `1px solid ${theme.colors.border}`,
              backgroundColor: theme.colors.surface,
            }}
          >
            <div>
              <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                <span style={{ fontWeight: 600, color: theme.colors.primary }}>
                  {acc.display_name} ({acc.account_handle})
                </span>
                <span
                  data-testid={`social-account-status-${acc.id}`}
                  style={{
                    fontSize: "0.72rem",
                    fontWeight: 600,
                    padding: "2px 8px",
                    borderRadius: theme.radii.sm,
                    backgroundColor: acc.status === "connected" ? "#ECFDF5" : "#FEF2F2",
                    color: acc.status === "connected" ? "#065F46" : "#991B1B",
                    border: `1px solid ${acc.status === "connected" ? "#A7F3D0" : "#FECACA"}`,
                    textTransform: "capitalize",
                  }}
                >
                  {acc.status}
                </span>
              </div>
              <div
                data-testid={`social-account-permissions-${acc.id}`}
                style={{ fontSize: "0.82rem", color: theme.colors.textMuted, marginTop: "4px" }}
              >
                Platform: <strong>{acc.platform}</strong> &middot; {acc.official_api_name} &middot;{" "}
                Permissions: {acc.granted_scopes.join(", ")}
              </div>
              <div
                data-testid={`social-account-last-sync-${acc.id}`}
                style={{ fontSize: "0.78rem", color: theme.colors.textMuted, marginTop: "2px" }}
              >
                Capabilities: {acc.supported_capabilities.join(", ")} &middot; Encrypted Token:{" "}
                {acc.has_access_token ? "Stored" : "None"} &middot; Last Sync:{" "}
                {acc.last_refreshed_at ? new Date(acc.last_refreshed_at).toLocaleString() : "Never"}
              </div>
            </div>
            <div style={{ display: "flex", gap: "8px" }}>
              {acc.has_refresh_token && (
                <button
                  type="button"
                  data-testid={`refresh-social-account-${acc.id}`}
                  onClick={() => void handleRefresh(acc.id)}
                  style={{
                    padding: "6px 12px",
                    borderRadius: theme.radii.sm,
                    border: `1px solid ${theme.colors.border}`,
                    backgroundColor: theme.colors.background,
                    color: theme.colors.text,
                    cursor: "pointer",
                    fontSize: "0.82rem",
                  }}
                >
                  Refresh Token
                </button>
              )}
              <button
                type="button"
                data-testid={`disconnect-social-account-${acc.id}`}
                onClick={() => void handleDisconnect(acc.id)}
                style={{
                  padding: "6px 12px",
                  borderRadius: theme.radii.sm,
                  border: "1px solid #FECACA",
                  backgroundColor: "#FEF2F2",
                  color: "#991B1B",
                  cursor: "pointer",
                  fontSize: "0.82rem",
                }}
              >
                Disconnect
              </button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
