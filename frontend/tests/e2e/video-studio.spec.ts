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

  // Video Editing Studio: timeline, text, image, audio, subtitles, branding, aspect ratio, save
  await expect(page.getByTestId("video-editing-studio")).toBeVisible();
  await page.getByTestId("timeline-scene-1").click();
  await page.getByTestId("scene-title-input").fill("E2E Edited Scene 1");
  await page.getByTestId("scene-narration-input").fill("E2E updated narration text.");
  await page.getByTestId("scene-asset-preset-select").selectOption("unsplash-arch-002");
  await page.getByTestId("studio-voice-profile-select").selectOption("neural-en-warm");
  await page.getByTestId("studio-brand-name-input").fill("E2E Studio Brand");
  await page.getByTestId("studio-subtitles-vtt-input").fill(
    "WEBVTT\n\n00:00:00.000 --> 00:00:20.000\nE2E edited subtitle line"
  );
  await page.getByTestId("studio-save-btn").click();
  await expect(page.getByTestId("studio-autosave-status")).toHaveText("Saved");

  await page.getByTestId("video-export-btn").click();
  await expect(page.getByTestId("video-export-receipt")).toContainText(".mp4");
  await expect(page.getByTestId("video-download-btn")).toBeVisible();
});
