"use client";

import { useCallback, useEffect, useState } from "react";
import { theme } from "@/styles/theme";

interface SystemStatusResponse {
  status: string;
  service: string;
  environment: string;
  checks: {
    postgres: string;
    redis: string;
    minio: string;
  };
  database: {
    alembic_revision: string | null;
    alembic_head: string | null;
    migration_current: boolean;
  };
}

export function SystemStatusPanel() {
  const [data, setData] = useState<SystemStatusResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadStatus = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/system-status", { cache: "no-store" });
      const payload: SystemStatusResponse = await res.json();
      setData(payload);
    } catch {
      setError("Unable to reach backend status endpoint.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const rows = [
    {
      id: "postgres",
      label: "PostgreSQL Database",
      value: data?.checks.postgres ?? (loading ? "checking" : "unavailable"),
    },
    {
      id: "redis",
      label: "Redis Cache",
      value: data?.checks.redis ?? (loading ? "checking" : "unavailable"),
    },
    {
      id: "minio",
      label: "MinIO Storage",
      value: data?.checks.minio ?? (loading ? "checking" : "unavailable"),
    },
    {
      id: "alembic",
      label: "Alembic Schema Baseline",
      value: data?.database.alembic_revision
        ? `${data.database.alembic_revision} (${data.database.migration_current ? "current" : "outdated"})`
        : loading
          ? "checking"
          : "not applied",
    },
  ];

  return (
    <div data-testid="system-status-panel" style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px" }}>
        <div>
          <h2
            style={{
              margin: 0,
              fontSize: "1.125rem",
              fontWeight: 600,
              color: theme.colors.primary,
            }}
          >
            System &amp; Infrastructure Status
          </h2>
          <p style={{ margin: "4px 0 0", fontSize: "0.875rem", color: theme.colors.textMuted }}>
            Live backend connectivity and Alembic migration baseline
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadStatus()}
          disabled={loading}
          style={{
            padding: "8px 14px",
            borderRadius: theme.radii.sm,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.surfaceMuted,
            color: theme.colors.primary,
            fontSize: "0.875rem",
            fontWeight: 500,
            cursor: loading ? "wait" : "pointer",
          }}
        >
          {loading ? "Refreshing..." : "Refresh status"}
        </button>
      </div>

      {error ? (
        <p data-testid="system-status-error" style={{ margin: 0, color: "#b91c1c", fontSize: "0.875rem" }}>
          {error}
        </p>
      ) : null}

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
          gap: "12px",
        }}
      >
        {rows.map((row) => {
          const healthy = row.value === "ok" || row.value.includes("current");
          return (
            <div
              key={row.id}
              data-testid={`status-${row.id}`}
              style={{
                padding: "14px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor: theme.colors.surfaceMuted,
              }}
            >
              <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted, marginBottom: "6px" }}>
                {row.label}
              </div>
              <div
                style={{
                  fontSize: "0.95rem",
                  fontWeight: 600,
                  color: healthy ? "#15803d" : theme.colors.primary,
                }}
              >
                {row.value}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
