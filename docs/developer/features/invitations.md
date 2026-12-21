# Invitations

Who is asked to which Ceremony (Spec 3.3, #20). Admins record **Household Invitations** against accepted Households and Ceremonies; Exclusions (#171) and Individual Invitations (#172) refine them. One **Invitation resolver** answers "which Ceremonies is this Guest invited to?" and "who is invited to this Ceremony?": the Link pages and self-added Guests (Spec 4.3), sends (Specs 4.4, 4.5), Ceremony Updates (Spec 5.4) and Headcounts (Spec 6c) all ask it, and nothing else works the answer out.

Read first: GLOSSARY (Ceremonies & Invitations), ADR-004, ADR-009, ADR-019, ADR-022.

## How it works

### Data (migration `0020`, phase `expand`, no downgrade)

- `household_invitations`: id, Household, Ceremony, `how` (`app`, `bulk`, `default_invitation`, `bulk_import`: how it was made), created by and at, ended at and by. A partial unique index allows **one live row** (`ended_at IS NULL`) per Household and Ceremony. Ending sets `ended_at`/`ended_by` and keeps the row (history and Override targets refer to it); inviting again inserts a new row.
- `invitation_exclusions` (#171): id, Household Invitation, Guest, created by and at, ended at and by. One live row per Guest and Household Invitation. Ending the Household Invitation ends its live Exclusions in the same transaction, so re-inviting starts clean; the rows stay.
- `invitation_reviews` (#171): Guest, Household Invitation, reviewed by and at (unique per pair): an Admin has looked at a Guest flagged "added after the Invitation".
- Ceremony ids are foreign keys to Spec 3.1's `ceremonies`; Household ids to Spec 2.1's `households`.

### Module (`api/src/wedding_api/invitations.py`)

The only writer of the Invitation tables. `Invitations(engine, clock).within(reach)` (the routes always pass the caller's `Reach`):

| Call | Does |
| :-- | :-- |
| `view(household_id)` | every Ceremony Spec 3.1 lists, in programme order, with `invited`, the live Invitation (how, when, by whom) and per live Guest `invited` and `source` |
| `invite(actor_id, household_id, body)` | `{"ceremony_id", "how"?}`; returns `(view, created)`; already live: nothing written, `created` False |
| `end(actor_id, household_id, ceremony_id, body)` | ends the live Invitation and its Exclusions; `Conflict("not_invited")` if there is none |
| `exclude(actor_id, household_id, ceremony_id, body)` | `{"guest_id"}`; `(view, created)`; `not_invited` without a live Household Invitation, `all_excluded` if no invited Guest would be left; already excluded: nothing written |
| `end_exclusion(actor_id, household_id, ceremony_id, guest_id, body)` | ends one Exclusion; `not_excluded` if none |
| `review(actor_id, household_id, guest_id, body)` | `{"ceremony_id"}`; clears "added after the Invitation"; `not_flagged` if it isn't shown |

Each write runs in one transaction with exactly one **Household history** entry (`invitation_added`, `invitation_ended` (with `exclusions_ended`, a count, when it ended any), `exclusion_added`, `exclusion_ended`, `invitation_reviewed`; `changes` holds `ceremony_id`, the Ceremony's name at the time and, for added, `invited_how`; Exclusion and review entries carry the Guest in `guest_id`). The history `how` is the body's `how` (`app`, `phone`, `in_person`, `family_list`, as everywhere in Households); the row's own `how` says which path made it. Errors reuse the Households module's: `NotFound` (Household outside reach, removed or not accepted; unknown or removed Ceremony; a `ceremony_id` that isn't a UUID), `Invalid` (`ceremony_id: required | invalid_ceremony_id`, `how: invalid_how`), `Conflict`.

### The Invitation resolver (same module, read-only)

**The rule** (#169, #171; #172 extends it): a Guest is invited to a Ceremony when their Household holds a live Household Invitation to it **and** they have no live Exclusion from that Invitation. A Guest added later is invited despite other Guests' Exclusions. Only accepted, not-removed Households, not-removed Guests and Ceremonies Spec 3.1 still lists (not removed) count. It is one SQL query, `INVITED_SQL` (columns `guest_id`, `household_id`, `ceremony_id`, `source`), and every form below reads it, so they cannot disagree. Nothing is cached.

| Call | Returns |
| :-- | :-- |
| `invited_ceremonies(conn, guest_id)` | `[{"ceremony_id", "source"}]` in programme order; `source` is `household` |
| `household_invitations(conn, household_id)` | per listed Ceremony: `ceremony`, `invited`, `invitation`, `guests` (`id`, `name`, `invited`, `source`, `excluded`, `added_after_invitation`) |

**Added after the Invitation** (#171) is worked out on read (`FLAGS_SQL`): a live Guest whose `created_at` is after a live Household Invitation's, where that Invitation has at least one live Exclusion, the Guest is not excluded and there is no review row. Staff-added and Household-added (origin `household`) Guests are flagged alike.
| `invited_guests(ceremony_id)` | `(sql, params)`: columns `guest_id`, `household_id`, `source` |
| `invited_households(ceremony_id)` | `(sql, params)`: column `household_id` (by Household Invitation, or with an invited Guest) |

**How later specs call it.** In-process, on their own connection. `invited_guests` and `invited_households` are queries to **join**, never lists to filter afterwards: wrap them as a subquery, join `households h ON h.id = x.household_id`, and add the caller's `Reach.clause("h")` for reach.

- Spec 4.3 (Household and Guest Links, self-added Guests): `invited_ceremonies(conn, guest_id)` for each Guest. A Guest the Household adds itself (origin `household`) is invited to its Household Invitations at once: inheritance is the rule, not a step. Don't store per-Guest Invitations for them.
- Specs 4.4 and 4.5 (sends): recipients from `invited_households(ceremony)` joined with reach.
- Spec 3.1's Schedule Change confirmation and Spec 5.4 (Ceremony Updates): `invited_households(ceremony)` for "Households invited".
- Spec 6c (Headcounts): `invited_guests(ceremony)` as the ceiling.

### Endpoints (all under `/api`, staff Session, JSON, ids are UUIDs; `invitations_routes.py`)

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `GET /households/{household_id}/invitations` | `manage_invitations`, Household-scoped | the `view` above |
| `POST /households/{household_id}/invitations` | `manage_invitations`, Household-scoped | `ceremony_id`, `how`?; `201` with the view and `already_invited: false`, or `200` with `already_invited: true` and nothing written |
| `POST /households/{household_id}/invitations/{ceremony_id}/end` | `manage_invitations`, Household-scoped | the view; `409 not_invited` when not live |

| `POST /households/{household_id}/invitations/{ceremony_id}/exclusions` | `manage_invitations`, Household-scoped | `guest_id`; `201`, or `200` with `already_excluded: true`; `409 not_invited`, `409 all_excluded` |
| `POST /households/{household_id}/invitations/{ceremony_id}/exclusions/{guest_id}/end` | `manage_invitations`, Household-scoped | `409 not_excluded` |
| `POST /households/{household_id}/guests/{guest_id}/invitation-review` | `manage_invitations`, Household-scoped | `ceremony_id`; `409 not_flagged` |

`404 not_found` for a Guest not live in the Household of the path (a Guest of another Household), a Household outside reach (identical to a missing one; a Proposed Household is outside everyone's reach), a removed one (writes), and an unknown Ceremony. `422 {"error": "invalid_request", "fields": {...}}` with no submitted value. Log lines: `invitation added` (outcome `created` or `already_invited`), `invitation ended`, `exclusion added` (`created`, `already_excluded`), `exclusion ended` and `invitation reviewed`, with `household`, `ceremony`, `id` (the Guest), `by` ids only (ADR-021).

### Web (`web/src/HouseholdInvitations.tsx`)

The **Invitations** section on the Admin's Household screen (`Households.tsx`, below Contacts): each Ceremony with its date or Date to be announced, an Invited / Not invited badge, **Invite** (one tap), and **End Invitation** behind a confirmation that says it may already have been sent. "All N Guests" / "3 of 4 Guests" comes from the resolver's per-Guest answer. Under an invited Ceremony of a Household with more than one Guest, **Leave out (Exclusions)** has a tick per Guest (ticking adds an Exclusion, unticking ends it); a Guest added after the Invitation shows **Added after the Invitation** with **Looked at it**. The history screen shows `invitation_added` as "Invited to a Ceremony" and `invitation_ended` as "Invitation ended", with the Ceremony's name.

## Permissions and access checks

- **Manage Invitations** (`manage_invitations`, Admin default, granted only by the Super Admin) is **Household-scoped** since #169: every route uses `require_household`, and the module joins the caller's `Reach`. An Inviter granted it acts on their Circle only. Inviters and Coordinators without it get the fixed `403`; signed out `401`.
- Only **accepted** Households are invitable (ADR-009); Proposed, Rejected and Withdrawn ones are outside reach (`404`).
- Date to be announced Ceremonies are invitable (ADR-019).

## Seed

`seed_invitations.py` (after the Proposed Households): every Seed Cast Household is invited to the Reception; every other one (the Known Seed Guest's first) to the Muhurtham; by `admin-1` at a fixed past time, each with its `invitation_added` history entry. Fixed UUIDv5 ids (`invitation:<household>:<ceremony>`), `ON CONFLICT DO NOTHING`, so `seed` twice changes nothing and an Invitation ended in the app stays ended. One Exclusion (#171): the last Guest of the seventh Household (four Guests) left out of its Muhurtham Invitation (`exclusion:<household>:muhurtham`). Nobody is invited to the Haldi, so tests can invite there.

## Tests

- `api/tests/test_invitations.py`: the view lists every Ceremony (Date to be announced too) with per-Guest answers; inviting (one history entry with actor, how, Ceremony), inviting twice (`already_invited`, nothing written), ending and re-inviting, ending what isn't live (`409`), unknown Ceremony `404`, per-field `422`, removed Household and Proposed Household `404`, an Inviter without the Permission `403`, a Guest added later is invited at once, no seed Guest's name, phone or email (nor a Ceremony name) in a log line.
- Exclusions (#171, same file): excluded Guest not invited and the rest are; excluding twice; `not_invited`; `all_excluded` with nothing written; a Guest of another Household `404`; ending an Exclusion (`not_excluded` the second time); ending the Household Invitation ends its Exclusions and re-inviting starts clean; "added after the Invitation" shown only with Exclusions, cleared by review (`not_flagged` after); the seed's one Exclusion; no name in log lines.
- `api/tests/test_invitation_resolver.py`: table-driven truth table where the single-Guest, per-Household and per-Ceremony forms must agree: invited; not invited; Guest added later by staff; Guest added by the Household (origin `household`); removed Guest; removed Household; Proposed Household; Ceremony no longer listed; Invitation ended; excluded Guest; Guest added later despite others' Exclusions; Exclusion ended. Three set-ups write directly (no endpoint exists yet), each marked in the test. Also the seed's Reception and Muhurtham Invitations.
- `api/tests/cross_household.py`: every route here in `STAFF_CATALOGUE` (the probing Inviter is granted Manage Invitations too).
- `api/tests/test_seed.py`: seed Invitations deterministic; `test_migrations.py`: `0020` is expand, forward-only.
- `web/src/HouseholdInvitations.test.tsx` and `web/e2e/households.e2e.ts` (invite to the Haldi, end after the confirmation); screenshots `household-invitations`, `household-invitation-end`, `household-exclusions`. The three Exclusion routes' live probe answers `409` (the probing Inviter's Household has one Guest), which proves the request got past the reach check.

## Known issues

- None yet.
