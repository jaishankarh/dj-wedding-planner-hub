# Web app shell

**What it does:** the first page of the React web app. It shows the app name, the Environment, the Release and whether the API is healthy, so anyone opening a deployed stack (or a dev session) can see at a glance which build is running and whether it can reach its database. It is a staff/system page, so its text is English only and does not go through the guest translation layer.

Spec 0.1 (issue #5), ticket #59. Decisions: [ADR-013](../../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md) (CloudFront + S3 for the web app), [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (cloud dev, phone screenshots). Dev commands and the API it talks to: [dev-environment.md](dev-environment.md).

## How it works

### Layout

`web/`: Vite + React 19 + TypeScript + Tailwind CSS 4 (`@tailwindcss/vite`).

- `src/EnvBanner.tsx`: the TEST banner (staging) or DEV marker (dev) above every screen, from `/config.json` ([staging-safety.md](staging-safety.md)).
- `src/guest/`: **Guest pages**, which sit in their own frame (`GuestFrame`: the page's language, `<html lang>`, the Kannada, Tamil and Devanagari fonts) instead of the staff chrome, and take every word from the Catalogue through `useT()`; a lint rule refuses literal text there. Staff screens (everything else in `src/`) are English only and never use the translation layer. See [translations.md](translations.md).
- `src/Shell.tsx`: the system status page, shown at `/status`. `src/App.tsx` picks the screen by name from the route table `src/screens.json` (path → screen name; any other path shows the signed-in home, or the [public home page](public-pages.md) when signed out), inside the error boundary that shows "Something went wrong", and `src/main.tsx` installs the error listeners and mounts it ([logging-and-alarms.md → Client error reports](logging-and-alarms.md#client-error-reports)). A new screen goes into `screens.json` and into `SCREENS` in `api/src/wedding_api/client_errors.py` (a test keeps them the same). The sign-in screens are described in [staff-sign-in.md](staff-sign-in.md).
- `vite.config.ts`: dev server (port `WEB_PORT`, default 5173), the `/api` proxy and the dev `/config.json` (below); Vitest settings.
- `e2e/`: Playwright tests (`*.e2e.ts`), `routes.ts` (named routes for screenshots) and `screenshots.ts`.
- `playwright.config.ts`: 390 px phone viewport for everything; starts the dev stack itself.

### Runtime config: `/config.json`

The shell reads `/config.json` once at start, so one build serves every Environment. The deploy writes it next to the bundle (never cached), with:

```json
{"environment": "staging", "release": "abc1234", "apiBase": "/api"}
```

- `environment`: the Environment (`dev`, `staging`, `production`).
- `release`: the Release (the commit SHA).
- `apiBase`: where the API is, always `/api` (same origin).

The built bundle (`npm run build` → `web/dist/`) contains no `config.json`. In dev and `vite preview`, `vite.config.ts` serves it from the same settings the API reads: `APP_ENV` (default `dev`) and `RELEASE` (default `local`; `scripts/dev/run.sh` sets `dev-<short commit>`).

If `/config.json` can't be loaded, the page shows an alert saying so instead of the status card.

### API health and same origin

The shell calls `<apiBase>/health` (`GET /api/health`, see [dev-environment.md](dev-environment.md#health-endpoint)) and shows:

- **OK** with the schema revision when it answers 200;
- **Down: database unreachable** when it answers 503 with `"database": "unreachable"`;
- **Down: error response** for any other failure status, **Down: no response** when it can't be reached.

The API is always on the web app's own origin under `/api`, as CloudFront will serve it (`/api/*` to the API function unchanged, everything else from S3). In dev the Vite server proxies `/api` to the API on `API_PORT` (default 8000), so there is no cross-origin setup anywhere.

### API calls: the one fetch wrapper

Every call to the API goes through `web/src/api.ts`: `apiFetch(path, init)` (a 401 sends the person to sign in and back) and `postJson(path, body)` (the sign-in calls, which handle their own 401). Both use one private `send()`, which prefixes `/api`, sends the session cookie (`credentials: "same-origin"`), sets `Content-Type: application/json` when there is a body, and on every POST, PUT, PATCH and DELETE adds `x-amz-content-sha256`: the hex SHA-256 of the body (of the empty string when there is none), computed with `crypto.subtle`. CloudFront's origin access control needs it to sign writes to the Lambda Function URL ([infrastructure](infrastructure.md#how-it-works)); without it a write works in dev but fails with 403 on staging and production. Bodies are strings (`ApiInit`), so they can always be hashed. Reads carry no hash. Every call, read or write, also carries a fresh `X-Request-ID` (a UUID; the caller can't set its own), and `lastRequestId()` returns the last one sent, for error reports ([logging-and-alarms.md](logging-and-alarms.md#request-ids)).

Never call `fetch` with a method or body anywhere else: a test fails if you do (below). Plain reads of static files (`/config.json`) may use `fetch` directly.

### Dev commands

| Command | What it does |
| :-- | :-- |
| `scripts/dev/run.sh` | Runs the API and web app together against the seed data: runs the session-start step (Postgres, migrate, seed), the API on `API_PORT` (8000) and the web app on `http://127.0.0.1:${WEB_PORT:-5173}` (`vite` dev, hot reload). With `WEB_MODE=preview` it builds the app and serves the production build under the exact Content Security Policy instead; the end-to-end tests do. Ctrl-C stops both. Fake providers join when #61 adds them. |
| `scripts/dev/screenshots.sh [--base-url URL] [out-dir] [route ...]` | Writes 390 px screenshots (`<route>.png`, full page, 2× pixel density) of named routes from `web/e2e/routes.ts` into `out-dir` (default `.dev/screenshots`, git-ignored). With no routes, captures all of them. Reuses a running `run.sh` on `WEB_PORT`, or starts one. With `--base-url` (`SCREENSHOT_BASE_URL`) it photographs that deployed stack instead (e.g. staging after Deploy branch to staging), starts nothing, and skips routes that sign in, sign in other devices or fake `config.json`, since a deployed stack has no dev outbox and must be shown as it is. |
| `npm --prefix web run test:all` | Type-check (`tsc -b`), lint (ESLint), unit tests (Vitest) and the Playwright end-to-end tests. `scripts/dev/test-all.sh` runs it. |

To add a screen to the screenshots, add a name and path to `web/e2e/routes.ts`. A route may add `environment: "staging"` to serve that `/config.json` (to show the banner a deploy would), or `fail: true` to throw an uncaught error after loading and capture the "Something went wrong" screen (`something-went-wrong`; against a deployed stack this sends one real `client error` report). A route written `{ path, signedIn: true }` is captured after signing in through the real flow (the code is read from the dev outbox; there is no test backdoor). `click` presses buttons (or tabs) whose name contains the given text; then `fill` types `[label, text]` pairs into fields with that exact label and `thenClick` presses buttons by exact name (e.g. `translations-placeholder-error`). The dev stack started by `run.sh` raises the code request limits so repeated sign-ins don't hit them.

### Content Security Policy

The app runs under a strict Content Security Policy (#152): scripts, styles, fonts and requests only from its own origin, no inline script or style. The policy is `security/headers.json`, read by `web/headers.ts` for the dev and preview servers and by CloudFront ([security-baseline.md](security-baseline.md#browser-policy-and-api-headers)). What that means when writing a screen:

- no inline `<script>`, no `eval`, no `style="…"` in HTML, no `<style>` in a component; use Tailwind classes and files. React's `style={{…}}` prop is fine (it sets styles through the DOM, not HTML);
- images from `data:` and `blob:` are allowed, other hosts are not; the app talks only to its own `/api`;
- never import a script or font from a CDN; install the package.

A violation on a phone is reported as `csp_violation` ([logging-and-alarms.md](logging-and-alarms.md#post-apiclient-errors)); in tests it fails the test. `vite` dev serves a slightly looser policy (hot reload needs it), so check a new screen with `WEB_MODE=preview scripts/dev/run.sh` or by running `npm --prefix web run e2e`.

### Installable Web App: manifest, service worker, Update banner, This phone

Spec 8.2 (#51), ticket #259; [ADR-003](../../adr/003-client-and-offline-sync.md). The web app installs to any phone's home screen and its shell opens with no signal. Built by [`vite-plugin-pwa`](https://vite-pwa-org.netlify.app/) 2.0.0 (Workbox 7.4, `generateSW`), pinned in `web/package.json`; the settings are `installable` in `web/vite.config.ts`.

- **Manifest** `/manifest.webmanifest`: name and short name **DJ Wedding** (`APP_NAME`; there is no wedding name setting yet, and the name and icon are a family choice asked on #120), `start_url` and `scope` `/`, `display: standalone`, portrait, theme `#be123c`, icons `/icons/icon-192.png`, `icon-512.png` and the maskable `icon-maskable-512.png`. `index.html` adds `theme-color`, the iPhone tags and `/icons/apple-touch-icon.png`. The icons are drawn by `web/scripts/make-icons.mjs` (a monogram, rendered with the pinned Playwright Chromium; re-run it and commit the PNGs to change them).
- **Service worker** `/sw.js` (one file: the Workbox runtime is inlined). It **precaches the built shell only**: `index.html`, the hashed scripts, styles and `woff2` fonts, the icons and the manifest. Navigations are answered with the cached `index.html` (so a screen never opened before still opens offline), except `/api/…`, `/docs…` and `/ceremony-assets/…`. **It never caches an API answer**; the only runtime cache is `/config.json` (Environment and Release, network first, one entry) so the shell knows its Environment offline. Coordinator data offline lives in IndexedDB, not the service worker (#261). Old precaches are removed when a new version activates. Every visitor gets it, Guests too; a Guest never sees anything of it.
- **Registration**: `src/registerServiceWorker.ts`, called from `src/main.tsx` (no inline script, so the strict CSP needs no change: `default-src 'self'` covers `worker-src` and `manifest-src`). Only the production build has a service worker; `vite` dev and the unit tests don't register one. It checks for a new version every hour while open and whenever the page becomes visible again.
- **A new version waits** (`registerType: "prompt"`): the browser installs it in the background and it waits. `src/appUpdate.ts` holds "a version is waiting"; `src/UpdateBanner.tsx` shows **A new version of the app is ready.** with **Later** and **Update** above every staff screen (never on Guest pages, `GUEST_SCREENS` in `App.tsx`). **Update** activates it and reloads once; nothing reloads by itself. A first install doesn't take over the open page either: the service worker controls the app from the next load.
- **This phone** (`/this-phone`, `src/ThisPhone.tsx`, linked from home): any signed-in staff person. `src/readiness.ts` `readiness()` answers `{offlineReady, storagePersisted, standalone, platformHint}` from the browser alone (an active service worker; `navigator.storage.persisted()`; `display-mode: standalone`; iPhone or iPad in the browser, iPadOS counted by touch, or Android), so the screen works offline. A red warning when storage isn't kept. For a person holding **Record Ops Events** it asks once for persistent storage (`navigator.storage.persist()`). The Offline Action Queue's count joins it with #261.
- **Deploy and CDN**: `publish-web` uploads `sw.js` last with `no-cache`, the manifest with a 5-minute cache and the icons for a day, and CloudFront never caches `/sw.js` ([deploys.md → publish-web](deploys.md#publish-web)).

### Chromium

Playwright uses its own Chromium when `scripts/dev/setup.sh` could install it. If not (the download host `cdn.playwright.dev` is blocked in some sessions), `playwright.config.ts` falls back to `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`, then `/usr/bin/google-chrome`, `/usr/bin/chromium` or `/usr/bin/chromium-browser`. With none of them, end-to-end tests and screenshots fail.

## Permissions and access checks

The status page needs no sign-in and holds no personal data. The signed-in home needs a Session ([staff-sign-in.md](staff-sign-in.md)). Every screen sits under the TEST/DEV banner and staging's email allow-list guards the sender: [staging-safety.md](staging-safety.md).

## Tests

- `web/src/Shell.test.tsx` (Vitest + Testing Library, `fetch` stubbed at the network boundary): the shell shows the app name, Environment and Release from `/config.json` and the API as OK; Down with "database unreachable" on a 503; Down with "no response" when the API can't be reached; the health call uses the `apiBase` from `/config.json`; an alert when `/config.json` can't be loaded.
- `web/e2e/shell.e2e.ts` (Playwright at 390 px against the dev stack): `/config.json` holds `dev`, the test Release and `/api`; the page shows them and the API as OK; `/api/health` answers on the web app's own origin. Playwright starts `scripts/dev/run.sh` (`WEB_MODE=preview`: the production build under the policy) itself on ports 5179 (web) and 8079 (API) with `RELEASE=e2e-release` (`E2E_WEB_PORT`, `E2E_API_PORT`, `E2E_RELEASE` to change), so a running dev stack isn't disturbed.

- `web/src/api.test.ts` (Vitest, `fetch` stubbed): a POST, PUT, PATCH, DELETE (any letter case) and `postJson` carry the body's SHA-256 (expected values from `sha256sum`), a write without a body carries the empty string's hash, a read carries none; every call carries a fresh request ID the caller can't override, and `lastRequestId()` is the last one. It also reads every app source file (except tests and `api.ts`) and fails if any `fetch(` call there has a `method` or `body`, or if a file uses `XMLHttpRequest`, `sendBeacon`, `new Request(` or a form that posts: a write that bypasses the wrapper fails the build.

- Installable Web App (#259): `web/src/readiness.test.ts` (platform hints, readiness from a fake browser), `web/src/UpdateBanner.test.tsx` (hidden until a version waits, applies only on **Update**, **Later**, never on a Guest page) and `web/src/ThisPhone.test.tsx`. `web/e2e/install.e2e.ts` on the production build under the CSP, with service workers allowed (every other e2e file blocks them in `playwright.config.ts`, so they can't hide requests from `page.route`): the manifest and its icons; the service worker installs; with the network off, `/status`, home and a never-opened `/this-phone` render; no `/api` or `/docs` answer in any cache; a next build (the served `sw.js` with one byte of the shell's revision changed) shows the Update banner, doesn't reload by itself, and reloads on **Update**. It also writes `home-offline.png`, `this-phone-offline.png` and `update-banner.png` into `web/test-results/`.
- `web/e2e/fixtures.ts` and `web/e2e/csp.e2e.ts`: every end-to-end test runs against the production build under the exact policy and fails on any violation; `csp.e2e.ts` loads every route of `routes.ts` and blocks a deliberate inline script ([security-baseline.md](security-baseline.md#tests)). `web/e2e/helpers.ts` `openRoute()` opens a named route (sign-in, links, clicks) for both the screenshots and that test.

## Known issues

- iPhones keep a Safari tab's storage only for a while unused; installed to the home screen, the app keeps it. This phone says so. There is no install button inside the app on iPhone (Apple gives none); the steps are Share, then Add to Home Screen.

- The installed app's name is fixed at build time to "DJ Wedding". The manifest's `name` and `short_name` come from `APP_NAME` in `web/vite.config.ts`, and `apple-mobile-web-app-title` is hard-coded in `web/index.html`; change the two together. Ticket #259 asks for the name to come from a wedding name setting, but a static manifest can't read a setting at runtime. Using one would need that setting plus a build step, or a generated manifest endpoint. Until then the name is not per wedding.

- Playwright's own Chromium can't be downloaded in some cloud sessions; see Chromium above.
- `crypto.subtle` exists only in secure contexts (HTTPS, `localhost`, `127.0.0.1`). Opening the dev server by a LAN address over plain HTTP makes every write fail in the browser before it is sent.
- Fixed (#177): web unit tests that read the recorded fetch calls straight after a click (Settings, ID Proofs, Overrides, Enter RSVPs) failed now and then in `scripts/dev/test-all.sh` with `SyntaxError: "undefined" is not valid JSON`: the fetch wrapper hashes a write's body with `crypto.subtle` before sending it, so under load the request wasn't recorded yet. They now wait for it with `sent(calls, match)` from `web/src/test-calls.ts`; use it in new tests that check what a screen sent.
- Fixed (#161): on `/status` the full 40-character Release id was one unbroken line, so at 390 px the card and the page were wider than the screen and scrolled sideways. The value now wraps anywhere (`[overflow-wrap:anywhere]`, and the row's value may shrink), still showing the whole id; `e2e/shell.e2e.ts` checks a 40-character Release causes no horizontal overflow, and the `staging-status` screenshot route shows it.
