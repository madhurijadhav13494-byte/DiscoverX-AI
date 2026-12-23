import { expect, test } from "@playwright/test";

test("connects social account, schedules video with approval gate, publishes, and disconnects", async ({
  page,
}) => {
  const uniqueEmail = `e2e-pub-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  // Register, verify, and login via /settings
  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Social Publisher");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  // Create a script and generate a validated video
  await page.getByTestId("nav-link-scripts").click();
  await page.getByTestId("script-topic-input").fill("E2E Social Publishing Topic");
  await page.getByTestId("script-generate-btn").click();
  await expect(page.getByTestId("script-editor-view")).toBeVisible();

  await page.getByTestId("nav-link-video-studio").click();
  await page.getByTestId("video-generate-btn").click();
  await expect(page.getByTestId("video-job-status")).toHaveText("completed", { timeout: 15000 });

  // Connect YouTube account on /integrations
  await page.getByTestId("nav-link-integrations").click();
  await expect(page.getByTestId("social-accounts-panel")).toBeVisible();
  await page.getByTestId("social-platform-select").selectOption("youtube");
  await page.getByTestId("social-handle-input").fill("@e2e_discoverx");
  await page.getByTestId("social-display-name-input").fill("E2E DiscoverX YouTube");
  await page.getByTestId("social-access-token-input").fill("e2e-oauth-access-token-12345");
  await page.getByTestId("social-refresh-token-input").fill("e2e-oauth-refresh-token-12345");
  await page.getByTestId("connect-social-account-button").click();

  await expect(page.getByTestId("social-accounts-message")).toContainText("E2E DiscoverX YouTube");
  await expect(page.locator('[data-testid^="social-account-status-"]').first()).toContainText(
    "connected"
  );
  await expect(page.locator('[data-testid^="social-account-permissions-"]').first()).toContainText(
    "Permissions:"
  );
  await expect(page.locator('[data-testid^="social-account-last-sync-"]').first()).toContainText(
    "Last Sync:"
  );

  // Schedule and approve publish on /calendar
  await page.getByTestId("nav-link-calendar").click();
  await expect(page.getByTestId("publishing-panel")).toBeVisible();
  await expect(page.getByTestId("content-calendar-section")).toBeVisible();
  await page.getByTestId("publish-thumbnail-title-input").fill("E2E Launch Thumbnail");
  await page.getByTestId("schedule-post-button").click();

  await expect(page.getByTestId("publishing-message")).toContainText("Explicit approval required");

  // Verify calendar view tabs (Monthly, Weekly, List) and filters
  await page.getByTestId("calendar-view-month").click();
  await expect(page.getByTestId("calendar-month-grid")).toBeVisible();
  await page.getByTestId("calendar-view-week").click();
  await expect(page.getByTestId("calendar-week-grid")).toBeVisible();
  await page.getByTestId("calendar-view-list").click();
  await expect(page.getByTestId("publishing-history-list")).toBeVisible();

  await page.getByTestId("calendar-platform-filter").selectOption("youtube");
  await page.getByTestId("calendar-status-filter").selectOption("draft");

  // Approve & Schedule, then reschedule via calendar modal, then Publish Now
  const approveScheduleButton = page.locator('[data-testid^="approve-schedule-"]').first();
  await expect(approveScheduleButton).toBeVisible();
  await approveScheduleButton.click();
  await expect(page.getByTestId("publishing-message")).toContainText("Post status: scheduled");

  await page.getByTestId("calendar-status-filter").selectOption("scheduled");
  const detailsButton = page.locator('[data-testid^="open-calendar-entry-"]').first();
  await expect(detailsButton).toBeVisible();
  await detailsButton.click();
  await expect(page.getByTestId("calendar-entry-modal")).toBeVisible();
  await page.getByTestId("calendar-reschedule-input").fill("2026-12-28T14:00");
  await page.getByTestId("calendar-reschedule-submit").click();
  await expect(page.getByTestId("publishing-message")).toContainText("Post rescheduled");
  await page.getByTestId("calendar-modal-close").click();

  const publishNowButton = page.locator('[data-testid^="publish-now-"]').first();
  await expect(publishNowButton).toBeVisible();
  await publishNowButton.click();

  await expect(page.getByTestId("publishing-message")).toContainText("Post status: published");

  // Disconnect account on /integrations
  await page.getByTestId("nav-link-integrations").click();
  const disconnectButton = page.locator('[data-testid^="disconnect-social-account-"]').first();
  await expect(disconnectButton).toBeVisible();
  await disconnectButton.click();
  await expect(page.getByTestId("social-accounts-message")).toContainText("Tokens removed");
});
