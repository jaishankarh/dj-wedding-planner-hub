import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";
import { routes } from "./routes";

// Run by scripts/dev/screenshots.sh (project "screenshots" in playwright.config.ts).
const ANDROID_PHONE =
  "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36";
const outDir = resolve(process.env.SCREENSHOT_DIR ?? "screenshots");
const wanted = process.env.ROUTES ? process.env.ROUTES.split(",").map((r) => r.trim()) : Object.keys(routes);

for (const name of wanted) {
  test(`screenshot: ${name}`, async ({ page, browser }) => {
    const route = routes[name];
    expect(route, `unknown route name "${name}"; add it to web/e2e/routes.ts`).toBeDefined();
    const { path, signedIn, otherDevices = 0, environment, click = [] } = typeof route === "string" ? { path: route, signedIn: false, otherDevices: 0, environment: undefined, click: [] } : route;
    mkdirSync(outDir, { recursive: true });
    for (let n = 0; n < otherDevices; n++) {
      const phone = await browser.newContext({ userAgent: ANDROID_PHONE });
      await signIn(await phone.newPage());
      await phone.close();
    }
    if (signedIn) await signIn(page);
    if (environment)
      await page.route("**/config.json", (r) => r.fulfill({ json: { environment, release: "screenshot", apiBase: "/api" } }));
    await page.goto(path);
    for (const text of click) await page.getByRole("button", { name: text }).or(page.getByRole("tab", { name: text })).first().click();
    await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => undefined); // the dev server keeps a socket open
    await page.screenshot({ path: `${outDir}/${name}.png`, fullPage: true });
  });
}
