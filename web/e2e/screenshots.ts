import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { routes } from "./routes";

// Run by scripts/dev/screenshots.sh (project "screenshots" in playwright.config.ts).
const outDir = resolve(process.env.SCREENSHOT_DIR ?? "screenshots");
const wanted = process.env.ROUTES ? process.env.ROUTES.split(",").map((r) => r.trim()) : Object.keys(routes);

for (const name of wanted) {
  test(`screenshot: ${name}`, async ({ page }) => {
    const path = routes[name];
    expect(path, `unknown route name "${name}"; add it to web/e2e/routes.ts`).toBeDefined();
    mkdirSync(outDir, { recursive: true });
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: `${outDir}/${name}.png`, fullPage: true });
  });
}
