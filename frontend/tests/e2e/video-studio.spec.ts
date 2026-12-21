import { expect, test } from "@playwright/test";

test("video studio page plans scenes, renders video, previews, and exports MP4", async ({
  page,
}) => {
  const uniqueEmail = `e2e-vid-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  // Register, verify, and login via /settings
  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Video Creator");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  // Create a script in /scripts first
  await page.getByTestId("nav-link-scripts").click();
  await expect(page.getByTestId("script-studio-panel")).toBeVisible();
  await page.getByTestId("script-topic-input").fill("E2E Video Studio Topic");
  await page.getByTestId("script-generate-btn").click();
  await expect(page.getByTestId("script-editor-view")).toBeVisible();

  // Navigate to /video-studio via sidebar
  await page.getByTestId("nav-link-video-studio").click();
  await expect(page.getByTestId("video-studio-panel")).toBeVisible();
  await expect(page.getByTestId("video-generate-form")).toBeVisible();

  // Generate video
  await page.getByTestId("video-generate-btn").click();
  await expect(page.getByTestId("video-job-detail")).toBeVisible();
  await expect(page.getByTestId("video-job-status")).toHaveText("completed", { timeout: 15000 });
  await expect(page.getByTestId("video-validation-status")).toHaveText("passed");

  // Preview and Export MP4
  await page.getByTestId("video-preview-btn").click();
  await expect(page.getByTestId("video-preview-player")).toBeVisible();

  await page.getByTestId("video-export-btn").click();
  await expect(page.getByTestId("video-export-receipt")).toContainText(".mp4");
});
