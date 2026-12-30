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
      upload?: { name: string; mimeType: string; text: string };
      pickFile?: { label: string; name: string; text?: string; file?: string; expect?: string; then?: string[] };
      gmail?: "not_connected" | "connected" | "chosen" | "grant_refused";
    };
// `as` signs in as another seeded staff person by roster key (`admin-1`, `inviter-1`) instead of the Super Admin.
// `fillFirst` types each [field label, text] into the first matching field, before any `click`.
// `click` presses each button (or tab, or opens each disclosure) whose name contains the given text (or ticks a checkbox of that label), in order, before the screenshot.
// `select` then picks, in order, each [field label, option value] in the first select whose label contains it;
// then `fill` types each [label, text] into the field with that exact label, and `thenClick` presses buttons by exact name.
// `gmail` first puts Settings → Email's Gmail account in that state through the real Connect flow against the fake Google (signedIn only).
// `pickFile` picks a file in the file field with that label, after `click` and before the screenshot: a text file (name, `text`) or a
// fixture under e2e/fixtures (`file`), then waits for the test id `expect` (default `summary`) and presses the buttons in `then` (Import, #142, #144).
// `fail` throws an uncaught error in the page after loading, to show "Something went wrong" (#149).
// `upload` picks a file in the screen's file input (before the `click`s), e.g. to show a refused upload.
// `environment` serves a /config.json naming that environment, to show the banner a deploy would.
// `link` issues a fresh Magic Link for that seed Household (or Guest) and opens `path#<token>` (dev only).

export const KNOWN_SEED_HOUSEHOLD_ID = "6a25e01d-5aec-539a-ab8f-5f5eb1379dea";
// The 2nd seed Household (uuid5 of "household:household-002"); its first Guest has a seed Health Note (dev only).
export const SECOND_SEED_HOUSEHOLD_ID = "de628070-bbd6-582f-b48e-1b0761e05905";
// The 13th seed Household (uuid5 of "household:household-013"): seeded attendance, a mix (seed_rsvps.py).
export const ANSWERED_SEED_HOUSEHOLD_ID = "19850eee-b2e5-5362-afde-b3888d26661c";
// The seed Household filled to exactly the default Size Cap (#141).
export const FULL_SEED_HOUSEHOLD_ID = "c9b80145-6288-578b-ac74-3c91a8c90daf";

// The 12th seed Household (one number on WhatsApp, Signal and Telegram) and the 8th (no app, no email).
export const ALL_APPS_SEED_HOUSEHOLD_ID = "da3b2da4-ee03-52a3-93c8-87f545f176da";
export const UNREACHABLE_SEED_HOUSEHOLD_ID = "29c56006-67ce-5459-bf1c-7cf24090d025";

export const IMPORT_SHEET = [
  "Household name,Guest name,Side,phone,email,phone 2,address,city,postal code,preferred channel,preferred language,diet,food needs,access needs,birth date,age,proposer,status",
  'Rao family Mysuru,Suresh Rao,bride,98450 12345,suresh@example.test,,12 Temple Rd,Mysuru,570002,WhatsApp,Kannada,veg,"no sugar, low salt",,,,meera.seedwell@seed.invalid,Accepted',
  "Rao family Mysuru,Padma Rao,bride,,,09845012345,,,,,,vegetarian,,wheelchair,,,,",
  "Iyer household,Gopal Iyer,groom,12345,,,,,,pigeon,,carnivore,,,31/02/2010,,inviter-1@seed.invalid,",
  "Menon family,Latha Menon,groom,+91 98450 12345,,,,,,,,,,,,,inviter-1@seed.invalid,",
].join("\n");

// Spec 2.3 (#146): proposers and status. `inviter-2` has one place left of their Quota, so the second Household is over it;
// an unknown proposer; and a row sharing the phone of the seed's Proposed "Hegde family" (`inviter-3`), which merges.
export const IMPORT_PROPOSERS_SHEET = [
  "Household name,Guest name,Side,phone,proposer,status",
  "Kelkar family,Asha Kelkar,bride,98450 10001,inviter-2@seed.invalid,",
  "Pai family,Chitra Pai,bride,98450 10002,inviter-2@seed.invalid,",
  "Joshi family,Dev Joshi,groom,98450 10003,someone@seed.invalid,",
  "Hegde parivar,Mala Hegde,groom,91000 00003,inviter-1@seed.invalid,",
  "Desai family,Esha Desai,groom,98450 10004,inviter-1@seed.invalid,Accepted",
].join("\n");

// Spec 2.3 (#145): a re-upload of the seed Household "Testwani family, Bengaluru" (matched by its name and phone):
// a changed language and Guest detail, a second phone, and a new Guest, so the preview shows an Update with old -> new.
export const IMPORT_UPDATE_SHEET = [
  "Household name,Guest name,Side,phone,phone 2,preferred language,diet,proposer",
  '"Testwani family, Bengaluru",Priya Testwani,groom,90000 00001,98450 77777,Kannada,jain,inviter-1@seed.invalid',
  '"Testwani family, Bengaluru",Ravi Testwani,groom,,,,veg,',
].join("\n");

// The seeded Proposed Household waiting in `admin-1`'s Acceptance Queue (Spec 2.2, #127).
export const PROPOSED_SEED_HOUSEHOLD_ID = "a746a524-7e06-58b3-b7a0-e43e169bd720";

// The seeded merged Proposed Household: proposed by `inviter-1` and `inviter-3`, so in both Admins' queues (#129).
export const MERGED_SEED_HOUSEHOLD_ID = "0f77870d-7a9d-5278-9996-223190148403";
// The seeded Replies (seed_replies.py; uuid5 of "reply:<key>"): one matched to the Known Seed Guest's Household, one Unmatched.
export const SEED_REPLY_MATCHED_ID = "5094f3dc-c796-5846-bb91-e45b2d7835ba";
export const SEED_REPLY_UNMATCHED_ID = "b2d8f469-4d76-5bec-bbd2-1575f22beb00";
/** A time `days` from now at `hour`:00 in India, as a datetime-local value (Hot Periods are always in the future). */
export const hotPeriodTime = (days: number, hour: number): string => {
  const india = new Date(Date.now() + 330 * 60_000 + days * 86_400_000);
  return `${india.toISOString().slice(0, 10)}T${String(hour).padStart(2, "0")}:00`;
};

export const routes: Record<string, Route> = {
  status: "/status",
  "sign-in": "/sign-in",
  home: { path: "/", signedIn: true },
  // #378: the public pages, signed out.
  "public-home": "/?lang=en",
  "public-home-kn": "/?lang=kn",
  privacy: "/privacy?lang=en",
  "privacy-kn": "/privacy?lang=kn",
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
  // Sending an Invitation personally (Spec 4.4, #214): the Known Seed Household was already sent one (the seed),
  // and a live link makes the sheet ask before making another. `dispatch-history` is its history on the Circle view.
  "send-invitation-warning": { path: `/circle/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", link: { household: "household-001" }, click: ["Send Invitation"] },
  "send-invitation": { path: `/circle/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", link: { household: "household-001" }, click: ["Send Invitation", "Write the message"] },
  // WhatsApp, Signal and Telegram (#215): the 12th seed Household's number is on all three (Signal preferred);
  // the 8th's is on none and it has no email address, so it can't be messaged.
  "send-invitation-signal": { path: `/circle/${ALL_APPS_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", link: { household: "household-012" }, click: ["Send Invitation", "Write the message"] },
  "send-invitation-whatsapp": { path: `/circle/${ALL_APPS_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", link: { household: "household-012" }, click: ["Send Invitation", "Write the message"], select: [["Channel", "whatsapp"]] },
  "send-invitation-telegram": { path: `/circle/${ALL_APPS_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", link: { household: "household-012" }, click: ["Send Invitation", "Write the message"], select: [["Channel", "telegram"]] },
  "send-invitation-unreachable": { path: `/circle/${UNREACHABLE_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-2", click: ["Send Invitation"] },
  // Ceremony Assets (#216): the sheet with a card for each Ceremony. It ticks the Household's switch for good;
  // reseed (`wedding-ops reset-and-seed`) before taking the sheets above again.
  "send-invitation-each-card": { path: `/circle/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", link: { household: "household-001" }, click: ["Send Invitation", "Write the message", "Send each Ceremony's card separately"] },
  "dispatch-history": { path: `/circle/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1" },
  // Send Runs (#217): the start screen (with the resend warning), one item of a run (left open, so
  // reseed before a second pass) and the end of a finished run with who can't be messaged.
  "send-run-start": { path: "/send-run", signedIn: true, as: "inviter-1", click: ["Also resend to those already sent"] },
  "send-run-item": { path: "/send-run", signedIn: true, as: "inviter-2", click: ["Start the Send Run"] },
  "send-run-end": { path: "/send-run", signedIn: true, as: "admin-1", click: ["Start the Send Run", "Finish"] },
  // Spec #383 (#386): one Guest sent their own Guest Link. Its live link makes the sheet ask first;
  // the second picks WhatsApp among their own Contacts.
  "member-send-warning": { path: `/circle/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", link: { household: "household-001", guest: "guest-known" }, click: ["Send to Priya Testwani"] },
  "member-send": {
    path: `/circle/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", link: { household: "household-001", guest: "guest-known" },
    click: ["Send to Priya Testwani", "Write the message"], select: [["Channel", "whatsapp"]],
  },
  "member-send-household": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1" },
  "circle-contact-correct": { path: `/circle/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-1", click: ["Correct"] },
  // Spec 2.2 (#131): an Admin's Inviter's Circle panel (Own Household and an Admin-added entry are seeded for inviter-3), My Circle with those reasons, Change Proposer.
  "circles-panel": { path: "/people", signedIn: true, as: "admin-1", click: ["Rohan Makebelieve"] },
  "my-circle-reasons": { path: "/circle", signedIn: true, as: "inviter-3" },
  "household-change-proposer": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1", click: ["Change Proposer"] },
  "household-contact-corrections": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1" },
  "acceptance-queue": { path: "/acceptance-queue", signedIn: true, as: "admin-1" },
  "acceptance-detail": { path: `/acceptance-queue/${PROPOSED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1" },
  "acceptance-reject": { path: `/acceptance-queue/${PROPOSED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1", click: ["Reject"] },
  "acceptance-merged": { path: `/acceptance-queue/${MERGED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1" },
  "my-proposals-merged": { path: "/proposals", signedIn: true, as: "inviter-3" },
  "proposal-merged": { path: `/proposals/${MERGED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-3" },
  // Spec 5.3 (#287): the Triage Inbox, a matched Reply (Admin: Open Household; Coordinator: the name only) and an Unmatched one.
  "triage-inbox": { path: "/triage", signedIn: true, as: "admin-1" },
  "triage-inbox-gmail": { path: "/triage", signedIn: true, gmail: "chosen" }, // the Gmail note (#290)
  "triage-reply": { path: `/triage/${SEED_REPLY_MATCHED_ID}`, signedIn: true, as: "admin-1" },
  "triage-reply-coordinator": { path: `/triage/${SEED_REPLY_MATCHED_ID}`, signedIn: true, as: "coordinator-1" },
  "triage-reply-unmatched": { path: `/triage/${SEED_REPLY_UNMATCHED_ID}`, signedIn: true, as: "admin-1" },
  households: { path: "/households", signedIn: true },
  "household-add": { path: "/households", signedIn: true, click: ["Add a Household"] },
  // The Known Seed Guest's Household (seed_data: uuid5 of "household:household-001"; ids never change).
  "household-detail": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true },
  "household-edit": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Edit Household"] },
  "household-contact-correct": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Correct"] },
  "household-remove": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Remove Household"] },
  "household-guest-edit": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Edit Priya Testwani"] },
  "household-guest-remove": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Edit Priya Testwani", "Remove Guest"] },
  "household-full": {
    path: `/households/${FULL_SEED_HOUSEHOLD_ID}`, signedIn: true, fillFirst: [["Guest name", "A Ninth Guest"]], click: ["Add Guest"],
  },
  // Spec 3.3 (#169): the Invitations section on the Household screen, and ending one (the Known Seed Guest's is invited to the Reception).
  "household-invitations": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1" },
  "household-invitation-end": {
    path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1", click: ["End the Invitation to Reception"],
  },
  // #171: a seed Household with an Exclusion from the Muhurtham (seed_invitations.EXCLUDED_HOUSEHOLD).
  "household-exclusions": { path: "/households/6f20ba7d-91c7-55ea-a77a-d6e0d5b61d8c", signedIn: true, as: "admin-1" },
  // #172: a seed Household whose first Guest is invited to the Muhurtham alone (seed_invitations.INDIVIDUAL_HOUSEHOLD).
  "household-individual-invitation": { path: "/households/de628070-bbd6-582f-b48e-1b0761e05905", signedIn: true, as: "admin-1" },
  // #176: the Super Admin's Override form on a Household Invitation.
  "household-invitation-override": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Override the Invitation to Haldi"] },
  // Spec 4.3 (#205): the Links section; `link` makes sure the Household Link is live (the fragment is ignored by a staff screen).
  "household-links": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, link: { household: "household-001" } },
  "household-link-replace": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, link: { household: "household-001" }, click: ["New link: Household Link"] },
  "household-link-shown": {
    path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, link: { household: "household-001" }, click: ["New link: Household Link", "Yes, make a new link"],
  },
  // Spec 4.3 (#199): the RSVP panel (the 13th seed Household, partly Attending), recording on its behalf from the
  // Household and from the Circle view, the Super Admin's override, and the RSVP summary.
  "household-rsvp": { path: `/households/${ANSWERED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1" },
  "household-rsvp-record": { path: `/households/${ANSWERED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "admin-1", click: ["Record attendance"] },
  "household-rsvp-override": { path: `/households/${ANSWERED_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Override Indu Bhat (seed 13-1), Reception"] },
  "circle-rsvp": { path: `/circle/${ANSWERED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-3" },
  "circle-rsvp-record": { path: `/circle/${ANSWERED_SEED_HOUSEHOLD_ID}`, signedIn: true, as: "inviter-3", click: ["Record attendance"] },
  "rsvp-summary": { path: "/rsvp", signedIn: true, as: "admin-1" },
  "rsvp-summary-inviter": { path: "/rsvp", signedIn: true, as: "inviter-3" },
  "household-history": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}/history`, signedIn: true },
  "household-contact-add-abroad": {
    path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, select: [["Kind", "postal"], ["Country", "GB"]],
  },
  // Spec 2.3 (#142): Import a guest list; the preview of a small sheet with one Household in error.
  import: { path: "/imports", signedIn: true },
  "import-preview": { path: "/imports", signedIn: true, pickFile: { label: "Guest list (CSV or Excel file)", name: "guest-list.csv", text: IMPORT_SHEET } },
  // Spec 2.3 (#144): an Excel workbook with three sheets (one hidden), then its mapping with a Health column left on Ignore.
  "import-sheets": { path: "/imports", signedIn: true, pickFile: { label: "Guest list (CSV or Excel file)", name: "family.xlsx", file: "family.xlsx", expect: "sheet-choice" } },
  "import-mapping": {
    path: "/imports", signedIn: true,
    pickFile: { label: "Guest list (CSV or Excel file)", name: "family.xlsx", file: "family.xlsx", expect: "sheet-choice", then: ["Groom's side"] },
  },
  // Spec 2.3 (#145): an Update with old -> new, and the Past imports list (reached by cancelling a preview, which keeps nothing).
  "import-update": { path: "/imports", signedIn: true, pickFile: { label: "Guest list (CSV or Excel file)", name: "updated-list.csv", text: IMPORT_UPDATE_SHEET } },
  "import-proposers": { path: "/imports", signedIn: true, pickFile: { label: "Guest list (CSV or Excel file)", name: "proposals.csv", text: IMPORT_PROPOSERS_SHEET } },
  "import-past": {
    path: "/imports", signedIn: true,
    pickFile: { label: "Guest list (CSV or Excel file)", name: "master-list.csv", text: IMPORT_SHEET, then: ["Cancel", "Past imports"] },
  },
  "import-admin": { path: "/households", signedIn: true, as: "admin-1" },
  "something-went-wrong": { path: "/status", fail: true },
  // The link pages (Spec 4.3, #195; ADR-030): a Household Link (one Guest Excluded from the Muhurtham), the same in
  // Kannada, a Guest Link, and one that doesn't work.
  "link-household": { path: "/h?lang=en", link: { household: "household-007" } },
  "link-household-kn": { path: "/h?lang=kn", link: { household: "household-007" } },
  "link-household-answered": { path: "/h?lang=en", link: { household: "household-013" } }, // seeded attendance answers (#196) and local rides (#202)
  "link-stay-kn": { path: "/h?lang=kn", link: { household: "household-013" } }, // seeded stay answers and a request (#200), local rides (#202)
  "link-guest": { path: "/g?lang=en", link: { household: "household-002", guest: "guest-002-1" } },
  // #206: the Muhurtham's card, clip, photo album and live stream on its card.
  "link-assets": { path: "/h?lang=en", link: { household: "household-005" } },
  // The Privacy Notice (Spec 4.1, #207): household-008 hasn't accepted it, household-009 accepted an older version.
  "link-privacy-notice": { path: "/h?lang=en", link: { household: "household-008" } },
  "link-privacy-notice-kn": { path: "/h?lang=kn", link: { household: "household-008" } },
  "link-privacy-read-more": { path: "/h?lang=en", link: { household: "household-008" }, click: ["Read more"] },
  "link-privacy-read-more-kn": { path: "/h?lang=kn", link: { household: "household-008" }, click: ["Read more"] },
  "link-privacy-updated": { path: "/h?lang=en", link: { household: "household-009" } },
  "link-privacy-updated-kn": { path: "/h?lang=kn", link: { household: "household-009" } },
  "link-privacy-declined": { path: "/h?lang=en", link: { household: "household-008" }, click: ["I don't agree"] },
  "link-delete-confirm": { path: "/h?lang=en", link: { household: "household-001" }, click: ["Delete our details"] },
  "link-delete-waiting": { path: "/h?lang=en", link: { household: "household-006" } }, // the seeded open Deletion Request (#212)
  "deletion-requests": { path: "/deletion-requests", signedIn: true },
  // Consent at the point of use (Spec 4.1, #210): the consent step, the Health Note form, the saved state (household-002's
  // first Guest has a seed note, dev only) and Your consents with its confirmation.
  "link-health-consent": { path: "/h?lang=en", link: { household: "household-007" }, click: ["Add a Health Note for Tara Hegde"] },
  "link-health-consent-kn": { path: "/h?lang=kn", link: { household: "household-007" }, click: ["Add a Health Note for Tara Hegde"] },
  "link-health-form": { path: "/h?lang=en", link: { household: "household-007" }, click: ["Add a Health Note for Tara Hegde", "I agree", "Diabetic"] },
  "link-health-saved": { path: "/g?lang=en", link: { household: "household-002", guest: "guest-002-1" } },
  "link-consents": { path: "/h?lang=en", link: { household: "household-002" }, click: ["Take back Health Note for Harish Kamath"] },
  // Spec 4.1 (#211): household-002's second child has no guardian consent (the first is seeded with one).
  // `link-guardian-withdrawn` gives it for that second child and takes it back, so it can run again.
  "link-guardian-step": { path: "/h?lang=en", link: { household: "household-002" }, click: ["Give consent for Harish Kamath"] },
  "link-guardian-step-kn": { path: "/h?lang=kn", link: { household: "household-002" }, click: ["Give consent for Harish Kamath"] },
  "link-guardian-withdrawn": {
    path: "/h?lang=en", link: { household: "household-002" }, click: ["Give consent for Harish Kamath"],
    select: [["Who is agreeing?", "f64fe818-0cab-5e4c-8b3d-60582c224f49"]],
    thenClick: ["I agree", "Take back Consent for a child for Harish Kamath (seed 2-4)", "Yes, take it back"],
  },
  "link-broken": `/h#${"A".repeat(22)}`, // token-shaped, never issued; shows the seed Help Number (#273)
  "link-broken-kn": `/h?lang=kn#${"A".repeat(22)}`, // the same in Kannada (fake translations in dev)
  settings: { path: "/settings", signedIn: true },
  // Spec 4.1 (#208): naming the families saves it in the dev database; `settings` shows the warning only before this.
  "settings-families-named": { path: "/settings", signedIn: true, fill: [["Families' names", "the Testwani and Placeholder families"]], thenClick: ["Save families' names"] },
  // Spec 4.5 (#191): Bulk send's filters, preview and confirm, the Bulk Runs list and the seeded run (seed_bulk.py).
  "bulk-send": { path: "/bulk-send", signedIn: true },
  // Spec 4.4 (#218): Sending progress, the Households behind a count, and the Households list filtered by status.
  "sending-progress": { path: "/sending-progress", signedIn: true, as: "admin-1" },
  "sending-progress-households": { path: "/sending-progress/households?status=sent", signedIn: true, as: "admin-1" },
  "households-sent": { path: "/households", signedIn: true, as: "admin-1", select: [["Invitation status", "sent"]] },
  "bulk-send-preview": { path: "/bulk-send", signedIn: true, click: ["Preview"] },
  // Spec #383 (#385): who gets which link, and the seeded Household whose Guests have their own email.
  "bulk-send-recipients": { path: "/bulk-send", signedIn: true, click: ["Preview", "Who gets it"] },
  "household-member-dispatch": { path: "/households/d4a24af0-0875-56ee-a621-516462e7743b", signedIn: true },
  "bulk-send-confirm": { path: "/bulk-send", signedIn: true, click: ["Preview", "Continue to send"] },
  "bulk-runs": { path: "/bulk-send/runs", signedIn: true },
  "bulk-run-detail": { path: "/bulk-send/runs/4068d9c3-2b24-549a-988b-219a32935e02", signedIn: true },
  // Spec 4.5 (#192): the seeded bounce (seed_bulk.py): its Household, with the bouncing address, and in its Inviter's Circle.
  "household-bouncing": { path: "/households/4effa9fd-d89f-5c7f-a10e-1760b0415f3b", signedIn: true },
  "circle-bouncing": { path: "/circle", signedIn: true },
  "circle-bouncing-household": { path: "/circle/4effa9fd-d89f-5c7f-a10e-1760b0415f3b", signedIn: true },
  "settings-email": { path: "/settings/email", signedIn: true, gmail: "not_connected" }, // with the daily budget and the Email Queue summary (#189)
  // Spec 4.5 (#188): Connect Gmail. Connected (not in use), and a refused grant (Gmail chosen, Google revoked it).
  "settings-email-connected": { path: "/settings/email", signedIn: true, gmail: "connected" },
  "settings-email-grant-refused": { path: "/settings/email", signedIn: true, gmail: "grant_refused" },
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
  "help-number": { path: "/help-number", signedIn: true }, // Spec 5.1 (#273)
  "card-qr": { path: "/card-qr", signedIn: true }, // Spec 5.1 (#280)
  // The seed's Muhurtham (dated) and the Haldi's waiting first date (seed_ceremonies.py).
  "schedule-propose": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926/propose", signedIn: true, as: "admin-1" },
  // Spec 3.3 (#173): the Muhurtham's Invited screen, and a bulk preview of the Bride's Side for the Haldi.
  "ceremony-invited": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926/invited", signedIn: true, as: "admin-1" },
  // Spec 6c.1 (#300): the Reception's Headcount Items, adding one, and the dinner's and the chairs' Proposed Headcounts.
  "headcount-items": { path: "/ceremonies/5385969d-f414-5baf-bea4-931117d0f5d9/headcounts", signedIn: true, as: "admin-1" },
  "headcount-item-add": { path: "/ceremonies/5385969d-f414-5baf-bea4-931117d0f5d9/headcounts", signedIn: true, as: "admin-1", click: ["Add an Item"] },
  "headcount-proposal": { path: "/ceremonies/5385969d-f414-5baf-bea4-931117d0f5d9/headcounts/f6053a56-4574-5285-b855-f62dbb492d7c", signedIn: true, as: "admin-1" },
  "headcount-finalize": { path: "/ceremonies/5385969d-f414-5baf-bea4-931117d0f5d9/headcounts/f6053a56-4574-5285-b855-f62dbb492d7c", signedIn: true, as: "admin-1", click: ["Set the number"] },
  "headcount-proposal-seats": { path: "/ceremonies/5385969d-f414-5baf-bea4-931117d0f5d9/headcounts/d6524f02-b8f1-5d48-9f50-c10b7446552c", signedIn: true, as: "admin-1" },
  // #304: the rates behind Expected.
  "headcount-rates": { path: "/settings/headcounts", signedIn: true, as: "admin-1" },
  "headcount-rates-super": { path: "/settings/headcounts", signedIn: true },
  "ceremony-invited-preview": {
    path: "/ceremonies/361d2875-59fc-539d-98a4-5d4fc923061f/invited", signedIn: true, as: "admin-1", select: [["Side", "bride"]], thenClick: ["Preview"],
  },
  "schedule-changes": { path: "/schedule-changes", signedIn: true },
  "schedule-changes-admin": { path: "/schedule-changes", signedIn: true, as: "admin-1" },
  "schedule-confirm": { path: "/schedule-changes/b588e1f4-e553-502c-8929-ba946d347ee7", signedIn: true },
  // External Links on the seed's Muhurtham (#180): the Admin's form and the Inviter's read-only view.
  "external-links-admin": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926", signedIn: true, as: "admin-1" },
  "external-links-inviter": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926", signedIn: true, as: "inviter-1" },
  // Assets & links (Spec 3.2, #178) on the seed's Muhurtham, which has a sample card and clip. The refused one is a web page
  // renamed .jpg: the API checks its first bytes and refuses it (nothing is listed).
  "assets-admin": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926", signedIn: true, as: "admin-1" },
  "assets-inviter": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926", signedIn: true, as: "inviter-1" },
  "assets-failed": {
    path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926", signedIn: true, as: "admin-1", click: ["Upload"],
    upload: { name: "card.jpg", mimeType: "image/jpeg", text: "<!doctype html><title>not a picture</title>" },
  },
  // Keeping assets right (#179): the Retired list (the seed's card after Retire), the Super Admin's delete warning
  // (Delete file on the seed's card) and the schedule-change flag (a card uploaded, then a confirmed Schedule Change; see e2e).
  // `assets-retired` really retires the seed card: to take it again, run `uv run --project api wedding-ops reset-and-seed` first.
  "assets-retired": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926", signedIn: true, as: "admin-1", click: ["Retire Muhurtham card (sample)"] },
  "assets-delete-warning": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926", signedIn: true, click: ["Delete file Muhurtham card (sample)"] },
  "schedule-propose-venue": { path: "/ceremonies/ab1f4990-d8eb-53c1-a8af-6a29298c9926/propose", signedIn: true, as: "admin-1", fillFirst: [["Choose the venue on the map", "Seed"]] },
  // Spec 6.1 (#303): Places by city, an open Place, the add-by-search and typed forms, and the Unpinned queue.
  places: { path: "/places", signedIn: true, as: "admin-2" },
  "place-edit": { path: "/places", signedIn: true, as: "admin-2", click: ["Edit Chennai Central"] },
  "place-add-search": { path: "/places", signedIn: true, as: "admin-2", click: ["Add a place"], fill: [["Search for a place", "Chennai"]] },
  "place-add-typed": { path: "/places", signedIn: true, as: "admin-2", click: ["Add a place", "Can't find it"] },
  "places-unpinned": { path: "/places/unpinned", signedIn: true, as: "admin-1" },
  // Spec 6.1 (#305): Hotels by city, an open Hotel with its Room Types (prices for the Super Admin), the block entry and the add form.
  hotels: { path: "/hotels", signedIn: true, as: "admin-2" },
  "hotel-open": { path: "/hotels", signedIn: true, as: "admin-2", click: ["Open Promenade Heritage Hotel"] },
  "hotel-room-block": { path: "/hotels", signedIn: true, as: "admin-2", click: ["Open Promenade Heritage Hotel", "Room Block for Deluxe Double"] },
  "hotel-room-type-costs": { path: "/hotels", signedIn: true, click: ["Open Promenade Heritage Hotel", "Edit Garden Suite"] },
  "hotel-add": { path: "/hotels", signedIn: true, as: "admin-2", click: ["Add a Hotel"] },
  // Spec 6c.1 (#325): the Vendor sheet, and marking which Ceremonies a Vendor serves. The id is the seed's Seed Kitchen Caterers.
  "vendor-sheet": { path: "/ceremonies/5385969d-f414-5baf-bea4-931117d0f5d9/vendor-sheet/b450295c-1bf2-5888-886f-b4e6c7476db1", signedIn: true, as: "admin-1" },
  "vendor-ceremonies": { path: "/vendors", signedIn: true, as: "admin-2", click: ["Ceremonies for Seed Kitchen Caterers"] },
  // Spec 6.1 (#306): Vendors and Vehicle Types (admin-2 holds Manage Setup but not View Costs; the Super Admin sees prices).
  vendors: { path: "/vendors", signedIn: true, as: "admin-2" },
  "vendor-add": { path: "/vendors", signedIn: true, as: "admin-2", click: ["Add a vendor"] },
  "vehicle-types": { path: "/vehicle-types", signedIn: true, as: "admin-2" },
  "vehicle-types-costs": { path: "/vehicle-types", signedIn: true },
  "vehicle-type-edit": { path: "/vehicle-types", signedIn: true, click: ["Edit Tempo Traveller"] },
  "setup-bookings": { path: "/setup", signedIn: true, as: "admin-1" },
  "ceremonies-coordinator": { path: "/ceremonies", signedIn: true, as: "coordinator-1" },
  // Spec 4.5 (#185): Hot Periods. `hot-periods-add` adds one through the form (admin-1 holds Manage Hot Periods
  // by Role), so list it before the screens that need one; the others show the list and the edit form.
  "hot-periods-add": {
    path: "/hot-periods", signedIn: true, as: "admin-1",
    fillFirst: [["Name", "Bulk send evening"], ["Starts", hotPeriodTime(2, 18)], ["Ends", hotPeriodTime(2, 23)]],
    click: ["Add Hot Period"],
  },
  "hot-periods": { path: "/hot-periods", signedIn: true, as: "admin-1" },
  "hot-periods-edit": { path: "/hot-periods", signedIn: true, as: "admin-1", click: ["Edit Bulk send evening"] },
  "hot-periods-delete": { path: "/hot-periods", signedIn: true, as: "admin-1", click: ["Delete Bulk send evening"] },
  "hot-periods-coordinator": { path: "/hot-periods", signedIn: true, as: "coordinator-1" },
  // Spec 4.4 (#219): the Invitation Message settings and its preview (no link is made).
  "invitation-message": { path: "/invitation-message", signedIn: true, as: "admin-1" },
  "invitation-message-preview": { path: "/invitation-message", signedIn: true, as: "admin-1", select: [["Household to preview", KNOWN_SEED_HOUSEHOLD_ID]] },
  "invitation-message-kannada": { path: "/invitation-message", signedIn: true, as: "admin-1", select: [["Household to preview", KNOWN_SEED_HOUSEHOLD_ID]], thenClick: ["Kannada"] },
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
  // Spec 2.4: Health Notes. Enter, withdraw and show as the Super Admin (holds every Permission; the 2nd seed Household's first Guest has a seed note); the list as coordinator-2 (View Health Notes).
  "health-note-consent": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Add or replace Health Note for Priya Testwani"] },
  "health-note-form": {
    path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true,
    click: ["Add or replace Health Note for Priya Testwani", "I read this and they agreed", "Continue"],
  },
  "health-note-saved": {
    path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true,
    click: ["Add or replace Health Note for Priya Testwani", "I read this and they agreed", "Continue", "Diabetic"],
    thenClick: ["Save Health Note"],
  },
  "health-note-withdraw": { path: `/households/${KNOWN_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Withdraw any Health Note for Priya Testwani"] },
  "health-note-show": { path: `/households/${SECOND_SEED_HOUSEHOLD_ID}`, signedIn: true, click: ["Show Health Note"] },
  "health-notes": { path: "/health-notes", signedIn: true, as: "coordinator-2" },
  "health-note-views": { path: "/health-notes/views", signedIn: true },
  // #170: Ceremony names, translated when an Admin saves them.
  "translations-ceremony-names": { path: "/translations?origin=ceremony", signedIn: true, as: "admin-1" },
  // Spec 8.2 (#259): the Installable Web App's readiness screen. The Update banner and an offline
  // reload are photographed by e2e/install.e2e.ts (they need a live service worker), into test-results/.
  "this-phone": { path: "/this-phone", signedIn: true },
};

// The TEST banner as staging shows it, and production's absence of one.
routes["staging-sign-in"] = { path: "/sign-in", environment: "staging" };
// #161: a deployed stack shows the full 40-character Release (the faked config carries one).
routes["staging-status"] = { path: "/status", environment: "staging" };
routes["staging-home"] = { path: "/", signedIn: true, environment: "staging" };
routes["production-sign-in"] = { path: "/sign-in", environment: "production" };
