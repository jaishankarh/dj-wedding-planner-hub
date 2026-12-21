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
      select?: [string, string][];
      fillFirst?: [string, string][];
      fill?: [string, string][];
      thenClick?: string[];
      link?: { household: string; guest?: string };
      fail?: boolean;
      upload?: { label: string; name: string; text?: string; file?: string; expect?: string; then?: string[] };
    };
// `as` signs in as another seeded staff person by roster key (`admin-1`, `inviter-1`) instead of the Super Admin.
// `fillFirst` types each [field label, text] into the first matching field, before any `click`.
// `click` presses each button (or tab) whose name contains the given text, in order, before the screenshot.
// `select` then picks, in order, each [field label, option value] in the first select whose label contains it;
// then `fill` types each [label, text] into the field with that exact label, and `thenClick` presses buttons by exact name.
// `upload` picks a file in the file field with that label, after `click` and before the screenshot: a text file (name, `text`) or a
// fixture under e2e/fixtures (`file`), then waits for the test id `expect` (default `summary`) and presses the buttons in `then` (Import, #142, #144).
// `fail` throws an uncaught error in the page after loading, to show "Something went wrong" (#149).
// `environment` serves a /config.json naming that environment, to show the banner a deploy would.
// `link` issues a fresh Magic Link for that seed Household (or Guest) and opens `path#<token>` (dev only).

export const KNOWN_SEED_HOUSEHOLD_ID = "6a25e01d-5aec-539a-ab8f-5f5eb1379dea";
// The seed Household filled to exactly the default Size Cap (#141).
export const FULL_SEED_HOUSEHOLD_ID = "c9b80145-6288-578b-ac74-3c91a8c90daf";

export const IMPORT_SHEET = [
  "Household name,Guest name,Side,phone,email,phone 2,address,city,postal code,preferred channel,preferred language,diet,food needs,access needs,birth date,age",
  'Rao family Mysuru,Suresh Rao,bride,98450 12345,suresh@example.test,,12 Temple Rd,Mysuru,570002,WhatsApp,Kannada,veg,"no sugar, low salt",,,',
  "Rao family Mysuru,Padma Rao,bride,,,09845012345,,,,,,vegetarian,,wheelchair,,",
  "Iyer household,Gopal Iyer,groom,12345,,,,,,pigeon,,carnivore,,,31/02/2010,",
  "Menon family,Latha Menon,groom,+91 98450 12345,,,,,,,,,,,,",
].join("\n");

// Spec 2.3 (#145): a re-upload of the seed Household "Testwani family, Bengaluru" (matched by its name and phone):
// a changed language and Guest detail, a second phone, and a new Guest, so the preview shows an Update with old -> new.
export const IMPORT_UPDATE_SHEET = [
  "Household name,Guest name,Side,phone,phone 2,preferred language,diet",
  '"Testwani family, Bengaluru",Priya Testwani,groom,90000 00001,98450 77777,Kannada,jain',
  '"Testwani family, Bengaluru",Ravi Testwani,groom,,,,veg',
].join("\n");

// The seeded Proposed Household waiting in `admin-1`'s Acceptance Queue (Spec 2.2, #127).
export const PROPOSED_SEED_HOUSEHOLD_ID = "a746a524-7e06-58b3-b7a0-e43e169bd720";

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
  "my-proposals": { path: "/proposals", signedIn: true, as: "inviter-1" },
  "propose-household": { path: "/proposals/new", signedIn: true, as: "inviter-1" },
  "propose-household-duplicate": {
    path: "/proposals/new", signedIn: true, as: "inviter-2", fillFirst: [["Phone number", "91000 00001"]],
  },
  "quota-usage": { path: "/quota-usage", signedIn: true, as: "admin-1" },
  "quota-usage-super-admin": { path: "/quota-usage", signedIn: true },
  // Spec 2.2 (#130): My Circle and a Circle Household (the Known Seed Guest's is accepted under inviter-1); the Contact correction record on the Admin's Household screen.
  "my-circle": { path: "/circle", signedIn: true, as: "inviter-1" },
  "circle-household": { path: `/circle/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1" },
  "circle-contact-correct": { path: `/circle/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", click: ["Correct"] },
  "household-contact-corrections": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1" },
  "acceptance-queue": { path: "/acceptance-queue", signedIn: true, as: "admin-1" },
  "acceptance-detail": { path: `/acceptance-queue/${PROPOSED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1" },
  "acceptance-reject": { path: `/acceptance-queue/${PROPOSED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1", click: ["Reject"] },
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
    path: `/households/${FULL_SEED_HOUSEHOLD_ID}`, signedIn: true, fillFirst: [["Guest name", "A Ninth Guest"]], click: ["Add Guest"],
  },
  "household-history": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}/history`, signedIn: true },
  "household-contact-add-abroad": {
    path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, select: [["Kind", "postal"], ["Country", "GB"]],
  },
  // Spec 2.3 (#142): Import a guest list; the preview of a small sheet with one Household in error.
  import: { path: "/imports", signedIn: true },
  "import-preview": { path: "/imports", signedIn: true, upload: { label: "Guest list (CSV or Excel file)", name: "guest-list.csv", text: IMPORT_SHEET } },
  // Spec 2.3 (#144): an Excel workbook with three sheets (one hidden), then its mapping with a Health column left on Ignore.
  "import-sheets": { path: "/imports", signedIn: true, upload: { label: "Guest list (CSV or Excel file)", name: "family.xlsx", file: "family.xlsx", expect: "sheet-choice" } },
  "import-mapping": {
    path: "/imports", signedIn: true,
    upload: { label: "Guest list (CSV or Excel file)", name: "family.xlsx", file: "family.xlsx", expect: "sheet-choice", then: ["Groom's side"] },
  },
  // Spec 2.3 (#145): an Update with old -> new, and the Past imports list (reached by cancelling a preview, which keeps nothing).
  "import-update": { path: "/imports", signedIn: true, upload: { label: "Guest list (CSV or Excel file)", name: "updated-list.csv", text: IMPORT_UPDATE_SHEET } },
  "import-past": {
    path: "/imports", signedIn: true,
    upload: { label: "Guest list (CSV or Excel file)", name: "master-list.csv", text: IMPORT_SHEET, then: ["Cancel", "Past imports"] },
  },
  "import-admin": { path: "/households", signedIn: true, as: "admin-1" },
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
  setup: { path: "/setup", signedIn: true },
  ceremonies: { path: "/ceremonies", signedIn: true },
  "ceremony-add": { path: "/ceremonies/new", signedIn: true },
  // The seed's Haldi (seed_ceremonies.ceremony_id("haldi")).
  "ceremony-edit": { path: "/ceremonies/361d2875-59fc-539d-98a4-5d4fc923061f", signedIn: true, click: ["Edit name and Kind"] },
  "ceremony-kinds": { path: "/ceremony-kinds", signedIn: true, click: ["Change the default city for Reception & Party"] },
  "ceremony-kinds-admin": { path: "/ceremony-kinds", signedIn: true, as: "admin-2" },
  // The seed's Muhurtham (dated) and the Haldi's waiting first date (seed_ceremonies.py).
  "schedule-propose": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926/propose", signedIn: true, as: "admin-1" },
  "schedule-changes": { path: "/schedule-changes", signedIn: true },
  "schedule-changes-admin": { path: "/schedule-changes", signedIn: true, as: "admin-1" },
  "schedule-confirm": { path: "/schedule-changes/b588e1f4-e553-502c-8929-ba946d347ee7", signedIn: true },
  "ceremonies-coordinator": { path: "/ceremonies", signedIn: true, as: "coordinator-1" },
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
  // #170: Ceremony names, translated when an Admin saves them.
  "translations-ceremony-names": { path: "/translations?origin=ceremony", signedIn: true, as: "admin-1" },
};

// The TEST banner as staging shows it, and production's absence of one.
routes["staging-sign-in"] = { path: "/sign-in", environment: "staging" };
// #161: a deployed stack shows the full 40-character Release (the faked config carries one).
routes["staging-status"] = { path: "/status", environment: "staging" };
routes["staging-home"] = { path: "/", signedIn: true, environment: "staging" };
routes["production-sign-in"] = { path: "/sign-in", environment: "production" };
