import { expect, test } from "@playwright/test";

test("billing screen supports plan checkout, upgrade, usage visibility, and invoices", async ({
  page,
}) => {
  const uniqueEmail = `e2e-billing-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  // Register, verify, and login via /settings
  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Billing Reviewer");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  // Navigate to Billing via sidebar menu link
  await page.getByTestId("nav-link-billing").click();
  await expect(page).toHaveURL(/\/billing$/);
  await expect(page.getByTestId("billing-panel")).toBeVisible();
  await expect(page.getByTestId("billing-plan-card-free")).toBeVisible();
  await expect(page.getByTestId("billing-plan-card-creator")).toBeVisible();
  await expect(page.getByTestId("billing-plan-card-pro")).toBeVisible();
  await expect(page.getByTestId("billing-plan-card-agency")).toBeVisible();

  // Switch to Annual and checkout Creator
  await page.getByTestId("billing-interval-annual").click();
  await page.getByTestId("billing-select-plan-creator").click();
  await expect(page.getByTestId("billing-current-plan")).toContainText("Creator (annual)");
  await expect(page.getByTestId("billing-invoices-section")).toContainText("creator (annual)");

  // Upgrade to Pro
  await page.getByTestId("billing-select-plan-pro").click();
  await expect(page.getByTestId("billing-current-plan")).toContainText("Pro (annual)");

  // Run a paid AI script generation operation and verify usage appears on /billing
  await page.evaluate(async () => {
    const token = window.localStorage.getItem("discoverx_access_token");
    if (!token) throw new Error("Missing auth token");
    const headers = {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    };
    const projRes = await fetch("/api/v1/content/projects", {
      method: "POST",
      headers,
      body: JSON.stringify({
        title: "E2E Billing Usage Project",
        topic: "Creator Billing Analytics",
        audience: "creators",
        language: "en",
        tone: "educational",
        video_format: "short",
        duration_seconds: 60,
        platform: "youtube",
        content_category: "tech",
      }),
    });
    const proj = (await projRes.json()) as { id: string };
    await fetch(`/api/v1/content/projects/${proj.id}/scripts`, {
      method: "POST",
      headers,
      body: JSON.stringify({ topic: "Creator Billing Analytics" }),
    });
  });

  await page.reload();
  await expect(page.getByTestId("billing-usage-section")).toContainText("script_generation");
});
