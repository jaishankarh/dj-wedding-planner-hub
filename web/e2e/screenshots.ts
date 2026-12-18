import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";
import { routes } from "./routes";

// Run by scripts/dev/screenshots.sh (project "screenshots" in playwright.config.ts).
const outDir = resolve(process.env.SCREENSHOT_DIR ?? "screenshots");
const wanted = process.env.ROUTES ? process.env.ROUTES.split(",").map((r) => r.trim()) : Object.keys(routes);

for (const name of wanted) {
  test(`screenshot: ${name}`, async ({ page }) => {
    const route = routes[name];
    expect(route, `unknown route name "${name}"; add it to web/e2e/routes.ts`).toBeDefined();
    const { path, signedIn } = typeof route === "string" ? { path: route, signedIn: false } : route;
    mkdirSync(outDir, { recursive: true });
    if (signedIn) await signIn(page);
    await page.goto(path);
    await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => undefined); // the dev server keeps a socket open
    await page.screenshot({ path: `${outDir}/${name}.png`, fullPage: true });
  });
}
