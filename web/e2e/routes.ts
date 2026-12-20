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
  | { path: string; signedIn?: boolean; as?: string; otherDevices?: number; environment?: string; click?: string[]; select?: [string, string][]; fill?: [string, string][] };
// `as` signs in as another seeded staff person by roster key (`admin-1`, `inviter-1`) instead of the Super Admin.
// `click` presses each button (or tab) whose name contains the given text, in order, before the screenshot.
// `select` then picks, in order, each [field label, option value] in the first select whose label contains it.
// `fill` types each [field label, text] into the first matching field, before any `click`.
// `environment` serves a /config.json naming that environment, to show the banner a deploy would.

export const KNOWN_SEED_HOUSEHOLD_ID = "6a25e01d-5aec-539a-ab8f-5f5eb1379dea";
// The seed Household filled to exactly the default Size Cap (#141).
export const FULL_SEED_HOUSEHOLD_ID = "c9b80145-6288-578b-ac74-3c91a8c90daf";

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
  households: { path: "/households", signedIn: true },
  "household-add": { path: "/households", signedIn: true, click: ["Add a Household"] },
  // The Known Seed Guest's Household (seed_data: uuid5 of "household:household-001"; ids never change).
  "household-detail": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true },
  "household-edit": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Edit Household"] },
  "household-contact-correct": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Correct"] },
  "household-remove": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Remove Household"] },
  "household-guest-edit": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Edit Priya Testwani"] },
  "household-guest-remove": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Edit Priya Testwani", "Remove Guest"] },
  // #140: the age fields read-only for an Admin without Enter RSVPs (the Super Admin's `household-guest-edit` shows them open).
  "household-guest-age-readonly": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1", click: ["Edit Priya Testwani"] },
  "household-full": {
    path: `/households/${FULL_SEED_HOUSEHOLD_ID}`, signedIn: true, fill: [["Guest name", "A Ninth Guest"]], click: ["Add Guest"],
  },
  "household-history": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}/history`, signedIn: true },
  "household-contact-add-abroad": {
    path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, select: [["Kind", "postal"], ["Country", "GB"]],
  },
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
