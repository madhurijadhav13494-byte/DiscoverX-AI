export interface ModuleDefinition {
  slug: string;
  label: string;
  description: string;
  section: "workspace" | "studio" | "system";
}

export const MODULES: readonly ModuleDefinition[] = [
  {
    slug: "overview",
    label: "Overview",
    description: "Editorial command center for your active content pipeline.",
    section: "workspace",
  },
  {
    slug: "discover",
    label: "Discover",
    description: "Surface emerging topics, trends, and audience signals.",
    section: "workspace",
  },
  {
    slug: "research",
    label: "Research",
    description: "Collect sources, notes, and structured evidence.",
    section: "workspace",
  },
  {
    slug: "scripts",
    label: "Scripts",
    description: "Distraction-free script editor with floating toolbar.",
    section: "studio",
  },
  {
    slug: "video-studio",
    label: "Video Studio",
    description: "Assemble scenes, voiceovers, and visual cuts.",
    section: "studio",
  },
  {
    slug: "calendar",
    label: "Calendar",
    description: "Plan publishing cadences and production milestones.",
    section: "studio",
  },
  {
    slug: "library",
    label: "Library",
    description: "Browse media assets, drafts, and archived productions.",
    section: "studio",
  },
  {
    slug: "analytics",
    label: "Analytics",
    description: "Measure retention, reach, and topic performance.",
    section: "workspace",
  },
  {
    slug: "integrations",
    label: "Integrations",
    description: "Connect publishing channels and external data sources.",
    section: "system",
  },
  {
    slug: "billing",
    label: "Billing",
    description: "Manage subscription plans, usage, and invoices.",
    section: "system",
  },
  {
    slug: "settings",
    label: "Settings",
    description: "Configure workspace preferences and brand defaults.",
    section: "system",
  },
  {
    slug: "admin",
    label: "Admin",
    description: "Workspace governance, members, and audit controls.",
    section: "system",
  },
] as const;

export function getModuleBySlug(slug: string): ModuleDefinition | undefined {
  return MODULES.find((mod) => mod.slug === slug);
}
