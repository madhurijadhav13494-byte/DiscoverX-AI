import { expect, test } from "@playwright/test";

test("overview page displays live backend infrastructure and alembic status", async ({ page }) => {
  await page.goto("/overview");

  const panel = page.getByTestId("system-status-panel");
  await expect(panel).toBeVisible();

  await expect(page.getByTestId("status-postgres")).toContainText("ok");
  await expect(page.getByTestId("status-redis")).toContainText("ok");
  await expect(page.getByTestId("status-minio")).toContainText("ok");
  await expect(page.getByTestId("status-alembic")).toContainText(/00\d+_[a-z0-9_]+ \(current\)/);

  await page.getByRole("button", { name: /Refresh status/i }).click();
  await expect(page.getByTestId("status-postgres")).toContainText("ok");
});
