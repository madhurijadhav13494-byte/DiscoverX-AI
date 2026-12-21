import { expect, test } from "@playwright/test";

test("home redirects to overview and admin menu link shows operations readiness", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/overview$/);

  await page.getByTestId("nav-link-admin").click();
  await expect(page).toHaveURL(/\/admin$/);

  const panel = page.getByTestId("operations-readiness-panel");
  await expect(panel).toBeVisible();
  await expect(page.getByTestId("ops-card-test-harness")).toContainText("Test Harness");
  await expect(page.getByTestId("ops-card-deploy-pipeline")).toContainText("Deployment Pipeline");
  await expect(page.getByTestId("ops-card-database-backups")).toContainText("Database Backups & Retention");
});
