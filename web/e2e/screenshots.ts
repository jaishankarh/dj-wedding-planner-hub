import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { issueLink, signIn } from "./helpers";
import { routes } from "./routes";

// Run by scripts/dev/screenshots.sh (project "screenshots" in playwright.config.ts).
const ANDROID_PHONE =
  "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36";
const outDir = resolve(process.env.SCREENSHOT_DIR ?? "screenshots");
// Set by `scripts/dev/screenshots.sh --base-url`: a deployed stack has no dev outbox to sign in
// with, and must be shown as it is, so only signed-out routes without a faked config are taken.
const remote = !!process.env.SCREENSHOT_BASE_URL;
const wanted = process.env.ROUTES ? process.env.ROUTES.split(",").map((r) => r.trim()) : Object.keys(routes);

for (const name of wanted) {
  test(`screenshot: ${name}`, async ({ page, browser }) => {
    const route = routes[name];
    expect(route, `unknown route name "${name}"; add it to web/e2e/routes.ts`).toBeDefined();
    const { path, signedIn, otherDevices = 0, environment, click = [], link, fail = false } = typeof route === "string" ? { path: route, signedIn: false, otherDevices: 0, environment: undefined, click: [], link: undefined, fail: false } : route;
    test.skip(remote && (!!signedIn || otherDevices > 0 || !!environment || !!link), `"${name}" needs the dev stack (signs in, fakes config.json or issues a link)`);
    mkdirSync(outDir, { recursive: true });
    for (let n = 0; n < otherDevices; n++) {
      const phone = await browser.newContext({ userAgent: ANDROID_PHONE });
      await signIn(await phone.newPage());
      await phone.close();
    }
    if (signedIn) await signIn(page);
    if (environment)
      await page.route("**/config.json", (r) => r.fulfill({ json: { environment, release: "screenshot", apiBase: "/api" } }));
    await page.goto(link ? `${path}#${issueLink(link.household, link.guest)}` : path);
    for (const text of click) await page.getByRole("button", { name: text }).or(page.getByRole("tab", { name: text })).first().click();
    await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => undefined); // the dev server keeps a socket open
    if (fail) {
      await page.evaluate(() => setTimeout(() => { throw new Error("screenshot"); }));
      await expect(page.getByTestId("reference")).toBeVisible();
    }
    await page.screenshot({ path: `${outDir}/${name}.png`, fullPage: true });
  });
}
