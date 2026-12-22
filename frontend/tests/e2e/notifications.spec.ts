import { expect, test } from "@playwright/test";

test("notification center bell renders and opens activity feed on overview", async ({ page }) => {
  await page.goto("/overview");
  const bell = page.getByTestId("notification-bell-button");
  await expect(bell).toBeVisible();
  await expect(page.getByTestId("notification-unread-badge")).toBeVisible();

  await bell.click();
  await expect(page.getByTestId("notification-panel")).toBeVisible();
});
