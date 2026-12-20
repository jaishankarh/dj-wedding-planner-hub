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
  | {
      path: string;
      signedIn?: boolean;
      as?: string;
      otherDevices?: number;
      environment?: string;
      click?: string[];
      fill?: [string, string][];
      thenClick?: string[];
    };
// `as` signs in as another seeded staff person by roster key (`admin-1`, `inviter-1`) instead of the Super Admin.
// `click` presses each button (or tab) whose name contains the given text, in order, before the screenshot;
// then `fill` types each [label, text] into the field with that exact label, and `thenClick` presses buttons by exact name.
// `environment` serves a /config.json naming that environment, to show the banner a deploy would.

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
  settings: { path: "/settings", signedIn: true },
  "planning-rules": { path: "/my-access", signedIn: true, as: "coordinator-1" },
  "my-quota": { path: "/my-access", signedIn: true, as: "inviter-1" },
  "settings-quota": { path: "/settings", signedIn: true, click: ["Set Quota for Nikhil Fakename"] },
  "id-proofs-override": { path: "/id-proofs", signedIn: true, click: ["Override Nikhil Fakename"] },
  "id-proofs-admin": { path: "/id-proofs", signedIn: true, as: "admin-1" },
  overrides: { path: "/overrides", signedIn: true },
  // Spec 4.2: Guest text through the translation layer (dev-only preview), one per language.
  "guest-text": "/dev/guest-text",
  "guest-text-kn": "/dev/guest-text?lang=kn",
  "guest-text-ta": "/dev/guest-text?lang=ta",
  "guest-text-hi": "/dev/guest-text?lang=hi",
  // Spec 4.2 (#167): the translation edit screen.
  translations: { path: "/translations", signedIn: true, as: "admin-1" },
  "translations-string": { path: "/translations", signedIn: true, as: "admin-1", click: ["Namaste, {guest_name}!"] },
  "translations-placeholder-error": {
    path: "/translations",
    signedIn: true,
    as: "admin-1",
    click: ["Namaste, {guest_name}!"],
    fill: [["Kannada (ಕನ್ನಡ)", "ನಮಸ್ಕಾರ!"]],
    thenClick: ["Save Kannada"],
  },
  "translations-super-admin": { path: "/translations", signedIn: true },
};

// The TEST banner as staging shows it, and production's absence of one.
routes["staging-sign-in"] = { path: "/sign-in", environment: "staging" };
// #161: a deployed stack shows the full 40-character Release (the faked config carries one).
routes["staging-status"] = { path: "/status", environment: "staging" };
routes["staging-home"] = { path: "/", signedIn: true, environment: "staging" };
routes["production-sign-in"] = { path: "/sign-in", environment: "production" };
