import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { signIn, signInAsSeed } from "./helpers";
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
    const { path, signedIn, as, otherDevices = 0, environment, click = [], select = [], fillFirst = [], fill = [], thenClick = [] } = typeof route === "string" ? { path: route, signedIn: false, as: undefined, otherDevices: 0, environment: undefined, click: [], select: [], fillFirst: [], fill: [], thenClick: [] } : route;    test.skip(remote && (!!signedIn || otherDevices > 0 || !!environment), `"${name}" needs the dev stack (signs in or fakes config.json)`);
    mkdirSync(outDir, { recursive: true });
    for (let n = 0; n < otherDevices; n++) {
      const phone = await browser.newContext({ userAgent: ANDROID_PHONE });
      await signIn(await phone.newPage());
      await phone.close();
    }
    if (signedIn) await (as ? signInAsSeed(page, as) : signIn(page));
    if (environment)
      await page.route("**/config.json", (r) => r.fulfill({ json: { environment, release: "0123456789abcdef0123456789abcdef01234567", apiBase: "/api" } }));
    await page.goto(path);
    for (const [field, text] of fillFirst) await page.getByLabel(field).first().fill(text);
    for (const text of click) await page.getByRole("button", { name: text }).or(page.getByRole("tab", { name: text })).first().click();
    for (const [field, value] of select) await page.getByLabel(field).first().selectOption(value);
    for (const [label, value] of fill) await page.getByLabel(label, { exact: true }).fill(value);
    for (const text of thenClick) await page.getByRole("button", { name: text, exact: true }).first().click();
    await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => undefined); // the dev server keeps a socket open
    await page.screenshot({ path: `${outDir}/${name}.png`, fullPage: true });
  });
}
