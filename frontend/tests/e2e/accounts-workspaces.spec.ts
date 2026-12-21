import { expect, test } from "@playwright/test";

test("settings page supports register, verify email, login, profile/preferences, workspace, and logout", async ({
  page,
}) => {
  const uniqueEmail = `e2e-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  await page.goto("/settings");
  await expect(page.getByTestId("account-workspace-panel")).toBeVisible();

  // 1. Register
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("E2E Creator");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  // Auto-switches to verify tab with pre-filled dev token
  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  // Switches to login tab
  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();

  // 2. Authenticated account view
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();
  await expect(page.getByTestId("signed-in-email")).toContainText(uniqueEmail);

  // 3. Update profile
  const profileForm = page.getByTestId("profile-form");
  await profileForm.getByLabel("Bio").fill("Creator strategist");
  await profileForm.getByRole("button", { name: "Save Profile" }).click();
  await expect(page.getByTestId("settings-status-banner")).toContainText("Profile updated");

  // 4. Create workspace
  const createWsForm = page.getByTestId("create-workspace-form");
  await createWsForm.getByPlaceholder("New workspace name").fill("E2E Team Studio");
  await createWsForm.getByRole("button", { name: "Create Workspace" }).click();
  await expect(page.getByTestId("settings-status-banner")).toContainText("E2E Team Studio");

  // 5. Subscription-aware feature access: locked on free, unlocked on pro
  await expect(page.getByTestId("subscription-section")).toBeVisible();
  await page.getByTestId("feature-access-check-button").click();
  await expect(page.getByTestId("feature-access-status")).toContainText("Locked");

  const subForm = page.getByTestId("subscription-form");
  await subForm.getByLabel("Subscription Plan").selectOption("pro");
  await subForm.getByRole("button", { name: "Update Subscription" }).click();
  await expect(page.getByTestId("settings-status-banner")).toContainText("pro (active)");

  await page.getByTestId("feature-access-check-button").click();
  await expect(page.getByTestId("feature-access-status")).toContainText("Unlocked");

  // 6. Data export & secure account deletion
  await page.getByTestId("export-data-button").click();
  await expect(page.getByTestId("exported-data-preview")).toContainText(uniqueEmail);

  await page.getByTestId("request-delete-account-button").click();
  await expect(page.getByTestId("confirm-delete-account-form")).toBeVisible();
  await expect(page.getByTestId("delete-export-offer")).toBeVisible();

  await page
    .getByTestId("confirm-delete-account-form")
    .getByPlaceholder("DELETE")
    .fill("DELETE");
  await page.getByTestId("confirm-delete-account-button").click();

  await expect(page.getByTestId("auth-portal")).toBeVisible();
  await expect(page.getByTestId("settings-status-banner")).toContainText("Account deleted");
});
