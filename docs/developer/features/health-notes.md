# Health Notes

**What it does:** keeps a Guest's **Health Note** (any of Diabetic, High BP and Other, with a short note) in a safe box: sealed with its own key, stored only with a **Consent**, opened only by a call that records who looked, and deleted when the Guest is removed. Nothing else in the app can read it.

Spec 2.4 (issue #16). This page describes ticket #147, the storage (no endpoints or screens yet). #150 (entering on a Guest's behalf, consent first), #153 (showing to View Health Notes holders, the view log) and #156 (withdraw and purge) add their sections. Decisions: [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md).

## How it works

### Data (migration `0020`, phase `expand`, no downgrade)

| Table | Columns | Notes |
| :-- | :-- | :-- |
| `consents` | `id`, `kind` (`health_note` only, for now), `subject_guest_id` or `subject_household_id` (exactly one), `given_by_guest_id`, `given_as` (`self`, `guardian`), `relayed_by` (the staff User; required when `given_via` is `staff_on_behalf`, null for `link`), `given_via`, `wording_key`, `wording_version` (≥ 1), `given_at`, `withdrawn_at`, `withdrawn_by`, `withdrawn_how` (`withdrawn`, `replaced`, `guest_removed`, `purged`) | The minimal Consent store; Spec 4.1 adds kinds and link flows without reshaping it. A withdrawn Consent keeps its row. |
| `health_notes` | `guest_id` (primary key: one live note per Guest), `sealed` (bytea), `consent_id` (unique, required), `entered_by`, `entered_at` | No plaintext column and no condition flags in clear, so no SQL query or Headcount can count conditions. |
| `health_note_views` | `seq`, `viewer_id`, `guest_id`, `via` (`guest_page`, `list`), `viewed_at` | Append-only. Records access, not content: kept through withdrawal and the purge until Wind-down Closed (Spec 9.2). |

### Modules (`api/src/wedding_api/`)

- `health_notes.py`, **the Health Notes module**, the only code that names `health_notes` or `health_note_views` in SQL (a test, `test_no_other_module_names_the_health_notes_tables_in_sql`, fails the build otherwise; migrations are exempt). `HealthNotes(engine, sealed_data, clock)`:
    - `store(guest_id, conditions, note, consent, entered_by)`: checks the note (`Invalid({field: code})`: `invalid_conditions`, `invalid_note`, `note_too_long` over 4,096 characters, `note_required_with_other`), seals it, then in one transaction locks the live Guest (`NotFound` otherwise), deletes any live note and marks its Consent `replaced`, records the new Consent and inserts the note. It does no access or consent-rule check; #150's endpoint does.
    - `open_note(guest_id, viewer_id, via)`: the only read. Writes a `health_note_views` row in the same transaction as it reads, then opens the bytes; `None` (and no view) when there is no note. It does no access check; #153's endpoints check View Health Notes and Circle scope first.
    - `views(viewer=None, guest=None)`: the view log, newest first.
    - `delete_for_guest(conn, guest_id, by, now)` and `delete_for_household(conn, household_id, by, now)`: delete the note(s) in the caller's transaction and mark their Consents `guest_removed`. The Households module calls them from `remove_guest` and `remove` ([households.md](households.md)). They need no key.
- `consents.py`, **the Consent store**: `ConsentGiven` (who gave it, as self or guardian, relayed by whom, via what, wording key and version), `record(conn, kind, subject_guest_id=, given=, now=)`, `withdraw(conn, ids, by=, how=, now=)` (keeps the first mark), `read(conn, id)`. Callers pass their own connection so a Consent and what rests on it are written together.

### Sealing

Conditions and note are one JSON payload, `{"conditions": [...], "note": "..."}` (conditions in the order `diabetic`, `high_bp`, `other`), sealed by the **sealed data provider** with purpose `health_notes` and context `{"guest_id": <id>}` ([providers.md](providers.md), Spec 0.2 #158). In staging and production that is a KMS data key per note under the dedicated Health Notes key, which only the API role can use ([security baseline → Keys](security-baseline.md#keys)); in dev and CI the fake seals with a local key in the fake-provider directory. Because the Guest id is bound as encryption context, sealed bytes copied onto another Guest's row don't open (`SealRefused`). The module never imports a cloud SDK (a test checks).

### Logging

The module writes no log lines. Callers log ids and actions only (viewer id, guest id), never conditions, notes, names or consent wording (ADR-021, ADR-023). The view log is a database table, not the application log.

## Permissions and access checks

None in this ticket: there are no endpoints yet. Entering and withdrawing will need **Enter RSVPs** and a visible Household (#150, #156); seeing will need **View Health Notes** (#153). The module itself checks nothing, so it must only be called from code that has.

## Tests

`api/tests/test_health_notes_store.py` (module against a real PostgreSQL with the seed wedding and the fake sealer): round trip with Consent; every open writes one view and a missing note writes none; the raw table holds no marker text and no plaintext columns; sealed bytes moved to another Guest are refused; one live note per Guest, replacing marks the old Consent `replaced`; note validation; removing a Guest or a Household (through Spec 2.1's endpoints) deletes the note(s), marks the Consent `guest_removed` and keeps the view log; the database refuses a note without a Consent and unknown consent values; the module boundary and no-SDK checks. `test_migrations.py` checks `0020` is an expand that upgrades a database with Guests on it.

## Known issues

- No endpoints, screens, seed notes or exposure guard yet: #150, #153 and #156 add them (the exposure guard walks every GET route and fails if a note's text appears outside the Health Notes routes).
