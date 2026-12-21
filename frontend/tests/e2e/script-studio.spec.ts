import { expect, test } from "@playwright/test";

test("scripts page is reachable from sidebar and supports generating, editing, and translating scripts", async ({
  page,
}) => {
  const uniqueEmail = `e2e-scr-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  // Register, verify, and login via /settings so localStorage has a real JWT
  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Script Creator");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  // Navigate to /scripts via sidebar menu
  await page.getByTestId("nav-link-scripts").click();
  await expect(page.getByTestId("script-studio-panel")).toBeVisible();
  await expect(page.getByTestId("script-generate-form")).toBeVisible();

  // Generate a script
  await page.getByTestId("script-topic-input").fill("Agentic Runtime 4.0");
  await page.getByTestId("script-generate-btn").click();
  await expect(page.getByTestId("script-editor-view")).toBeVisible();
  await expect(page.getByTestId("script-versions-list")).toContainText("Version History (1)");

  // Edit hook and save version 2
  await page.getByTestId("script-hook-input").fill("Updated hook for Agentic Runtime 4.0");
  await page.getByTestId("script-save-btn").click();
  await expect(page.getByTestId("script-versions-list")).toContainText("Version History (2)");

  // Translate to Spanish
  await page.getByTestId("script-translate-language-select").selectOption("es");
  await page.getByTestId("script-translate-btn").click();
  await expect(page.getByTestId("script-editor-view")).toContainText("[Español]");
});
