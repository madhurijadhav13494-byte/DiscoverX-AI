import { expect, test } from "@playwright/test";

test("discover page supports sorting, filtering, and navigation from sidebar", async ({ page }) => {
  const uniqueEmail = `e2e-disc-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  // Register, verify, and login via /settings so localStorage has a real JWT
  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Discover User");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  // Navigate to /discover via sidebar menu
  await page.getByTestId("nav-link-discover").click();
  await expect(page.getByTestId("discovery-events-panel")).toBeVisible();
  await expect(page.getByTestId("discover-filters")).toBeVisible();
  await expect(page.getByTestId("discover-sort-latest")).toBeVisible();
  await expect(page.getByTestId("discover-sort-trending")).toBeVisible();
  await expect(page.getByTestId("discover-sort-important")).toBeVisible();
  await expect(page.getByTestId("discover-sort-recommended")).toBeVisible();
  await expect(page.getByTestId("discover-search-input")).toBeVisible();
  await expect(page.getByTestId("filter-saved-only")).toBeVisible();

  await page.getByTestId("discover-search-input").fill("Agentic");
  await page.getByTestId("discover-search-btn").click();
  await expect(page.getByTestId("discover-search-clear")).toBeVisible();
  await page.getByTestId("discover-search-clear").click();

  await page.getByTestId("filter-category").selectOption("Agentic AI");
  await page.getByTestId("discover-sort-trending").click();
  await page.getByTestId("discover-sort-important").click();
  await page.getByTestId("discover-sort-recommended").click();

  await page.getByTestId("follow-topic-input").fill("Agentic AI");
  await page.getByTestId("follow-topic-btn").click();
  await expect(page.getByRole("button", { name: "Agentic AI ×" })).toBeVisible();
  await page.getByTestId("filter-followed-only").check();
  await page.getByTestId("filter-saved-only").check();
  await page.getByRole("button", { name: "Agentic AI ×" }).click();
});
