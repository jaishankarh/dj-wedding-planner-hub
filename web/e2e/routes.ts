/**
 * Named routes for `scripts/dev/screenshots.sh`. Add each new screen here; the
 * screenshot is written as `<name>.png`. Pick routes by name with ROUTES=a,b.
 *
 * A route is a path, or `{ path, signedIn: true }` for a screen that needs a
 * session: the screenshot signs in through the real flow first (no backdoor).
 * `otherDevices: n` first signs the same person in on n other (phone-like) devices.
 */
export type Route =
  | string
  | { path: string; signedIn?: boolean; as?: string; otherDevices?: number; environment?: string; click?: string[]; link?: { household: string; guest?: string }; fail?: boolean };
// `as` signs in as another seeded staff person by roster key (`admin-1`, `inviter-1`) instead of the Super Admin.
// `click` presses each button (or tab) whose name contains the given text, in order, before the screenshot.
// `fail` throws an uncaught error in the page after loading, to show "Something went wrong" (#149).
// `environment` serves a /config.json naming that environment, to show the banner a deploy would.
// `link` issues a fresh Magic Link for that seed Household (or Guest) and opens `path#<token>` (dev only).

export const routes: Record<string, Route> = {
  status: "/status",
  "sign-in": "/sign-in",
  home: { path: "/", signedIn: true },
  people: { path: "/people", signedIn: true },
  "access-person": { path: "/people", signedIn: true, click: ["Lakshmi Testrao Admin"] },
  "access-holders": { path: "/people", signedIn: true, click: ["Who holds what"] },
  "access-history": { path: "/people", signedIn: true, click: ["History"] },
  "id-proofs": { path: "/id-proofs", signedIn: true },
  "my-access": { path: "/my-access", signedIn: true },
  "rsvp-access": { path: "/rsvp-access", signedIn: true },
  devices: { path: "/", signedIn: true, otherDevices: 2 },
  "something-went-wrong": { path: "/status", fail: true },
  // Magic Link landings (ADR-030): a working Household Link, a Guest Link, and one that doesn't work.
  "link-household": { path: "/h", link: { household: "household-001" } },
  "link-guest": { path: "/g", link: { household: "household-002", guest: "guest-002-1" } },
  "link-broken": `/h#${"A".repeat(22)}`, // token-shaped, never issued
  settings: { path: "/settings", signedIn: true },
  "planning-rules": { path: "/my-access", signedIn: true, as: "coordinator-1" },
  "my-quota": { path: "/my-access", signedIn: true, as: "inviter-1" },
  "settings-quota": { path: "/settings", signedIn: true, click: ["Set Quota for Nikhil Fakename"] },
  "id-proofs-override": { path: "/id-proofs", signedIn: true, click: ["Override Nikhil Fakename"] },
  "id-proofs-admin": { path: "/id-proofs", signedIn: true, as: "admin-1" },
  overrides: { path: "/overrides", signedIn: true },
};

// The TEST banner as staging shows it, and production's absence of one.
routes["staging-sign-in"] = { path: "/sign-in", environment: "staging" };
// #161: a deployed stack shows the full 40-character Release (the faked config carries one).
routes["staging-status"] = { path: "/status", environment: "staging" };
routes["staging-home"] = { path: "/", signedIn: true, environment: "staging" };
routes["production-sign-in"] = { path: "/sign-in", environment: "production" };
