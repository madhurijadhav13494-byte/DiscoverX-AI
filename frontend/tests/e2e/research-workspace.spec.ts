import { expect, test } from "@playwright/test";

test("research page is reachable from sidebar and renders research workspace controls", async ({
  page,
}) => {
  const uniqueEmail = `e2e-res-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  // Register, verify, and login via /settings so localStorage has a real JWT
  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Research User");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  // Navigate to /research via sidebar menu
  await page.getByTestId("nav-link-research").click();
  await expect(page.getByTestId("research-workspace-panel")).toBeVisible();
  await expect(page.getByTestId("research-studio-three-column")).toBeVisible();
  await expect(page.getByTestId("research-studio-col-jobs")).toBeVisible();
  await expect(page.getByTestId("research-studio-col-report")).toBeVisible();
  await expect(page.getByTestId("research-studio-col-citations")).toBeVisible();
  await expect(page.getByTestId("research-start-form")).toBeVisible();
  await expect(page.getByTestId("research-discovery-select")).toBeVisible();
  await expect(page.getByTestId("research-model-select")).toBeVisible();
  await expect(page.getByTestId("research-focus-input")).toBeVisible();
  await expect(page.getByTestId("research-start-btn")).toBeVisible();
  await expect(page.getByTestId("research-jobs-list")).toBeVisible();
});
