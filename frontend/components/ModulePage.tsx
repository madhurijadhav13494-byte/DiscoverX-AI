import type { ReactNode } from "react";
import { getModuleBySlug } from "@/lib/modules";
import { theme } from "@/styles/theme";

interface ModulePageProps {
  slug: string;
  children?: ReactNode;
}

export function ModulePage({ slug, children }: ModulePageProps) {
  const mod = getModuleBySlug(slug);
  const title = mod?.label ?? slug;
  const description = mod?.description ?? "Module workspace";

  return (
    <section
      data-testid={`module-page-${slug}`}
      style={{
        display: "flex",
        flexDirection: "column",
        gap: theme.spacing.sectionGap,
        maxWidth: "1200px",
      }}
    >
      <header
        style={{
          borderBottom: `1px solid ${theme.colors.border}`,
          paddingBottom: "20px",
        }}
      >
        <p
          style={{
            margin: 0,
            marginBottom: "8px",
            fontSize: "0.75rem",
            fontWeight: 600,
            letterSpacing: "0.08em",
            textTransform: "uppercase",
            color: theme.colors.accent,
          }}
        >
          DiscoverX Studio
        </p>
        <h1
          style={{
            margin: 0,
            fontFamily: theme.typography.headingFont,
            fontSize: "2rem",
            fontWeight: 600,
            lineHeight: 1.2,
            color: theme.colors.primary,
          }}
        >
          {title}
        </h1>
        <p
          style={{
            margin: 0,
            marginTop: "8px",
            fontSize: "1rem",
            color: theme.colors.textMuted,
          }}
        >
          {description}
        </p>
      </header>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: theme.layout.asymmetricColumns,
          gap: "24px",
        }}
      >
        <div
          style={{
            backgroundColor: theme.colors.surface,
            border: `1px solid ${theme.colors.border}`,
            borderRadius: theme.radii.lg,
            padding: "28px",
            minHeight: "220px",
          }}
        >
          {children ? (
            children
          ) : (
            <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.95rem" }}>
              {title} workspace is ready.
            </p>
          )}
        </div>

        <aside
          style={{
            backgroundColor: theme.colors.surfaceMuted,
            border: `1px solid ${theme.colors.border}`,
            borderRadius: theme.radii.sm,
            padding: "24px",
            minHeight: "220px",
          }}
        >
          <p style={{ margin: 0, color: theme.colors.textMuted, fontSize: "0.875rem" }}>
            Context panel
          </p>
        </aside>
      </div>
    </section>
  );
}
