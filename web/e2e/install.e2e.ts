import { readFileSync, writeFileSync } from "node:fs";
import type { BrowserContext, Page } from "@playwright/test";
import { expect, test } from "./fixtures";
import { signIn } from "./helpers";

// The Installable Web App (Spec 8.2, #259) on the production build under the strict CSP (#152):
// the manifest, the service worker, the shell opening with no signal, no API answer in any cache,
// and a new version that waits for Update. fixtures.ts fails any test that sees a CSP violation.
// Every other e2e file blocks service workers (playwright.config.ts); this one lets them run.
test.use({ serviceWorkers: "allow" });

/** Waits for the service worker; a first install never takes over the open page ("prompt"), so it reloads once. */
async function controlled(page: Page) {
  await page.evaluate(async () => void (await navigator.serviceWorker.ready));
  if (await page.evaluate(() => navigator.serviceWorker.controller === null)) await page.reload();
  expect(await page.evaluate(() => navigator.serviceWorker.controller !== null)).toBe(true);
}

async function offline(context: BrowserContext, page: Page, path: string) {
  await context.setOffline(true);
  await page.goto(path);
}

test("the manifest names the app, opens standalone at / and has its icons", async ({ page, request }) => {
  await page.goto("/status");
  const href = await page.locator('link[rel="manifest"]').getAttribute("href");
  expect(href).toBe("/manifest.webmanifest");
  const response = await request.get(href!);
  expect(response.headers()["content-type"]).toContain("application/manifest+json");
  const manifest = await response.json();
  expect(manifest).toMatchObject({ name: "DJ Wedding", short_name: "DJ Wedding", start_url: "/", scope: "/", display: "standalone" });
  expect(manifest.theme_color).toMatch(/^#[0-9a-f]{6}$/i);
  const sizes = manifest.icons.map((i: { sizes: string; purpose?: string }) => `${i.sizes} ${i.purpose ?? "any"}`);
  expect(sizes).toEqual(expect.arrayContaining(["192x192 any", "512x512 any", "512x512 maskable"]));
  for (const icon of manifest.icons) {
    const png = await request.get(icon.src);
    expect(png.ok(), icon.src).toBe(true);
    expect(png.headers()["content-type"]).toBe("image/png");
  }
  await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveAttribute("href", "/icons/apple-touch-icon.png");
});

test("signed out: the service worker installs and /status opens with no signal", async ({ page, context }) => {
  await page.goto("/status");
  await controlled(page);
  await expect(page.getByTestId("environment")).not.toHaveText("…");

  await offline(context, page, "/status");
  await expect(page.getByRole("heading", { name: "Wedding Planner Hub" })).toBeVisible();
  await expect(page.getByTestId("environment")).toHaveText("dev"); // /config.json is kept for offline (not API data)
  await expect(page.getByTestId("api-health")).toContainText("no response");
});

test("signed in: home and This phone open with no signal, and no API answer is in any cache", async ({ page, context }) => {
  await signIn(page);
  await controlled(page);
  await expect(page.getByTestId("me-name")).not.toHaveText("…");

  await offline(context, page, "/");
  await expect(page.getByRole("heading", { name: "Wedding Planner Hub" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("home-offline.png"), fullPage: true });

  await page.goto("/this-phone"); // never opened before: the cached shell answers the navigation
  await expect(page.getByRole("heading", { name: "This phone" })).toBeVisible();
  await expect(page.getByTestId("offline-ready")).toHaveText("Yes");
  await expect(page.getByTestId("opened-in")).toHaveText("Browser");
  await page.screenshot({ path: test.info().outputPath("this-phone-offline.png") });

  const cached = await page.evaluate(async () => {
    const urls: string[] = [];
    for (const name of await caches.keys()) for (const req of await (await caches.open(name)).keys()) urls.push(new URL(req.url).pathname);
    return urls;
  });
  expect(cached).toContain("/index.html");
  expect(cached.filter((u) => u.startsWith("/api"))).toEqual([]);
  expect(cached.filter((u) => u.startsWith("/docs"))).toEqual([]);
});

test("a new version shows the Update banner and reloads only when Update is tapped", async ({ page }) => {
  await signIn(page);
  await controlled(page);

  // The next build: the served sw.js with one byte of the shell's revision changed (same length,
  // so the preview server serves it whole); the browser installs it and it waits.
  const sw = new URL("../dist/sw.js", import.meta.url);
  const built = readFileSync(sw, "utf8");
  const next = built.replace(/(url:"index\.html",revision:"[0-9a-f]*)([0-9a-f])"/, (_m, head: string, last: string) => `${head}${last === "0" ? "1" : "0"}"`);
  expect(next).not.toBe(built);
  writeFileSync(sw, next);
  try {
    await page.evaluate(() => ((window as unknown as { __stillHere: boolean }).__stillHere = true));
    await page.evaluate(async () => (await navigator.serviceWorker.getRegistration())!.update());
  } finally {
    writeFileSync(sw, built);
  }

  const banner = page.getByRole("status").filter({ hasText: "A new version of the app is ready." });
  await expect(banner).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("update-banner.png") });
  await page.waitForTimeout(1000);
  expect(await page.evaluate(() => (window as unknown as { __stillHere?: boolean }).__stillHere)).toBe(true); // no reload by itself

  await Promise.all([page.waitForEvent("load"), banner.getByRole("button", { name: "Update" }).click()]);
  expect(await page.evaluate(() => (window as unknown as { __stillHere?: boolean }).__stillHere)).toBeUndefined();
  await expect(page.getByRole("heading", { name: "Wedding Planner Hub" })).toBeVisible();
});
