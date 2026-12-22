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
  await expect(page.getByTestId("ops-card-database-backups")).toContainText(
    "Database Backups & Retention",
  );
});

test("admin dashboard supports users, workspaces, subscriptions, pipelines, costs, and audit logs", async ({
  page,
}) => {
  const uniqueEmail = `e2e-admin-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  // Register, verify, and login via /settings
  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Platform Admin");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  // Navigate to Admin via sidebar menu link
  await page.getByTestId("nav-link-admin").click();
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByTestId("admin-dashboard-panel")).toBeVisible();

  // Activate platform admin privileges in dev/test
  await page.getByTestId("admin-bootstrap-btn").click();
  await expect(page.getByTestId("admin-overview-cards")).toBeVisible();

  // Story 13.1: Users, workspaces & subscriptions
  await expect(page.getByTestId("admin-users-section")).toContainText(uniqueEmail);
  await expect(page.getByTestId("admin-workspaces-section")).toBeVisible();

  // Story 13.2: Sources, connector health, ingestion history & jobs
  await page.getByTestId("admin-tab-pipelines").click();
  await expect(page.getByTestId("admin-sources-section")).toBeVisible();
  await expect(page.getByTestId("admin-ingestion-section")).toBeVisible();
  await expect(page.getByTestId("admin-jobs-section")).toBeVisible();

  // Story 13.3: AI costs, integrations, error logs & audit logs
  await page.getByTestId("admin-tab-observability").click();
  await expect(page.getByTestId("admin-costs-section")).toBeVisible();
  await expect(page.getByTestId("admin-integrations-section")).toBeVisible();
  await expect(page.getByTestId("admin-errors-section")).toBeVisible();
  await expect(page.getByTestId("admin-audit-logs-section")).toContainText("admin.bootstrap");
});
