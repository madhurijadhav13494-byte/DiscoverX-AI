import { expect, test } from "@playwright/test";

test("integrations page renders source registry panel and supports creating a source", async ({
  page,
}) => {
  const uniqueEmail = `e2e-src-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  // Register, verify, and login via /settings so localStorage has a real JWT
  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Source Admin");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  // Navigate to /integrations and register a source
  await page.goto("/integrations");
  await expect(page.getByTestId("source-registry-panel")).toBeVisible();

  const createForm = page.getByTestId("create-source-form");
  await createForm.getByPlaceholder("Source name").fill("E2E RSS Source");
  await createForm.getByPlaceholder("https://example.com/feed.xml").fill("https://example.com/rss.xml");
  await createForm.getByRole("button", { name: "Add Source" }).click();

  await expect(page.getByTestId("sources-list")).toContainText("E2E RSS Source");

  // View Health & History for the created source
  await page.getByRole("button", { name: "Health & History" }).first().click();
  await expect(page.getByTestId("source-health-panel")).toBeVisible();

  // Navigate to /discover and verify Discovery Events panel renders
  await page.goto("/discover");
  await expect(page.getByTestId("discovery-events-panel")).toBeVisible();
});
