# Invitations

Who is asked to which Ceremony (Spec 3.3, #20). Admins record **Household Invitations** against accepted Households and Ceremonies; Exclusions (#171) and Individual Invitations (#172) refine them. One **Invitation resolver** answers "which Ceremonies is this Guest invited to?" and "who is invited to this Ceremony?": the Link pages and self-added Guests (Spec 4.3), sends (Specs 4.4, 4.5), Ceremony Updates (Spec 5.4) and Headcounts (Spec 6c) all ask it, and nothing else works the answer out.

Read first: GLOSSARY (Ceremonies & Invitations), ADR-004, ADR-009, ADR-019, ADR-022.

## How it works

### Data (migration `0024`, phase `expand`, no downgrade)

- `household_invitations`: id, Household, Ceremony, `how` (`app`, `bulk`, `default_invitation`, `bulk_import`: how it was made), created by and at, ended at and by. A partial unique index allows **one live row** (`ended_at IS NULL`) per Household and Ceremony. Ending sets `ended_at`/`ended_by` and keeps the row (history and Override targets refer to it); inviting again inserts a new row.
- `invitation_exclusions` (#171): id, Household Invitation, Guest, created by and at, ended at and by. One live row per Guest and Household Invitation. Ending the Household Invitation ends its live Exclusions in the same transaction, so re-inviting starts clean; the rows stay.
- `individual_invitations` (#172): id, Guest, Ceremony, created by and at, ended at and by. One live row per Guest and Ceremony; ending keeps the row.
- `invitation_reviews` (#171): Guest, Household Invitation, reviewed by and at (unique per pair): an Admin has looked at a Guest flagged "added after the Invitation".
- `invitation_previews` (#173, migration `0029`, expand): one row per bulk preview, its id the `preview_token`: Ceremony, who made it, action (`invite`, `end`), the filters as given, the Household ids it would change, created and applied at. Ids and filter values only.
- `default_invitations` (#174, migration `0029`): Ceremony, set by and at, cleared at and by; one live row per Ceremony. Spec 3.1's Ceremony record is not changed.
- The resolver never names Spec 3.1's tables: it joins `ceremonies.LISTED_SQL` (the Ceremonies still listed) and orders by `ceremonies.PROGRAMME_ORDER`, and reads one Ceremony through `ceremonies.ceremony()`; `test_first_ceremony.py` enforces this.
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
| `invite_guest(actor_id, household_id, guest_id, body)` | `{"ceremony_id"}`; an Individual Invitation; `(view, created)`; `already_invited` (the Household Invitation covers the Guest), `excluded`; already live: nothing written |
| `end_guest(actor_id, household_id, guest_id, ceremony_id, body)` | ends it; `not_invited` if none |
| `review(actor_id, household_id, guest_id, body)` | `{"ceremony_id"}`; clears "added after the Invitation"; `not_flagged` if it isn't shown |

Each write runs in one transaction with exactly one **Household history** entry (`invitation_added`, `invitation_ended` (with `exclusions_ended`, a count, when it ended any), `exclusion_added`, `exclusion_ended`, `invitation_reviewed`; `changes` holds `ceremony_id`, the Ceremony's name at the time and, for added, `invited_how`; Exclusion and review entries carry the Guest in `guest_id`). The history `how` is the body's `how` (`app`, `phone`, `in_person`, `family_list`, as everywhere in Households); the row's own `how` says which path made it. Errors reuse the Households module's: `NotFound` (Household outside reach, removed or not accepted; unknown or removed Ceremony; a `ceremony_id` that isn't a UUID), `Invalid` (`ceremony_id: required | invalid_ceremony_id`, `how: invalid_how`), `Conflict`.

**A Ceremony's Invited screen and bulk** (#173), in the same module and always within the caller's `Reach`:

| Call | Does |
| :-- | :-- |
| `invited_list(ceremony_id, limit, offset)` | counts (Households, Guests, by the Guest's Side, Guests excluded, Individual Invitations) and the invited Households, paged; every number is `invited_guests` / `invited_households` (or the Exclusion and Individual rows behind them) joined with `Reach.clause("h")` |
| `preview(actor_id, ceremony_id, body)` | `action` (`invite`, `end`) and filters `side` (the Household's Default Side), `proposer_id`, `home_city` (case-insensitive), `not_invited_anywhere`, and/or `household_ids` (all ANDed; ids outside reach simply don't match); answers `households`, `guests` (live Guests of the Households that would change), `skipped` (`already_invited` / `not_invited`, with names) and stores a `preview_token` |
| `apply(actor_id, ceremony_id, body)` | `preview_token` (the maker's own, for this Ceremony; else `404`); in one transaction it locks and re-matches the stored filters, and refuses `409 preview_stale` if the set to change differs, the token was used, or it is older than 30 minutes; otherwise invites (`how` `bulk`) or ends each Household exactly as a single change does (Exclusions end too), one history entry each |

`not_invited_anywhere_sql(alias)` is the "invited to no Ceremony" condition (any live, counted Household Invitation or invited Guest); the Household list's `not_invited` filter (`households.search`) uses it.

### The Invitation resolver (same module, read-only)

**The rule** (#169, #171, #172): a Guest is invited to a Ceremony when (their Household holds a live Household Invitation to it **and** they have no live Exclusion from that Invitation) **or** they hold a live Individual Invitation to it. A Guest added later is invited despite other Guests' Exclusions, and never through anyone's Individual Invitation (those name one Guest). `INVITED_SQL` is the union of `INDIVIDUAL_SQL` (source `individual`) and `COVERED_SQL` (source `household`, for Guests without an Individual Invitation), one row per Guest and Ceremony.

**One reason per Guest per Ceremony** (#172), checked at creation, each refusal writing nothing:

| Write | Refused with | When |
| :-- | :-- | :-- |
| Individual Invitation | `409 already_invited` | the live Household Invitation already covers the Guest |
| Individual Invitation | `409 excluded` | the Guest is Excluded from that Household Invitation |
| Exclusion | `409 individually_invited` | the Guest holds a live Individual Invitation to that Ceremony |
| Exclusion | `409 all_excluded` | no invited Guest would be left |
| Exclusion | `409 not_invited` | no live Household Invitation |

An Individual Invitation made **before** its Household was invited stays; while both are live the Guest shows `also_covered`, and ending the Household Invitation leaves them invited (source `individual`). Only accepted, not-removed Households, not-removed Guests and Ceremonies Spec 3.1 still lists (not removed) count. It is one SQL query, `INVITED_SQL` (columns `guest_id`, `household_id`, `ceremony_id`, `source`), and every form below reads it, so they cannot disagree. Nothing is cached.

| Call | Returns |
| :-- | :-- |
| `invited_ceremonies(conn, guest_id)` | `[{"ceremony_id", "source"}]` in programme order; `source` is `household` or `individual` |
| `invited_in_household(conn, household_id)` | `{guest_id: [ceremony_id]}` in programme order: a whole Household at once, for the link pages (#195) |
| `household_invitations(conn, household_id)` | per listed Ceremony: `ceremony`, `invited`, `invitation`, `guests` (`id`, `name`, `invited`, `source`, `excluded`, `added_after_invitation`, `individually_invited`, `also_covered`) |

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
| `GET /households/{household_id}/invitations` | `manage_invitations` or `send_to_circle`, Household-scoped | the `view` above; Inviters read-only (#175) |
| `POST /households/{household_id}/invitations` | `manage_invitations`, Household-scoped | `ceremony_id`, `how`?; `201` with the view and `already_invited: false`, or `200` with `already_invited: true` and nothing written |
| `POST /households/{household_id}/invitations/{ceremony_id}/end` | `manage_invitations`, Household-scoped | the view; `409 not_invited` when not live |

| `POST /households/{household_id}/invitations/{ceremony_id}/exclusions` | `manage_invitations`, Household-scoped | `guest_id`; `201`, or `200` with `already_excluded: true`; `409 not_invited`, `409 all_excluded` |
| `POST /households/{household_id}/invitations/{ceremony_id}/exclusions/{guest_id}/end` | `manage_invitations`, Household-scoped | `409 not_excluded` |
| `POST /households/{household_id}/guests/{guest_id}/individual-invitations` | `manage_invitations`, Household-scoped | `ceremony_id`; `201`, or `200` with `already_individually_invited: true`; `409 already_invited`, `409 excluded` |
| `POST /households/{household_id}/guests/{guest_id}/individual-invitations/{ceremony_id}/end` | `manage_invitations`, Household-scoped | `409 not_invited` |
| `POST /households/{household_id}/guests/{guest_id}/invitation-review` | `manage_invitations`, Household-scoped | `ceremony_id`; `409 not_flagged` |

| `GET /ceremonies/{ceremony_id}/invited?limit=&offset=` | `manage_invitations` (reach joined) | counts and the invited Households in reach, paged (`limit` 1–200); each Household row carries `override` (`{"since"}` or `null`, the Household Invitation's `household_invitation` override from `override_lock.status`, no reason) |
| `POST /ceremonies/{ceremony_id}/invited/preview` | `manage_invitations` (reach joined) | as `preview` above; `422` per field (`invalid_action`, `invalid_side`, `invalid_proposer_id`, `invalid_home_city`, `invalid_not_invited_anywhere`, `invalid_household_ids`) |
| `POST /ceremonies/{ceremony_id}/invited/apply` | `manage_invitations` (reach joined) | `preview_token`; `200 {"action", "applied"}`; `409 preview_stale`; `404` unknown token |
| `GET /households?not_invited=true\|false` | `manage_households` | Spec 2.1's list, filtered to Households invited to no Ceremony (or to some) |

The Ceremony routes have no Household in the path, so they use `require` and pass the caller's `Reach` into the module. `404 not_found` for a Guest not live in the Household of the path (a Guest of another Household), a Household outside reach (identical to a missing one; a Proposed Household is outside everyone's reach), a removed one (writes), and an unknown Ceremony. `422 {"error": "invalid_request", "fields": {...}}` with no submitted value. Log lines: `invitation added` (outcome `created` or `already_invited`), `invitation ended`, `exclusion added` (`created`, `already_excluded`), `exclusion ended`, `invitation reviewed`, `individual invitation added` (`created`, `already_individually_invited`), `individual invitation ended`, and for bulk `bulk invitations previewed` / `applied` (`outcome` the action, `count` Households) and `bulk invitations refused`, with `household`, `ceremony`, `id` (the Guest), `by` ids only (ADR-021).

### Web (`web/src/HouseholdInvitations.tsx`)

The **Invitations** section on the Admin's Household screen (`Households.tsx`, below Contacts): each Ceremony with its date or Date to be announced, an Invited / Not invited badge, **Invite** (one tap), and **End Invitation** behind a confirmation that says it may already have been sent. "All N Guests" / "3 of 4 Guests" comes from the resolver's per-Guest answer. Under an invited Ceremony of a Household with more than one Guest, **Leave out (Exclusions)** has a tick per Guest (ticking adds an Exclusion, unticking ends it); a Guest added after the Invitation shows **Added after the Invitation** with **Looked at it**. A Guest invited alone shows "Invited alone · also covered by the Household Invitation" and their tick is disabled. Under a Ceremony the Household isn't invited to, **Invite someone alone** lists the Guests with **Invite alone** / **End**. With `readOnly` (the Inviter's Circle Household, `Circle.tsx`, #175) it shows the same Ceremonies and counts plus **Left out:** and **Invited alone:** names, with no buttons or ticks, and says only an Admin can change them. The history screen shows `invitation_added` as "Invited to a Ceremony" and `invitation_ended` as "Invitation ended", with the Ceremony's name.

**The Ceremony's Invited screen** (`web/src/CeremonyInvited.tsx`, `/ceremonies/<id>/invited`, linked as **Who is invited** from a Ceremony for holders of Manage Invitations): the counts (with "a ceiling, not a Headcount"), **Invite or uninvite many** (what to do, Side, Home city, "Only Households invited to no Ceremony yet"; **Preview** shows "42 Households, 156 Guests; 3 already invited" and the skipped names, then the apply button; a stale preview says nothing was done), and the invited Households, paged, each linking to its Household. The Household list has **Only those not invited to any Ceremony**.

### Default Invitations and the Acceptance hook (#174)

- `apply_default_invitations(conn, household_id, actor_id, now, made="default_invitation")` invites a just-accepted Household to every live Default Invitation Ceremony (Household Invitation `how` `default_invitation`, history `invited_how` the same), in the **caller's transaction**. Callers: `planning.Planning.accept` (single Acceptance and the Acceptance Queue are that one route; Spec 2.3's Bulk Import must call `accept` too, or this function with `made="bulk_import"`) and `households.Households.create` (an Admin's direct create is accepted in one step). A failure there fails the Acceptance (`test_default_invitations.py` proves the Household stays Proposed).
- `set_default(actor, ceremony_id, body)` and `PUT /api/ceremonies/{ceremony_id}/default-invitation` (`manage_invitations`, reach joined): `{"on": bool, "invite_existing"?: bool}` → `{"default_invitation": {"on", "since", "by"}, "preview": <bulk invite preview> | null}`; on with `invite_existing` answers a bulk invite preview of every accepted Household in reach (apply it with `…/invited/apply`); off ends nothing. `422 invalid_on`, `invalid_invite_existing`; `404` unknown Ceremony. `GET …/invited` carries `default_invitation`. Log line `default invitation set` (`ceremony`, `outcome` on/off, `by`).
- Web: the **Default Invitation** card on the Invited screen (Turn on, with "preview the others" or "new ones only"; Turn off).

### Super Admin Override (#176)

Three kinds registered in `invitations.py` with Spec 1.2's registry ([super-admin-override.md](super-admin-override.md)):

| Kind | Target | Value | Write routes (contract test) |
| :-- | :-- | :-- | :-- |
| `household_invitation` | `<household id>:<ceremony id>` | `{"invited": bool}` | invite, end |
| `exclusion` | `<guest id>:<ceremony id>` | `{"excluded": bool}` | add Exclusion, end Exclusion, end the Household Invitation |
| `individual_invitation` | `<guest id>:<ceremony id>` | `{"invited": bool}` | add, end |

`apply` sets the value through the module's own helpers (`_invite_in`, `_end_in`, `_exclude_in`, `_end_exclusion_in`, `_invite_guest_in`, `_end_guest_in`) as the Super Admin, so every rule and the Household history still hold; a rule refusal becomes the override's `409` with that code. Each write method asks `override_lock.check` after its reach check; ending a Household Invitation also asks it for every live Exclusion on it, so an overridden Exclusion is never ended behind the Super Admin's back. The view embeds `override` per Ceremony and `exclusion_override` / `individual_override` per Guest (`override_lock.status`, no reason). Bulk (`_locked`) skips, for anyone but the Super Admin, Households whose Household Invitation is overridden (and, to uninvite, with an overridden Exclusion), listed with reason `overridden`; apply re-checks, so an override made after the preview makes it stale. The web shows the shared marker, hides or disables the controls for others, and gives the Super Admin **Override** / **Lift override** on a Household Invitation.

## Permissions and access checks

- **Manage Invitations** (`manage_invitations`, Admin default, granted only by the Super Admin) is **Household-scoped** since #169: every route uses `require_household`, and the module joins the caller's `Reach`. An Inviter granted it acts on their Circle only. Inviters and Coordinators without it get the fixed `403`; signed out `401`.
- **Send to Circle** (`send_to_circle`, Inviter default) is **Household-scoped** since #175 and opens the **read** only: `GET /households/{household_id}/invitations` uses `require_household("manage_invitations", "send_to_circle")` (holding either, within reach, is enough; reach is the caller's Circle unless they hold Reach every Household), so an Inviter sees their Circle's Invitations read-only and gets `404` for any other Household. Every write still needs Manage Invitations: an Inviter gets the fixed `403`. The view carries Ceremony and Guest names and the inviting staff member's name only: no Staff Notes, costs, bookings or ID Proofs. Coordinators reach nothing here. Spec 4.4 adds Admin as a default holder and uses it to send ([invitation-dispatch.md](invitation-dispatch.md)).
- Only **accepted** Households are invitable (ADR-009); Proposed, Rejected and Withdrawn ones are outside reach (`404`).
- Date to be announced Ceremonies are invitable (ADR-019).

## Seed

`seed_invitations.py` (after the Proposed Households): every Seed Cast Household is invited to the Reception; every other one (the Known Seed Guest's first) to the Muhurtham; by `admin-1` at a fixed past time, each with its `invitation_added` history entry. Fixed UUIDv5 ids (`invitation:<household>:<ceremony>`), `ON CONFLICT DO NOTHING`, so `seed` twice changes nothing and an Invitation ended in the app stays ended. One Exclusion (#171): the last Guest of the seventh Household (four Guests) left out of its Muhurtham Invitation (`exclusion:<household>:muhurtham`). One Individual Invitation (#172): the second Household's first Guest to the Muhurtham alone (`individual:<guest>:muhurtham`). Nobody is invited to the Haldi, so tests can invite there.

## Tests

- `api/tests/test_invitations.py`: the view lists every Ceremony (Date to be announced too) with per-Guest answers; inviting (one history entry with actor, how, Ceremony), inviting twice (`already_invited`, nothing written), ending and re-inviting, ending what isn't live (`409`), unknown Ceremony `404`, per-field `422`, removed Household and Proposed Household `404`, an Inviter without the Permission `403`, a Guest added later is invited at once, no seed Guest's name, phone or email (nor a Ceremony name) in a log line.
- Exclusions (#171, same file): excluded Guest not invited and the rest are; excluding twice; `not_invited`; `all_excluded` with nothing written; a Guest of another Household `404`; ending an Exclusion (`not_excluded` the second time); ending the Household Invitation ends its Exclusions and re-inviting starts clean; "added after the Invitation" shown only with Exclusions, cleared by review (`not_flagged` after); the seed's one Exclusion; no name in log lines.
- Individual Invitations (#172, same file): one Guest alone; `already_invited`, `excluded` and `individually_invited`, each writing nothing; an earlier Individual Invitation shown also covered and surviving the Household Invitation's end; ending one (`not_invited` after); twice changes nothing; another Household's Guest `404`; the seed's one; no name in log lines.
- Inviters (#175, same file): read a Circle Household's Invitations (no Staff Note, cost, booking or ID Proof fields), `404` outside the Circle with none of its data, the fixed `403` on every write, a reach change (granting then revoking Reach every Household) applies on the next request, a Coordinator `403`.
- `api/tests/test_invitations_bulk.py` (#173): the seed's Muhurtham counts equal the resolver's; unknown Ceremony `404`; a bulk invite by Side previews then applies exactly that (one `invitation_added` each, `invited_how` `bulk`); already-invited skipped and listed; bulk uninvite ends Exclusions; a stale preview `409` with nothing changed; a token only for its maker and only once; per-field `422`; an Inviter granted Manage Invitations without Reach every Household never counts, lists, previews or touches a Household outside their Circle; the Household list's `not_invited` filter and `not_invited_anywhere`; no name in log lines.
- `api/tests/test_invitation_overrides.py` (#176): the three kinds are registered; overriding sets the value through the module, the Admin's write is `409 overridden` with no history written, the reason never reaches an Admin; lifting makes it editable and the override history keeps the earlier value; an overridden Exclusion blocks its end and the Household Invitation's end; an overridden Individual Invitation is locked; an override breaking a rule is refused; bulk skips overridden Households. Spec 1.2's registry contract test (`test_overrides.py`) runs over the three kinds.
- `api/tests/test_default_invitations.py` (#174): Acceptance through the queue invites to the Default Invitation Ceremony (how and history); an Admin's direct create too; a failing apply fails the Acceptance (still Proposed); turning off ends nothing and later Acceptances get none; "invite existing" previews then applies within reach; bad bodies `422`, unknown Ceremony `404`, Inviter `403`.
- `api/tests/test_invitation_resolver.py`: table-driven truth table where the single-Guest, per-Household and per-Ceremony forms must agree: invited; not invited; Guest added later by staff; Guest added by the Household (origin `household`); removed Guest; removed Household; Proposed Household; Ceremony no longer listed; Invitation ended; excluded Guest; Guest added later despite others' Exclusions; Exclusion ended; invited alone (source `individual`); a Household-added Guest never gets an Individual Invitation; Individual then Household Invitation ended; Individual Invitation ended. Three set-ups write directly (no endpoint exists yet), each marked in the test. Also the seed's Reception and Muhurtham Invitations.
- `api/tests/cross_household.py`: every route here in `STAFF_CATALOGUE` (the probing Inviter is granted Manage Invitations too).
- `api/tests/test_seed.py`: seed Invitations deterministic; `test_migrations.py`: `0024` is expand, forward-only.
- `web/src/HouseholdInvitations.test.tsx` and `web/e2e/households.e2e.ts` (invite to the Haldi, end after the confirmation); screenshots `household-invitations`, `household-invitation-end`, `household-exclusions`, `household-individual-invitation`, `circle-household` (the Inviter's read-only block), `ceremony-invited`, `ceremony-invited-preview`; `web/src/CeremonyInvited.test.tsx` and `web/e2e/ceremonies.e2e.ts` (bulk invite of one home city after a preview). The three Exclusion routes' live probe answers `409` (the probing Inviter's Household has one Guest), which proves the request got past the reach check.

## Known issues

- Overriding an Exclusion or an Individual Invitation has no button on the Household screen yet: the Super Admin uses `POST /api/overrides` (and lifts from the Overrides screen).

- The web bulk form offers Side, Home city and "invited to no Ceremony"; the Proposer filter (`proposer_id`) and picking Households by hand (`household_ids`) are API-only for now.
- An unused preview row stays in `invitation_previews` (ids and filters only); nothing cleans them up yet.
