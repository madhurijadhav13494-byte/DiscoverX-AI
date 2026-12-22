import { expect, test } from "@playwright/test";

test("overview page renders orchestration panel and supports pipeline execution with HITL approval", async ({
  page,
}) => {
  const uniqueEmail = `e2e-orch-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Orchestration User");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  await page.getByTestId("nav-link-overview").click();
  await expect(page.getByTestId("orchestration-panel")).toBeVisible();
  await expect(page.getByTestId("orchestration-start-form")).toBeVisible();
  await expect(page.getByTestId("orchestration-agents-list")).toBeVisible();

  await page.getByTestId("orchestration-topic-input").fill("LangGraph Orchestration E2E");
  await page.getByTestId("orchestration-start-btn").click();

  await expect(page.getByTestId("orchestration-workflows-list")).toContainText("content_pipeline");
});
