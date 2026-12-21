import { theme } from "@/styles/theme";

const FOUNDATION_ITEMS = [
  {
    id: "test-harness",
    title: "Test Harness",
    status: "configured",
    summary: "Pytest + httpx AsyncClient backend, Vitest + Playwright frontend",
  },
  {
    id: "deploy-pipeline",
    title: "Deployment Pipeline",
    status: "configured",
    summary: "Staging auto-deploy on main, tagged production promotion (v*), CI/CD Alembic migrations",
  },
  {
    id: "database-backups",
    title: "Database Backups & Retention",
    status: "configured",
    summary: "Daily pg_dump with SHA-256 verification and 7d daily / 4w weekly / 6m monthly retention",
  },
] as const;

export function OperationsReadinessPanel() {
  return (
    <div data-testid="operations-readiness-panel" style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
      <div>
        <h2
          style={{
            margin: 0,
            fontSize: "1.125rem",
            fontWeight: 600,
            color: theme.colors.primary,
          }}
        >
          Platform Operations &amp; Foundation
        </h2>
        <p style={{ margin: "4px 0 0", fontSize: "0.875rem", color: theme.colors.textMuted }}>
          Verification harness, CI/CD promotion pipeline, and PostgreSQL backup retention
        </p>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
          gap: "12px",
        }}
      >
        {FOUNDATION_ITEMS.map((item) => (
          <div
            key={item.id}
            data-testid={`ops-card-${item.id}`}
            style={{
              padding: "14px",
              borderRadius: theme.radii.sm,
              border: `1px solid ${theme.colors.border}`,
              backgroundColor: theme.colors.surfaceMuted,
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "6px" }}>
              <span style={{ fontSize: "0.875rem", fontWeight: 600, color: theme.colors.primary }}>
                {item.title}
              </span>
              <span
                style={{
                  fontSize: "0.75rem",
                  fontWeight: 600,
                  color: "#15803d",
                  textTransform: "uppercase",
                }}
              >
                {item.status}
              </span>
            </div>
            <p style={{ margin: 0, fontSize: "0.8rem", color: theme.colors.textMuted, lineHeight: 1.45 }}>
              {item.summary}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}
