import { expect, test } from "@playwright/test";

const MODULES = [
  { slug: "overview", label: "Overview" },
  { slug: "discover", label: "Discover" },
  { slug: "research", label: "Research" },
  { slug: "scripts", label: "Scripts" },
  { slug: "video-studio", label: "Video Studio" },
  { slug: "calendar", label: "Calendar" },
  { slug: "library", label: "Library" },
  { slug: "analytics", label: "Analytics" },
  { slug: "integrations", label: "Integrations" },
  { slug: "billing", label: "Billing" },
  { slug: "settings", label: "Settings" },
  { slug: "admin", label: "Admin" },
] as const;

test("sidebar navigation renders and routes to all 12 module pages", async ({ page }) => {
  await page.goto("/overview");
  await expect(page.getByTestId("sidebar-nav")).toBeVisible();

  for (const mod of MODULES) {
    await page.getByTestId(`nav-link-${mod.slug}`).click();
    await expect(page).toHaveURL(new RegExp(`/${mod.slug}$`));
    const section = page.getByTestId(`module-page-${mod.slug}`);
    await expect(section).toBeVisible();
    await expect(section.getByRole("heading", { name: mod.label, exact: true })).toBeVisible();
  }
});

test("uses teal accent colour token across CSS variables and active UI", async ({ page }) => {
  await page.goto("/overview");

  const accentVar = await page.evaluate(() =>
    getComputedStyle(document.documentElement).getPropertyValue("--color-accent").trim()
  );
  expect(accentVar.toLowerCase()).toBe("#0d9488");

  await expect(page.getByTestId("nav-link-overview")).toHaveCSS(
    "border-left-color",
    "rgb(13, 148, 136)"
  );
  await expect(
    page.getByTestId("module-page-overview").getByText("DiscoverX Studio", { exact: true })
  ).toHaveCSS("color", "rgb(13, 148, 136)");
});
