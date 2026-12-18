import { expect, test } from "@playwright/test";

// Runs against the dev stack (scripts/dev/run.sh, started by playwright.config.ts)
// with RELEASE set to E2E_RELEASE, so the Release shown must come from /config.json.
// The status page lives at /status; the site root is the signed-in home (#87).
test("the shell shows the environment and Release from /config.json and the API health", async ({ page }) => {
  const config = await (await page.request.get("/config.json")).json();
  expect(config).toEqual({ environment: "dev", release: process.env.E2E_RELEASE, apiBase: "/api" });

  await page.goto("/status");

  await expect(page.getByRole("heading", { name: "Wedding Planner Hub" })).toBeVisible();
  await expect(page.getByTestId("environment")).toHaveText("dev");
  await expect(page.getByTestId("release")).toHaveText(config.release);
  await expect(page.getByTestId("api-health")).toContainText("OK");
});

test("the API is reached under /api on the web app's own origin", async ({ page, baseURL }) => {
  const health = await page.request.get(`${baseURL}/api/health`);
  expect(health.status()).toBe(200);
  expect(await health.json()).toMatchObject({ environment: "dev", release: process.env.E2E_RELEASE, database: "ok" });
});
