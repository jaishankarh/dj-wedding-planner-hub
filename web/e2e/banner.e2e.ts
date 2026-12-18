import { expect, test } from "@playwright/test";

// The banner follows the runtime config (/config.json), so each case serves its own.
async function withEnvironment(page: import("@playwright/test").Page, environment: string) {
  await page.route("**/config.json", (route) =>
    route.fulfill({ json: { environment, release: "e2e", apiBase: "/api" } }),
  );
}

test("staging config shows the TEST banner on the sign-in and status pages, within 390 px", async ({ page }) => {
  await withEnvironment(page, "staging");
  for (const path of ["/sign-in", "/status"]) {
    await page.goto(path);
    const banner = page.getByRole("note", { name: "Environment" });
    await expect(banner).toContainText("TEST");
    const box = (await banner.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(390);
  }
});

test("production config shows no banner and no marker", async ({ page }) => {
  await withEnvironment(page, "production");
  await page.goto("/sign-in");
  await expect(page.getByLabel("Your email")).toBeVisible();
  await expect(page.getByRole("note", { name: "Environment" })).toHaveCount(0);
});

test("the dev stack shows the small DEV marker", async ({ page }) => {
  await page.goto("/sign-in");
  await expect(page.getByRole("note", { name: "Environment" })).toHaveText("DEV");
});
