import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { openRoute } from "./helpers";
import { routes } from "./routes";

// Run by scripts/dev/screenshots.sh (project "screenshots" in playwright.config.ts).
const outDir = resolve(process.env.SCREENSHOT_DIR ?? "screenshots");
// Set by `scripts/dev/screenshots.sh --base-url`: a deployed stack has no dev outbox to sign in
// with, and must be shown as it is, so only signed-out routes without a faked config are taken.
const remote = !!process.env.SCREENSHOT_BASE_URL;
const wanted = process.env.ROUTES ? process.env.ROUTES.split(",").map((r) => r.trim()) : Object.keys(routes);

for (const name of wanted) {
  test(`screenshot: ${name}`, async ({ page, browser }) => {
    const route = routes[name];
    expect(route, `unknown route name "${name}"; add it to web/e2e/routes.ts`).toBeDefined();
    test.skip(remote && typeof route !== "string" && (!!route.signedIn || (route.otherDevices ?? 0) > 0 || !!route.environment || !!route.link), `"${name}" needs the dev stack (signs in, fakes config.json or issues a link)`);
    mkdirSync(outDir, { recursive: true });
    await openRoute(page, browser, route);
    await page.screenshot({ path: `${outDir}/${name}.png`, fullPage: true });
  });
}
