/**
 * DiscoverX AI design tokens.
 * Warm editorial studio aesthetic: airy density, asymmetric grids,
 * sharp 2-4px corners, and a distraction-free editor with floating toolbar.
 */
export const theme = {
  colors: {
    primary: "#111827",
    accent: "#0d9488",
    accentHover: "#0f766e",
    background: "#fbfaf7",
    surface: "#ffffff",
    surfaceMuted: "#f4f1ea",
    text: "#111827",
    textMuted: "#4b5563",
    border: "#e5e0d5",
  },
  typography: {
    headingFont: '"Fraunces", Georgia, serif',
    bodyFont: '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
  },
  radii: {
    sm: "2px",
    md: "3px",
    lg: "4px",
  },
  spacing: {
    density: "airy",
    sidebarWidth: "248px",
    contentPadding: "32px",
    sectionGap: "28px",
  },
  layout: {
    gridStyle: "asymmetric",
    asymmetricColumns: "minmax(0, 1.65fr) minmax(280px, 1fr)",
  },
  editor: {
    mode: "distraction-free",
    toolbar: "floating",
    maxWidth: "760px",
  },
} as const;

export type Theme = typeof theme;
