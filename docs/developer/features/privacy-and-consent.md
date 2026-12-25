# Privacy Notice and Consent

**What it does:** the **Privacy Notice** comes first on every link: nothing else on a Household Link or Guest Link loads or can be answered until it is accepted, and every acceptance is a **Consent** with its wording version and the language it was shown in.

Spec 4.1 (issue #22), ticket #207. Decisions: [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md). Related: [magic-links.md](magic-links.md), [health-notes.md](health-notes.md), [translations.md](translations.md), [rsvp.md](rsvp.md).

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

`listed(conn, household_id, guest_id)` is what a link's **Your consents** shows: live Consents and those taken back (`withdrawn`), newest first; `guest_id` limits a Guest Link to its Guest. `withdraw_listed(conn, consent_id, via=, now=)` takes one back (the caller has checked it is listed for the link).

### Data (`consents`, migrations `0020` and `0049`, both expand)

`0050` adds `withdrawn_via` (`household_link`, `guest_link`, `card_qr`, `staff`). `0049` adds `language`, the kinds `privacy_notice`, `guardian` and `id_proof` (`guardian` is in the database for #211, not yet in `consents.KINDS`), and `given_via` values `household_link`, `guest_link`, `card_qr`. A Privacy Notice Consent:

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
- Parameters are filled at display time: `{families}` (for now "the families of the bride and the groom"; #208 makes it a setting, in `privacy_notice.values`) and `{contact}` (the `FAMILY_MAILBOX` setting, else "the family member who invited you").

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

### Logging

`privacy notice accepted` (`household`, `guest` for a Guest Link, `consent`, `kind`, `version`, `language`) and `privacy notice required` (`route`, `household`, `version`). Never wording text or names.

### Consent at the point of use (#210)

A kind's wording is shown, and agreed to, before the form behind it opens. The web component is `guest/ConsentStep.tsx` (`{kind, guestId, token, changed, onAgree, onCancel, onStale}`): it reads `GET /api/link/consent-wording/{kind}?guest=&lang=` (`{kind, version, language, text: [..]}`; kinds `health_note`, `id_proof`) and hands `{wording_version, language}` to the form, which sends them **with** what it saves. Nothing is recorded at "I agree". The server check is on the write: the current version or `409 wording_changed`, and `consents.require` for kinds that must already be given. `require` raising `ConsentRequired` answers `409 {"error": "consent_required", "kind"}`.

### Withdrawal handlers

`consents.register_withdrawal_handler(kind, handler)`; `handler(conn, consent, now)` (the `consents.read` dict) deletes what the Consent covers, in the same transaction that marks it `withdrawn` with `withdrawn_via` (the link's kind). A handler that raises rolls both back. A kind with no handler is not withdrawable (`409 not_withdrawable`; `withdrawable: false` in the list); the Privacy Notice can never have one. Registered: `health_note` (in `health_notes.py`). #211 registers `guardian`.

### How Spec 9.1 uses `id_proof`

1. Show `<ConsentStep kind="id_proof">` before the upload, and fill `{purpose}` and `{viewers}` in `link_consents._values` (defaults "a hotel or ticket booking" / "the family members arranging that booking" until then).
2. In the upload endpoint, check the version and record the Consent (`consents.give(conn, "id_proof", Subject.guest(id), version=, language=, via=, now=)`) in the same transaction as the upload's row.
3. Register the handler that deletes the upload (in the module that owns it, at import): `consents.register_withdrawal_handler("id_proof", ...)`. The Your consents entry then offers **Take it back**.

### Link endpoints (`link_consents.py`)

| Method and path | Answer |
| :-- | :-- |
| `GET /api/link/consent-wording/{kind}?guest=&lang=` | the step's wording; an unknown kind or a Guest outside the link is `404` |
| `GET /api/link/consents` | `{consents: [{id, kind, guest, given_by, given_as, via, version, language, given_at, withdrawn_at, withdrawable}]}` |
| `POST /api/link/consents/{id}/withdraw` | `204` (also when already withdrawn); `409 not_withdrawable`; outside the link's scope `404` like unknown |
| `PUT` / `DELETE /api/link/guests/{guest_id}/health-note` | see [health-notes.md](health-notes.md) |

Logs: `health note entered`, `health note withdraw asked`, `consent withdraw asked` with ids, `via`, version and language only.

## Adding to it

- **A Magic Link route:** `Depends(gated_scope)` to read, `Depends(answer_scope)` to write; add it to `route_policy.MAGIC_LINK` and to the catalogue in `tests/cross_household.py` (the test then also calls it before acceptance).
- **A consent kind:** add it to `consents.KINDS` (the database already allows `guardian`; another needs a migration), its versions to `consent_wordings.WORDINGS` with `legal` Catalogue strings and pins, then call `consents.give` and `consents.require`, and register a withdrawal handler if it is optional.

## Permissions and access checks

Link routes only, scoped by the one Magic Link check; no staff route yet (#209 shows the status). Correcting the notice's translations needs Edit Legal Translations.

## Tests

`api/tests/test_privacy_notice.py`, `test_link_consents.py` (list, withdrawal, the handler contract), `test_link_health_notes.py`; `web/src/guest/PrivacyChoices.test.tsx`, `web/e2e/link-health-notes.e2e.ts`; screenshots `link-health-consent` (`-kn`), `-form`, `-saved`, `link-consents`; `test_cross_household.py` (both routes, every gated route before acceptance, the inventory); `test_migrations.py` (`0049`); `test_seed.py`; `web/src/guest/PrivacyNotice.test.tsx`; `web/e2e/privacy-notice.e2e.ts`; screenshots `link-privacy-notice`, `-read-more`, `-updated` (each with `-kn`) and `link-privacy-declined`. Tests that use a link the seed hasn't accepted call `staff_harness.accept_notice`.

## Known issues

- The language picked on the notice isn't saved for the Household (#168).
- A dev database seeded before #207 has no seed Consents until `reset-and-seed`.
- Erasure (#213) keeps Consents and marks them withdrawn.
