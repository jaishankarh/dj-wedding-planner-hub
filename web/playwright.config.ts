import { existsSync } from "node:fs";
import { chromium, defineConfig, devices } from "@playwright/test";

// Phone first: every test and screenshot runs at 390 px wide.
const phone = { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true };

// Use Playwright's own Chromium when installed (scripts/dev/setup.sh); otherwise
// a Chrome/Chromium already on the machine, or PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH.
function chromiumPath(): string | undefined {
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH) return process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH;
  if (existsSync(chromium.executablePath())) return undefined;
  return ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find((p) => existsSync(p));
}

// End-to-end tests start their own dev stack on separate ports with a known
// Release; screenshots reuse a running `scripts/dev/run.sh` (port 5173) or start one.
// (Workers re-read this file without the CLI arguments, so the choice is kept in the env.)
if (process.argv.includes("--project=screenshots")) process.env.WEDDING_SCREENSHOTS = "1";
const isScreenshots = process.env.WEDDING_SCREENSHOTS === "1";
const webPort = Number(isScreenshots ? (process.env.WEB_PORT ?? 5173) : (process.env.E2E_WEB_PORT ?? 5179));
const apiPort = Number(isScreenshots ? (process.env.API_PORT ?? 8000) : (process.env.E2E_API_PORT ?? 8079));
process.env.E2E_RELEASE ??= "e2e-release";
// `scripts/dev/screenshots.sh --base-url <url>` photographs a deployed stack (e.g. staging) instead.
const remoteBaseURL = isScreenshots ? process.env.SCREENSHOT_BASE_URL : undefined;
const rateLimits = { CODE_REQUESTS_PER_ADDRESS: "1000", CODE_REQUESTS_PER_CLIENT: "1000", HELP_NUMBER_READS_PER_MINUTE: "1000" };

export default defineConfig({
  testDir: "e2e",
  workers: 1, // every test signs in as the same seeded person; a new code replaces the last, so parallel workers race
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    ...phone,
    baseURL: remoteBaseURL ?? `http://127.0.0.1:${webPort}`,
    launchOptions: { executablePath: chromiumPath() },
    // Service workers only in install.e2e.ts (#259): elsewhere they would answer navigations and
    // hide requests from page.route. Screenshots of the Update banner allow them too.
    serviceWorkers: "block",
  },
  projects: [
    { name: "e2e", testMatch: /.*\.e2e\.ts/ },
    { name: "screenshots", testMatch: /screenshots\.ts/ },
  ],
  webServer: remoteBaseURL ? undefined : {
    command: "../scripts/dev/run.sh",
    url: `http://127.0.0.1:${webPort}/config.json`,
    reuseExistingServer: isScreenshots,
    timeout: 240_000, // the preview builds the web app first
    stdout: "pipe",
    // The tests sign in many times an hour, so the dev stack's code rate limits are raised.
    env: isScreenshots
      ? { WEB_PORT: String(webPort), API_PORT: String(apiPort), ...rateLimits }
      : { WEB_PORT: String(webPort), API_PORT: String(apiPort), RELEASE: process.env.E2E_RELEASE, WEB_MODE: "preview", ...rateLimits }, // the production build under the exact CSP (#152)
  },
});
