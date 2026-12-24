import { describe, expect, it } from "vitest";

import { MODULES, getModuleBySlug } from "@/lib/modules";
import { theme } from "@/styles/theme";

describe("theme tokens", () => {
  it("defines the owner design tokens", () => {
    expect(theme.colors.primary).toBe("#111827");
    expect(theme.colors.accent).toBe("#0d9488");
    expect(theme.colors.accentHover).toBe("#0f766e");
    expect(theme.colors.background).toBe("#fbfaf7");
    expect(theme.colors.text).toBe("#111827");
    expect(theme.typography.headingFont).toContain("Fraunces");
    expect(theme.typography.bodyFont).toContain("Inter");
    expect(theme.radii.sm).toBe("2px");
    expect(theme.radii.lg).toBe("4px");
    expect(theme.spacing.density).toBe("airy");
    expect(theme.layout.gridStyle).toBe("asymmetric");
    expect(theme.editor.mode).toBe("distraction-free");
    expect(theme.editor.toolbar).toBe("floating");
  });
});

describe("modules registry", () => {
  it("contains all 12 expected modules", () => {
    const slugs = MODULES.map((m) => m.slug);
    expect(slugs).toEqual([
      "overview",
      "discover",
      "research",
      "scripts",
      "video-studio",
      "calendar",
      "library",
      "analytics",
      "integrations",
      "billing",
      "settings",
      "admin",
    ]);
  });

  it("looks up modules by slug", () => {
    expect(getModuleBySlug("video-studio")?.label).toBe("Video Studio");
    expect(getModuleBySlug("nonexistent")).toBeUndefined();
  });
});
