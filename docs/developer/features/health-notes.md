# Health Notes

**What it does:** keeps a Guest's **Health Note** (any of Diabetic, High BP and Other, with a note of up to 4,096 characters) in a safe box: sealed with its own key, stored only with a **Consent**, opened only by a call that records who looked (a **Health Note view**), withdrawable at once and deleted when the Guest is removed or the notes are purged. Nothing else in the app can read it.

Guests add and withdraw their own on their links (Spec 4.1, #210); links are write-only.

Spec 2.4 (issue #16): #147 the storage, #150 entering on a Guest's behalf (consent first), #153 showing to View Health Notes holders with the view log and the exposure guard, #156 withdrawing and purging. Decisions: [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md).

## How it works

### Data (migration `0020`, phase `expand`, no downgrade)

| Table | Columns | Notes |
| :-- | :-- | :-- |
| `consents` | `id`, `kind` (`health_note`, `privacy_notice`, `guardian`, `id_proof`), `subject_guest_id` or `subject_household_id` (exactly one), `given_by_guest_id` and `given_as` (`self`, `guardian`; both null when no person is known, as for a Household Link's Privacy Notice), `relayed_by` (the staff User; required when `given_via` is `staff_on_behalf`, null otherwise), `given_via` (`staff_on_behalf`, `link`, `household_link`, `guest_link`, `card_qr`), `wording_key`, `wording_version` (≥ 1), `language` (`0049`), `given_at`, `withdrawn_at`, `withdrawn_by` (staff User), `withdrawn_by_guest_id` (`0054`: the adult of a Guest Link), `withdrawn_how` (`withdrawn`, `replaced`, `guest_removed`, `purged`), `withdrawn_via` (`0052`: `household_link`, `guest_link`, `card_qr`, `staff`) | The Consent store, shared with the Privacy Notice (Spec 4.1; see [privacy-and-consent.md](privacy-and-consent.md)). A withdrawn Consent keeps its row. |
| `health_notes` | `guest_id` (primary key: one live note per Guest), `sealed` (bytea), `consent_id` (unique, required), `entered_by` (null for a note added on a link, `0052`), `entered_at` | No plaintext column and no condition flags in clear, so no SQL query or Headcount can count conditions. |
| `health_note_views` | `seq`, `viewer_id`, `guest_id`, `via` (`guest_page`, `list`), `viewed_at` | Append-only. Records access, not content: kept through withdrawal and the purge until Wind-down Closed (Spec 9.2). |

### Modules (`api/src/wedding_api/`)

- `health_notes.py`, **the Health Notes module**, the only code that names `health_notes` or `health_note_views` in SQL (a test, `test_no_other_module_names_the_health_notes_tables_in_sql`, fails the build otherwise; migrations are exempt). `HealthNotes(engine, sealed_data, clock)`:
    - `store(guest_id, conditions, note, consent, entered_by)` (`entered_by` is None on a link; `consent` is a `ConsentGiven`, or a function of the connection that checks and returns one, run first in the same transaction): checks the note (`Invalid({field: code})`: `invalid_conditions`, `invalid_note`, `note_too_long` over 4,096 characters, `note_required_with_other`), seals it, then in one transaction locks the live Guest (`NotFound` otherwise), deletes any live note and marks its Consent `replaced`, records the new Consent and inserts the note. It does no access or consent-rule check; #150's endpoint does.
    - `open_note(guest_id, viewer_id, via)` and `list_notes(reach, viewer_id)`: the only reads. Each writes one `health_note_views` row per note in the same transaction as it reads, then opens the bytes; `open_note` gives `None` (and no view) when there is no note. They return the Guest, Household, conditions, note, who entered it and when, `on_behalf`, and the Consent (who gave it, as self or guardian, relayed by whom, the wording version, when). Neither checks access; the endpoints do first.
    - `withdraw(guest_id, by, via="staff", check=None, by_guest_id=None)`: deletes the note at once and marks its Consent `withdrawn` (who, when; on a Guest Link, `by_guest_id`); does nothing, and says nothing, when there is none.
    - `views(viewer=None, guest=None)`: the view log, newest first, with viewer, Guest and Household names.
    - `consent_wording()`: the current Health Note consent in English, for staff to read aloud. The versions are with every other Consent's in `consent_wordings.py` (Catalogue keys `consent.health_note.v<n>.*`; version 2 adds caterers, vendors and AI).
    - its `health_note` **withdrawal handler** (registered on import) deletes the note resting on a Consent (Your consents).
    - `purge_all(conn, by, now)`: deletes every note and marks every live `health_note` Consent `purged`; safe to run twice.
    - `seed_note(...)`: the seed step's way in (dev only).
    - `delete_for_guest(conn, guest_id, by, now)` and `delete_for_household(conn, household_id, by, now)`: delete the note(s) in the caller's transaction and mark their Consents `guest_removed`. The Households module calls them from `remove_guest` and `remove` ([households.md](households.md)). They need no key.
- `consents.py`, **the Consent module**, shared with the Privacy Notice ([privacy-and-consent.md](privacy-and-consent.md)): Health Notes use `ConsentGiven`, `record`, `withdraw` and `read`. Callers pass their own connection so a Consent and what rests on it are written together.

### Sealing

Conditions and note are one JSON payload, `{"conditions": [...], "note": "..."}` (conditions in the order `diabetic`, `high_bp`, `other`), sealed by the **sealed data provider** with purpose `health_notes` and context `{"guest_id": <id>}` ([providers.md](providers.md), Spec 0.2 #158). In staging and production that is a KMS data key per note under the dedicated Health Notes key, which only the API role can use ([security baseline → Keys](security-baseline.md#keys)); in dev and CI the fake seals with a local key in the fake-provider directory. Because the Guest id is bound as encryption context, sealed bytes copied onto another Guest's row don't open (`SealRefused`). The module never imports a cloud SDK (a test checks).

### Logging

The module writes no log lines. The routes write `health note entered`, `health note withdraw asked` (the same whether or not there was one), `health note shown`, `health notes listed` (a count) and `guest refused`, with ids only (`guest`, `by`, `user`; the `guest` field kind is an id), never conditions, notes, names or consent wording (ADR-021, ADR-023). The view log is a database table, not the application log.

### Endpoints (`health_notes_routes.py`, all under `/api`, staff Session, JSON)

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `GET /health-notes/consent-wording` | `enter_rsvps` | `{key, version, text}`: what staff read aloud before a Guest says anything. |
| `PUT /guests/{guest_id}/health-note` | `enter_rsvps`, Household in reach | `{conditions, note, consent: {given_by_guest_id, as: self or guardian, wording_version}}`. Records the Consent (`staff_on_behalf`, relayed by the caller) and the sealed note in one transaction; replaces any live note (new Consent each time). `204` with no body: the enterer never gets the note back. |
| `DELETE /guests/{guest_id}/health-note` | `enter_rsvps`, Household in reach | Withdraw. `204` whether or not there was a note. |
| `GET /guests/{guest_id}/health-note` | `view_health_notes`, Household in reach | The note (see `open_note`), or `404 not_found` when there is none. Writes a view (`guest_page`). |
| `GET /health-notes` | `view_health_notes` | `{notes: [...]}`: every note of a Guest in reach, by Household then Guest. Writes one view (`list`) per note. |
| `GET /health-notes/views` | `manage_permissions` (only the Super Admin holds it) | `{views: [{viewer_id, viewer_name, guest_id, guest_name, household_name, via, viewed_at}]}`, newest first, at most 500; `?viewer=` and `?guest=` (UUIDs; anything else is `422`). |

**Consent rules (`_consent` in the routes, ADR-023, ADR-024):** the request must carry a Consent (`422 consent_required`); its `wording_version` must be the current one, as an integer (`stale_wording`); an adult Guest consents for themself (`as: self`, `given_by_guest_id` the Guest: else `self_must_be_the_guest`; `as: guardian` for an adult is `adult_consents_for_themself`); a minor can't (`minor_needs_guardian`) and their guardian must be an adult Guest of the same Household (`invalid_guardian`). Age Groups are Spec 2.1's, worked out on the read. Note errors come from the module (`invalid_conditions`, `invalid_note`, `note_too_long`, `note_required_with_other`). No error echoes a value.

### The no-marker rule

Nobody without View Health Notes can tell whether a Guest has a note: the Household and Circle responses of Spec 2.1 and 2.2 never carry a Health Note field (byte-identical with and without one, tested), the screens show **Add or replace Health Note** and **Withdraw any Health Note** on every Guest, and `DELETE` answers the same either way. Only `GET` on the Health Notes routes reveals a note, and only to holders, and each time it is logged.

### Seed

Dev only: `seed_health_notes.py` writes three invented notes (first Guest of the 2nd, 3rd and 4th seed Households, own consent relayed by `admin-1`). `seed_grants.py` grants `coordinator-2` View Health Notes and Reach every Household. Staging gets the grants but no notes: its ops function can't use the Health Notes key (#158's key policy), so testers enter notes through the screens. See [seed-data.md](seed-data.md).

### Purge

`wedding-ops purge-health-notes [--confirm-super-admin]` (CLI only, not offered by the ops function) runs `purge_all` and reports a count; in production it refuses without `--confirm-super-admin`. Spec 9.1 adds the Super Admin's button with the ID Proof purge; the view log stays until Closed (Spec 9.2).

## On the links (Spec 4.1, #210; `link_consents.py`)

| Method and path | Notes |
| :-- | :-- |
| `GET /api/link/consent-wording/health_note?guest=&lang=` | the consent step's wording |
| `PUT /api/link/guests/{guest_id}/health-note` | `{conditions, note, consent: {wording_version, language}}` → `204`, no echo. A stale version is `409 wording_changed`; a missing Consent `422 consent_required` |
| `DELETE /api/link/guests/{guest_id}/health-note` | `204` whether or not there was one |

All three are behind the privacy gate. A Household Link acts for any Guest of its Household, a Guest Link for its own Guest and the Household's minors (ADR-022, amendment 2026-12-25); anything else is the same `404 link_not_found`. An adult's Consent is their own (`self`, `given_via` the link, no relayer); `health_notes.entered_by` is null (`0052`). A minor's note needs [guardian consent](privacy-and-consent.md) (`409 {"error": "consent_required", "kind": "guardian"}` without it, also on the wording), and its Consent is `guardian`.

## Permissions and access checks

- **Enter RSVPs** (`enter_rsvps`) for entering and withdrawing; **View Health Notes** (`view_health_notes`, granted only by the Super Admin, no Role default) for showing and the list; **Manage Permissions** (only the Super Admin) for the view log. Entering never grants seeing. All through the one staff access check, read on every request, so a revocation applies on the next request. `enter_rsvps` is Household-scoped in the registry (#199), so every route here that takes it is in the staff cross-Household catalogue.
- **Household reach.** Enter RSVPs is registered Household-scoped (#199) and View Health Notes is not, and neither may widen what a person sees: the routes use `access.household_reach(user)` (every accepted Household with **Reach every Household**, else the person's Circle) and `Households.within(reach).guest_household(guest_id)`. A Guest outside it is answered exactly like a Guest that isn't there (`404 not_found`) and logged as `guest refused` (user, route, guest id). So an Inviter holding either Permission acts only on their Circle, and a Coordinator granted View Health Notes also needs Reach every Household to see any note (scoping Coordinators to their Posts waits for Spec 8.1).
- The module itself checks nothing, so it must only be called from code that has.

## Tests

`api/tests/test_health_notes_store.py` (module against a real PostgreSQL with the seed wedding and the fake sealer): round trip with Consent; every open writes one view and a missing note writes none; the raw table holds no marker text and no plaintext columns; sealed bytes moved to another Guest are refused; one live note per Guest, replacing marks the old Consent `replaced`; note validation; removing a Guest or a Household (through Spec 2.1's endpoints) deletes the note(s), marks the Consent `guest_removed` and keeps the view log; the database refuses a note without a Consent and unknown consent values; the module boundary and no-SDK checks. `test_migrations.py` checks `0020` is an expand that upgrades a database with Guests on it.

- `test_health_notes_api.py` (signed-in seed staff through the HTTP API): the consent wording; entering with self and guardian Consents and every refusal; no echo; replacing; `403` without Enter RSVPs, an Inviter refused outside their Circle exactly like an unknown Guest, `401` signed out; Household and Circle responses byte-identical with and without a note; no condition, note or seed Guest name in any log line; show and list with a view each, `404` and no view without a note, `403` for non-holders including the enterer; an Inviter holder sees only their Circle; revocation on the next request; the view log for the Super Admin only, with filters; withdraw with the same `204` either way, the view log kept, refused without Enter RSVPs or outside the Circle.
- `test_health_notes_exposure.py`, **the exposure guard**: enters a note with a unique marker on the Known Seed Guest, then calls every GET route in the live app (`route_policy._flat_routes`) as the Super Admin with seed ids filled into the path, and fails if the marker appears in a response outside the Health Notes routes or in any log line. A later route (Headcounts, exports, AI, Vendor screens) is walked automatically; keep it green by reading notes only through this module. If a new path parameter needs a real id to reach data, add it to `SAMPLE` there.
- `test_health_notes_purge.py`: purge empties the table, marks every Consent `purged`, keeps the view log, runs twice safely and refuses in production without confirmation.
- Web: `web/src/HealthNoteActions.tsx` (the Guest row actions on the Household and Circle pages) and `web/src/HealthNotesScreens.tsx` (`/health-notes`, `/health-notes/views`), tested in `web/src/HealthNotes.test.tsx`; `web/e2e/health-notes.e2e.ts` adds and withdraws a note as the Super Admin. Screenshot routes: `health-note-consent`, `health-note-form`, `health-note-saved`, `health-note-withdraw`, `health-note-show`, `health-notes`, `health-note-views`.

## Known issues

- On the Inviter's Circle page, Guests carry no Age Group (`circle.py` gives id, name and Side only), so the consent step there asks whether the Guest agreed themself or a guardian did; the API still refuses a wrong choice (`minor_needs_guardian`, `adult_consents_for_themself`). The Household page uses the Age Group.
- Staging has no seed Health Notes (its ops function can't use the key by design); enter some through the screens to try it.
- Coordinators see notes only with Reach every Household as well; Spec 8.1 scopes them to their Posts and the day view.
- After a rollback to the Release before `0052`, notes added on links are not listed to staff (its reads join `users` on `entered_by`); they are intact and come back with the new version.
