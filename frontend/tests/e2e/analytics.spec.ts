import { expect, test } from "@playwright/test";

test("analytics screen shows no fake data when empty, collects real metrics, distinguishes zero vs unavailable, and updates on time range", async ({
  page,
}) => {
  const uniqueEmail = `e2e-analytics-${Date.now()}-${Math.floor(Math.random() * 10000)}@discoverx.ai`;
  const password = "E2ePassword123!";

  // Register, verify, and login via /settings
  await page.goto("/settings");
  await page.getByTestId("auth-tab-register").click();
  const registerForm = page.getByTestId("register-form");
  await registerForm.getByLabel("Full Name").fill("Analytics Reviewer");
  await registerForm.getByLabel("Email").fill(uniqueEmail);
  await registerForm.getByLabel(/Password/i).fill(password);
  await registerForm.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByTestId("verify-form")).toBeVisible();
  await page.getByTestId("verify-form").getByRole("button", { name: "Verify Email" }).click();

  await expect(page.getByTestId("login-form")).toBeVisible();
  await page.getByTestId("login-form").getByLabel("Password").fill(password);
  await page.getByTestId("login-form").getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("authenticated-account-view")).toBeVisible();

  // Navigate to Analytics via sidebar menu link
  await page.getByTestId("nav-link-analytics").click();
  await expect(page).toHaveURL(/\/analytics$/);
  await expect(page.getByTestId("analytics-dashboard")).toBeVisible();
  await expect(page.getByTestId("analytics-empty-state")).toBeVisible();

  // Seed a published YouTube post + Instagram post and collect real metrics with 0 vs unavailable
  await page.evaluate(async () => {
    const token = window.localStorage.getItem("discoverx_access_token");
    if (!token) throw new Error("Missing auth token");
    const headers = {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    };

    const meRes = await fetch("/api/v1/identity/me", { headers });
    const me = (await meRes.json()) as { default_workspace_id: string };
    const wsId = me.default_workspace_id;

    await fetch(`/api/v1/identity/workspaces/${wsId}/subscription`, {
      method: "PATCH",
      headers,
      body: JSON.stringify({ plan: "pro", status: "active" }),
    });

    const createPublished = async (platform: string, handle: string, topic: string) => {
      const proj = await (
        await fetch("/api/v1/content/projects", {
          method: "POST",
          headers,
          body: JSON.stringify({
            title: `Analytics ${topic}`,
            topic,
            audience: "creators",
            language: "en",
            tone: "engaging",
            video_format: "explainer",
            duration_seconds: 60,
            platform,
            content_category: "tech_review",
          }),
        })
      ).json();
      const script = await (
        await fetch(`/api/v1/content/projects/${proj.id}/scripts`, {
          method: "POST",
          headers,
          body: JSON.stringify({}),
        })
      ).json();
      const videoRes = await fetch("/api/v1/videos/generate", {
        method: "POST",
        headers,
        body: JSON.stringify({
          script_id: script.id,
          aspect_ratios: ["9:16", "16:9"],
        }),
      });
      if (!videoRes.ok) {
        throw new Error(`Video generate failed: ${videoRes.status}`);
      }
      const video = await videoRes.json();
      let videoStatus = video.status;
      for (let attempt = 0; attempt < 40 && videoStatus !== "completed"; attempt += 1) {
        if (videoStatus === "failed") {
          throw new Error(`Video job ${video.id} failed`);
        }
        await new Promise((resolve) => setTimeout(resolve, 250));
        const statusRes = await fetch(`/api/v1/videos/${video.id}/status`, { headers });
        if (statusRes.ok) {
          const statusJson = (await statusRes.json()) as { status: string };
          videoStatus = statusJson.status;
        }
      }
      if (videoStatus !== "completed") {
        throw new Error(`Video job ${video.id} did not complete in time (status=${videoStatus})`);
      }
      const acc = await (
        await fetch("/api/v1/social/accounts/connect", {
          method: "POST",
          headers,
          body: JSON.stringify({
            platform,
            account_handle: handle,
            display_name: `${platform} Analytics`,
            access_token: `e2e-token-${platform}`,
            refresh_token: `e2e-refresh-${platform}`,
          }),
        })
      ).json();
      const post = await (
        await fetch("/api/v1/posts/schedule", {
          method: "POST",
          headers,
          body: JSON.stringify({ video_job_id: video.id, social_account_id: acc.id }),
        })
      ).json();
      await fetch(`/api/v1/posts/${post.id}/publish`, {
        method: "POST",
        headers,
        body: JSON.stringify({ approved: true, publish_immediately: true }),
      });
      return post.id as string;
    };

    const ytPostId = await createPublished("youtube", "@e2e_yt_analytics", "AI Trends");
    const igPostId = await createPublished("instagram", "@e2e_ig_analytics", "Quick Hooks");

    const now = new Date();
    const tenDaysAgo = new Date(now.getTime() - 10 * 24 * 60 * 60 * 1000).toISOString();
    const oneDayAgo = new Date(now.getTime() - 1 * 24 * 60 * 60 * 1000).toISOString();

    await fetch("/api/v1/analytics/collect", {
      method: "POST",
      headers,
      body: JSON.stringify({
        entries: [
          {
            social_post_id: ytPostId,
            collected_at: tenDaysAgo,
            views: 300,
            likes: 15,
            comments: 3,
            shares: 1,
            watch_time_seconds: 900,
          },
          {
            social_post_id: ytPostId,
            collected_at: oneDayAgo,
            views: 900,
            likes: 60,
            comments: 10,
            shares: 5,
            watch_time_seconds: 2700,
          },
          {
            social_post_id: igPostId,
            collected_at: oneDayAgo,
            views: 0,
            likes: 0,
            comments: 0,
            shares: 0,
            watch_time_seconds: null,
          },
        ],
      }),
    });
  });

  await page.reload();
  await expect(page.getByTestId("analytics-overview-cards")).toBeVisible();
  await expect(page.getByTestId("overview-views")).toHaveText("900");
  await expect(page.getByTestId("analytics-platforms-section")).toBeVisible();
  await expect(page.getByTestId("platform-row-youtube")).toBeVisible();
  await expect(page.getByTestId("platform-row-instagram")).toContainText("Views: 0");
  await expect(page.getByTestId("platform-watch-time-instagram")).toContainText("Unavailable");
  await expect(page.getByTestId("analytics-topics-section")).toBeVisible();
  await expect(page.getByTestId("analytics-content-section")).toBeVisible();
  await expect(page.getByTestId("analytics-trends-section")).toBeVisible();
  await expect(page.getByTestId("analytics-recommendations-section")).toBeVisible();

  // Switch time range to 7d and verify historical comparison updates
  await page.getByTestId("analytics-range-7d").click();
  await expect(page.getByTestId("overview-views-delta")).toContainText("+600 (+200%)");

  // Switch time range to all and verify no prior period comparison
  await page.getByTestId("analytics-range-all").click();
  await expect(page.getByTestId("overview-views-delta")).toContainText("No prior period data");
});
