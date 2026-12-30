# Privacy Notice and Consent

**What it does:** the **Privacy Notice** comes first on every link: nothing else on a Household Link or Guest Link loads or can be answered until it is accepted, and every acceptance is a **Consent** with its wording version and the language it was shown in.

Spec 4.1 (issue #22), tickets #207, #208, #210, #211 and #212. Decisions: [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md). Related: [magic-links.md](magic-links.md), [health-notes.md](health-notes.md), [translations.md](translations.md), [rsvp.md](rsvp.md).

## How it works

### The Consent module (`api/src/wedding_api/consents.py`)

The only code that writes Consents (Spec 2.4's store, extended):

| Function | What it does |
| :-- | :-- |
| `wording(conn, kind, language, values=None, version=None)` | a version's text (default current) in `language`, parameters filled: `Shown(version, language, summary, more, change)`. `language` is `en` when nothing of the wording is translated |
| `give(conn, kind, subject, version=, language=, via=, now=)` | a Consent given on a link to the current version; `None` if already given; `StaleWording` for any other version. The caller holds a lock that serialises the subject |
| `has_current(conn, kind, subject)` / `has_earlier(...)` | a live Consent on the current / an older version |
| `require(conn, kind, subject)` | `ConsentRequired` unless `has_current`; for other modules' endpoints |
| `record(...)`, `withdraw(...)`, `read(...)` | the low-level write (Health Notes, the seed), withdrawal, one row |

`Subject.guest(id)`, `Subject.household(id)`, `Subject.of_link(scope)`. Callers pass their own connection.

`listed(conn, household_id, guest_ids)` is what a link's **Your consents** shows: live Consents and those taken back (`withdrawn`), newest first; `guest_ids` limits a Guest Link to the Guests it acts for (its own and the minors). Each entry says whether it is on the `current` wording. `withdraw_listed(conn, consent_id, via=, now=, link_id=, by_guest_id=)` takes one back (the caller has checked it is listed for the link).

### Data (`consents`, migrations `0020` and `0049`, both expand)

`0052` adds `withdrawn_via` (`household_link`, `guest_link`, `card_qr`, `staff`). `0054` adds `withdrawn_by_guest_id`: the adult who withdrew on their Guest Link, on every Consent that withdrawal covers (a child's too, and the Health Note `DELETE`). A Household Link names no one, so it stays null, as for staff, replacements and earlier rows. Like the other "who" (`withdrawn_by`), only `consents.read` returns it; no endpoint or screen shows it. `0049` adds `language`, the kinds `privacy_notice`, `guardian` and `id_proof` (used since #211), and `given_via` values `household_link`, `guest_link`, `card_qr`. A Privacy Notice Consent:

| Link | Subject | `given_by_guest_id`, `given_as` | `given_via` |
| :-- | :-- | :-- | :-- |
| Household Link (later the Card QR) | the Household | null, null (no person is known) | `household_link` |
| Guest Link | the Guest | the Guest, `self` | `guest_link` |

A partial unique index allows one live Privacy Notice Consent per subject and version. Older versions' rows stay.

### Wordings and versions (`consent_wordings.py`)

The text is in the Catalogue (`consent.<kind>.v<n>.<part>`, all `legal: true`); `WORDINGS[kind][version]` lists which keys a version is made of. Every version stays, so an old Consent can be shown.

- **A released version is never edited.** A change of meaning in the English is a new version: add the changed strings as `…v<n>.…` keys, reuse the unchanged keys (their translations and corrections carry on), give it a one-line `change`, and add its pin to `RELEASED` in `test_privacy_notice.py`. The next visit then asks again.
- **A translation edit or a machine re-translation changes no version** and re-asks nobody.
- Version 1 is the draft before Bill Reading was added to the notice; version 2 is current.
- Parameters are filled at display time, in `privacy_notice.values`: `{families}` (the Privacy Notice details setting below, else the translated `consent.families.default`, "the families of the bride and the groom") and `{contact}` (the `FAMILY_MAILBOX` setting, else "the family member who invited you").

### Privacy Notice details: the families' names (#208)

`planning_settings.families_names` (migration `0050`, expand; nullable, 1–120 characters), read by `planning_settings.families_names(conn)` on every notice request. It is part of [Super Admin settings](super-admin-settings.md): `GET`/`PUT /api/settings` (`families_names`), one `settings_history` text row per change, the **Privacy Notice details** form on `Settings.tsx` with the warning *Privacy Notice not ready: name the families* while it is unset.

- On `PUT`, spaces are trimmed and collapsed; left out (or `null`) means unchanged, `""` clears; `422 families_names_too_long` over 120.
- It is a parameter, not wording: no version bump, nobody is re-asked, and it is shown as typed in every language (never sent to the translator).
- `consents` doesn't store it, so showing an old Consent's wording fills in today's names.
- Never logged.

### The privacy gate

`magic_links.gated_scope` is `link_scope` plus the gate; `answer_scope` (writes) builds on it. It asks `app.state.privacy_gate` (`privacy_notice.PrivacyGate`) and answers `409 {"error": "privacy_notice_required", "version": n}` (`no-store`) until the link's subject has a current Consent. A Household Link's acceptance never covers a Guest Link, nor the other way round.

The **pre-acceptance list** is `route_policy.PRE_ACCEPTANCE`: `GET /api/link`, `GET /api/link/privacy-notice`, `POST /api/link/privacy-notice/accept`. The route inventory fails a Magic Link route that neither passes the gate nor is listed, and one that does both. #168's `PUT /api/link/language` joins `PRE_ACCEPTANCE` and `NOT_ANSWERS`.

### Endpoints (`privacy_notice.py`)

| Method and path | Answer |
| :-- | :-- |
| `GET /api/link/privacy-notice?lang=` | `{version, language, accepted, update, change, summary: [text], more: [{title, text: [text]}], contact}`. Without `lang`, the Household's Preferred Language. `update`: an older version was accepted |
| `POST /api/link/privacy-notice/accept` `{version, language}` | `204` (also when already accepted); `409 {"error": "wording_changed", "version": n}`; `422 invalid_body` or `unknown_language` |

A removed or not accepted Household, or a Guest Link whose Guest is removed or now a minor, is `404 link_not_found` on both and records nothing.

### Web

`web/src/guest/PrivacyNotice.tsx`: the whole link page until accepted. `LinkPage` asks for the home; on `409` it fetches the notice. Short notice, **Read more**, **I agree**, and **I don't agree** (the family address and Help Number; nothing is sent). A `409 wording_changed`, or a version bump met while saving answers (`Attendance`), shows the new notice.

### Deletion Requests (`deletion_requests.py`, #212)

"Delete our details". A request only records and tells; **nothing is erased here** (Erasure is #213).

Table `deletion_requests` (migration `0051`, expand): `household_id`, `via` (`household_link`, `phone`, `family_mailbox`, `in_person`), `requested_by` (staff User; null for a link), `requested_at`, `status` (`requested`, `cancelled`, `carried_out` for #213, `closed`), `decided_by` (null when the Household cancelled), `decided_at`, `note` (staff only, never logged). A partial unique index allows one open request per Household.

| Method and path | Access | Answer |
| :-- | :-- | :-- |
| `POST /api/link/deletion-request` | Household Link, behind the gate | `201 {deletion_requested_at}`; `409 already_requested`; Guest Link `403 household_link_only` |
| `DELETE /api/link/deletion-request` | the same | `204`, also when nothing is open; cancels any open request, one staff logged too |
| `GET /api/link` | pre-acceptance | a Household Link with an open request adds `deletion_requested_at` |
| `GET /api/deletion-requests` | Handle Deletion Requests | `{requests: [{id, household: {id, name}, via, requested_at, status, age_days, decided_at, decided_by, note}]}`, open ones first, oldest first |
| `GET /api/deletion-requests/households?q=` | the same | up to 20 Households by name, any planning status, removed ones too |
| `POST /api/deletion-requests` `{household_id, via}` | the same | `201` the request; `404`; `409 already_requested`; `422 invalid_body` |
| `POST /api/deletion-requests/{id}/close` `{note}` | the same | the request; `422 note_required` (1 to 500 characters); `409 not_open`; `404` |

**Email.** A request made on a link queues one email per active Super Admin (kind `deletion_request`, stream `updates`) in the same transaction, then nudges the Email Queue. It names nobody and links to `/deletion-requests`. If it is still queued when the request stops being open, it is cancelled. A request staff log sends nothing.

**Web.** `web/src/guest/DeleteOurDetails.tsx` (foot of the Household Link page; strings `link.delete.*`) and `web/src/DeletionRequests.tsx` (`/deletion-requests`).

**Logs.** `deletion requested` (`household`, `deletion_request`, `asked_via`, `by` for staff), `deletion request cancelled`, `deletion request closed`.

**Seed.** `seed_deletion_requests.py`: one open request on household-006.

### Logging

`privacy notice accepted` (`household`, `guest` for a Guest Link, `consent`, `kind`, `version`, `language`) and `privacy notice required` (`route`, `household`, `version`). Never wording text or names.

### Consent at the point of use (#210)

A kind's wording is shown, and agreed to, before the form behind it opens. The web component is `guest/ConsentStep.tsx` (`{kind, guestId, token, changed, onAgree, onCancel, onStale}`): it reads `GET /api/link/consent-wording/{kind}?guest=&lang=` (`{kind, version, language, text: [..]}`; kinds `health_note`, `id_proof`) and hands `{wording_version, language}` to the form, which sends them **with** what it saves. Nothing is recorded at "I agree". The server check is on the write: the current version or `409 wording_changed`, and `consents.require` for kinds that must already be given. `require` raising `ConsentRequired` answers `409 {"error": "consent_required", "kind"}`.

### Withdrawal handlers

`consents.register_withdrawal_handler(kind, handler)`; `handler(conn, consent, now)` (the `consents.read` dict) deletes what the Consent covers, in the same transaction that marks it `withdrawn` with `withdrawn_via` (the link's kind) and `withdrawn_by_guest_id`. A handler that raises rolls both back. A kind with no handler is not withdrawable (`409 not_withdrawable`; `withdrawable: false` in the list); the Privacy Notice can never have one. The dict a handler gets also names who is withdrawing (`withdrawn_via`, `link_id`, `withdrawn_by_guest_id`). Registered: `health_note` (in `health_notes.py`) and `guardian` (in `guardian.py`).

### Guardian consent: a minor's details (`guardian.py`, #211; ADR-023, ADR-022)

**Every link endpoint that writes a minor's optional details (age, Diet, Food Needs, Access Needs, Health Note, ID Proof) calls `guardian.require_for(conn, guest)` in the write's transaction** (`guest`: `{id, age_group}`, as `Households.for_link` gives). It does nothing for an adult and raises `ConsentRequired("guardian")` (`409 consent_required`) for a minor with no live `guardian` Consent on the current version. Today that is the Health Note `PUT` and the consent step of `health_note` and `id_proof`. **Spec 4.3's details route (#197) must call it**, and show `web/src/guest/GuardianConsent.tsx` first (`LinkConsent.current` says whether it is needed).

- One live Consent per minor per wording version (`consents_one_live_guardian`, `0053`): subject the minor, `given_by_guest_id` the adult, `given_as` `guardian`. Giving it again is a `204` that changes nothing.
- The giver is a live adult Guest of the same Household; on a Guest Link only that link's Guest (ADR-022's amendment). A minor has no Guest Link. Which person actually holds a Household Link isn't known: the name picked is what is recorded.
- A minor's Health Note Consent is `given_as` `guardian`, given by the Guest Link's adult, or on a Household Link by whoever gave the guardian consent.
- **Withdrawal** (only while the Guest is still a minor; else the Consent is just marked): the minor's live `health_note`, `id_proof` and other `guardian` Consents go through `consents.withdraw_covered` (which runs each kind's handler, so Spec 9.1's `id_proof` handler is called without more work), then `Households.erase_minor_details` clears `birth_date`, `stated_age`, `diet`, `food_needs`, `access_needs`, sets `guests.minor_age_erased`, clears the old and new values of those fields in the Household history, and adds a `minor_details_erased` entry naming the link. Name, attendance and the Staff Note stay.
- `minor_age_erased`: a Guest with no age counts as an Adult, so without it an erased child would become one. `age_group(..., erased_minor=True)` gives `child`. Entering an age clears it.
- Staff entry is unchanged: staff still record on a child's behalf with Enter RSVPs (and a Health Note with a relayed Consent), with no `guardian` Consent asked.

### How Spec 9.1 uses `id_proof`

1. Show `<ConsentStep kind="id_proof">` before the upload, and fill `{purpose}` and `{viewers}` in `link_consents._values` (defaults "a hotel or ticket booking" / "the family members arranging that booking" until then).
2. In the upload endpoint, check the version and record the Consent (`consents.give(conn, "id_proof", Subject.guest(id), version=, language=, via=, now=)`) in the same transaction as the upload's row.
3. Register the handler that deletes the upload (in the module that owns it, at import): `consents.register_withdrawal_handler("id_proof", ...)`. The Your consents entry then offers **Take it back**.

### Link endpoints (`link_consents.py`)

| Method and path | Answer |
| :-- | :-- |
| `GET /api/link/consent-wording/{kind}?guest=&lang=` | the step's wording; an unknown kind or a Guest outside the link is `404`; `guardian` for an adult is `422 not_a_minor` |
| `POST /api/link/guests/{guest_id}/guardian-consent` `{given_by_guest_id, version, language?}` | `204` (also when already given); `422` `not_a_minor`, `invalid_guardian` or `unknown_language`; `409 wording_changed` |
| `GET /api/link/consents` | `{consents: [{id, kind, guest, given_by, given_as, via, version, current, language, given_at, withdrawn_at, withdrawable}]}` |
| `POST /api/link/consents/{id}/withdraw` | `204` (also when already withdrawn); `409 not_withdrawable`; outside the link's scope `404` like unknown |
| `PUT` / `DELETE /api/link/guests/{guest_id}/health-note` | see [health-notes.md](health-notes.md) |

A Guest Link acts for its own Guest and the Household's minors (ADR-022, amendment 2026-12-25).

Logs: `guardian consent given`, `health note entered`, `health note withdraw asked`, `consent withdraw asked` with ids, `via`, version and language only.

## Adding to it

- **A Magic Link route:** `Depends(gated_scope)` to read, `Depends(answer_scope)` to write; add it to `route_policy.MAGIC_LINK` and to the catalogue in `tests/cross_household.py` (the test then also calls it before acceptance).
- **A consent kind:** `health_note`, `privacy_notice`, `id_proof` and `guardian` are already in `consents.KINDS` and allowed by the database. A new kind goes into `consents.KINDS` and needs a migration for the database's check, its versions go into `consent_wordings.WORDINGS` with `legal` Catalogue strings and pins, then call `consents.give` and `consents.require`, and register a withdrawal handler if it is optional.

## Permissions and access checks

Link routes are scoped by the one Magic Link check. The Deletion Requests staff routes need **Handle Deletion Requests** (`grantable_by=()`: the Super Admin only); The families' names are read and set with `manage_settings` (Super Admin only). No staff route for Consents yet (#209 shows the notice status). Correcting the notice's translations needs Edit Legal Translations.

## Tests

`api/tests/test_privacy_notice.py`; `test_deletion_requests.py`; `web/src/guest/DeleteOurDetails.test.tsx`, `web/src/DeletionRequests.test.tsx`, `web/e2e/deletion-requests.e2e.ts` (screenshots `link-delete-confirm`, `link-delete-waiting`, `deletion-requests`); `test_privacy_notice_details.py` (the families' names: the notice, history, who may set them, logs); `test_cross_household.py` (both routes, every gated route before acceptance, the inventory); `test_migrations.py` (`0049`, `0050`, `0051`, `0052`, `0053`, `0054`); `test_seed.py`; `web/src/guest/PrivacyNotice.test.tsx`; `web/src/Settings.test.tsx`; `web/e2e/privacy-notice.e2e.ts`; screenshots `link-privacy-notice`, `-read-more`, `-updated` (each with `-kn`) and `link-privacy-declined`; `settings` (the warning) and `settings-families-named` (which saves names in the dev database). Tests that use a link the seed hasn't accepted call `staff_harness.accept_notice`.

Consent at the point of use (#210): `test_link_consents.py` (list, withdrawal, the handler contract), `test_link_health_notes.py`, `test_guardian_consent.py`; `web/src/guest/PrivacyChoices.test.tsx`, `web/e2e/link-health-notes.e2e.ts`; screenshots `link-health-consent` (`-kn`), `link-health-form`, `link-health-saved`, `link-consents`, `link-guardian-step` (`-kn`), `link-guardian-withdrawn`.

Seed: household-002 has a guardian consent for one of its two children.

## Known issues

- The language picked on the notice isn't saved for the Household (#168).
- A dev database seeded before #207 has no seed Consents until `reset-and-seed`.
- A Household Link can ask and cancel repeatedly; each new request emails the Super Admin.
- Erasure (#213) keeps Consents and marks them withdrawn.
- After a rollback to the previous Release, Health Notes added on links are not listed to staff (that Release's reads join `users` on `entered_by`; [health-notes.md](health-notes.md)), and children whose details were erased (`0053`) show as Adults, which weakens the minor rules (they can own a Contact, have a Guest Link, and need no guardian). Both come right when the new version is back.
- A child's Health Note Consent added on a link is attributed to the adult who gave the guardian consent (on a Guest Link, that link's adult), which is not necessarily who is holding the phone.
