# Proposals and Circles

**What it does:** decides which Households each staff person can see and act on (**Reach**), and how a Household gets onto the guest list: put forward as a **Proposed Household**, counted against the proposer's **Invitation Quota**, accepted or rejected in an **Acceptance Queue**, and then part of its **Proposer**'s **Circle**. Spec 2.2 ([#14](https://github.com/jaishankarh/dj-wedding-planner-hub/issues/14)). Decisions: [ADR-009](../../adr/009-planning-proposals-and-quotas.md) (Quotas and Acceptance), [ADR-006](../../adr/006-guest-list-bulk-import.md) (no way round Acceptance, Bulk Import included), [ADR-001](../../adr/001-backend-and-rbac.md) and [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md) (access by Permission, never by Role name), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (the one staff access check).

Tickets: #126 Household reach in the one staff access check (this page's first section); #127 propose and the Acceptance Queue; #128 Invitation Quotas; #129 merging, splitting and joining; #130 the Inviter's Circle and Contact correction; #131 Admins manage Circles and Proposers (last section). Each adds a section below.

## Household reach (#126)

### Data (migration `0017`, phase `expand`, no downgrade)

`households` gains:

- `planning_status`: `proposed`, `accepted`, `rejected` or `withdrawn` (text with the `households_planning_status` check). Defaults to `accepted`, so the previous API version, which inserts without it, still makes accepted Households.
- `proposer_id` (a User): the person it is accepted under, whose Quota it counts against. Changed only by Change Proposer (#131).
- `accepted_at`, `accepted_by`.

Existing rows are backfilled as proposed and accepted by their creator (`created_by`). Index `households_accepted_proposer` serves the Circle query.

**Everything outside planning sees accepted Households only.** In every other spec, "Household" means an accepted one (glossary). The Households module (`households.py`) finds, lists, looks up and names as "shared with" only accepted Households; a Proposed, Rejected or Withdrawn one answers `404` on every Spec 2.1 route, even for the Super Admin.

### The one staff access check (`access.py`)

`Access` already answered "may this User do this Permission?". It now also answers it **for a Household**, and gives the set of Households as a query:

| Call | Answers |
| :-- | :-- |
| `may(user, permission, household=H)` | holds the Permission **and**, when it is Household-scoped, `H` is within their reach |
| `reach(user, permission)` | a `Reach`: every accepted Household, the person's Circle, or nothing (without the Permission); `ValueError` for a Permission that isn't Household-scoped |
| `Reach.clause(alias)` | `(SQL condition on the households row alias, parameters)` for the caller to join into its own query: never a list filtered afterwards |

**Reach** for a Household-scoped Permission:

- a holder of **Reach every Household** (`reach_every_household`, new: Admin Role default, granted only by the Super Admin) reaches every accepted Household;
- anyone else reaches their **Circle**: accepted Households whose `proposer_id` is them. `circle_sql()` is the one definition: accepted under them, or a live `circle_entries` row (Own Household, added by an Admin, #131);
- Proposed, Rejected and Withdrawn Households are in nobody's reach.

Everything is read from the database on every call: a grant, a revocation, a deactivation, an Acceptance or a Proposer change applies on the next request. Decided by Permission, never by Role name; the Super Admin holds every Permission, so reaches every accepted Household.

**Registry** (`permissions.py`): `register(..., household_scoped=True)` marks a Permission that holds only within reach. Household-scoped now: `manage_households` (Spec 2.1's routes), `fix_contacts` (Inviter default; its routes come in #130) `manage_invitations` and `send_to_circle` (Spec 3.3, [invitations.md](invitations.md)). `require_household` takes more than one Permission for a read open to several (holding any one, within reach, is enough; Spec 3.3 #175). `propose_households` is now an Admin default as well as an Inviter one. Spec 4.4 added Admin as a default holder of `send_to_circle`.

### Route policy (`route_policy.py`)

- `require_household("<permission>")` is the dependency for a route about one Household (`{household_id}` in its path): `401` signed out, the fixed `403` without the Permission, and `404 {"error": "not_found"}` when the Household is outside reach, **identical** to a Household that doesn't exist so ids can't be probed. The refusal is logged as `household refused` with `user`, `permission`, `route` (template) and `household` (id) only.
- A list or create route on a Household-scoped Permission uses `require` and passes the caller's `Reach` into the module: Spec 2.1's routes call `households.within(access.reach(user, "manage_households"))`, which limits search, reads, history and "shared with" lists by joining `Reach.clause()`.
- The route inventory (`undeclared_routes`) fails a `{household_id}` route that checks a Household-scoped Permission with plain `require`.
- `household_routes(app)` lists every route asking a Household-scoped Permission; the staff cross-Household catalogue must cover each.

### Seed

`seed_data.household_proposers(cast)` accepts the Seed Wedding's Households under several staff: the Known Seed Guest's Household (`household-001`) under `inviter-1`, the rest cycling through `admin-1`, `inviter-2`, `admin-2`, `inviter-1`, `inviter-3`, the Super Admin. `seed_households.py` writes `planning_status = 'accepted'`, `proposer_id`, `accepted_by` and `accepted_at`.

### Web

The Admin Household list (`/households`) shows **Proposer: name** on each row; the Household screen shows **Proposer**.

### Tests

- `api/tests/test_household_reach.py`: the registry (Reach every Household for Admins, Household-scoped flags, Propose Households for Admins); seed Proposers; list and read show the Proposer; an Admin's direct creation is proposed and accepted by them; an Inviter holding Manage Households lists and reads only Households accepted under them; outside reach is `404` exactly like a missing id; search by the Known Seed Guest's phone finds nothing outside reach; Admins and the Super Admin reach every accepted Household; Coordinator `403`, signed out `401`; Proposed, Rejected and Withdrawn Households are in nobody's reach and never "shared with"; granting and revoking Reach every Household, and deactivation, apply on the next request; refusal log lines carry ids only.
- `api/tests/test_staff_cross_household.py` with `STAFF_CATALOGUE` in `api/tests/cross_household.py`: every Household-scoped route, aimed by an Inviter at a Household in their Circle (the probe is live) and at the Known Seed Guest's Household (`404`, none of its data); Coordinator `403`; signed out `401`; a Household-scoped route with no entry fails the build, and so does a `{household_id}` route using plain `require`.
- `api/tests/test_migrations.py`: `0017` backfills existing Households as accepted by their creator, keeps old-style inserts accepted, refuses an unknown status.

**Adding a Household route (later specs):** register its Permission with `household_scoped=True` (or reuse one), use `require_household` (by id) or join `access.reach(...).clause()` (lists), and add a `STAFF_CATALOGUE` entry with `ids_refusal=OUTSIDE_REACH`.

### Known issues

- The reach check and the write it guards are separate statements: a Circle change between them lets one in-flight request finish. The next request is refused.

## Propose and the Acceptance Queue (#127)

### Data (migration `0018`, phase `expand`, no downgrade)

- `proposals`: one row per proposer per Proposed Household (unique on `household_id, proposer_id`): `note` (at most 500), `proposed_at`, `withdrawn_at` (the proposer's own withdrawal; null while live) and `how` (`direct`, `merged`, `joined`, `bulk_import`; #129 and Spec 2.3 use the last three).
- `planning_history`: append-only (`seq` identity): `event` (`proposed`, `merged`, `split`, `joined`, `edited`, `accepted`, `rejected`, `withdrawn`, `proposer_changed`), `actor_id`, `proposers uuid[]` (the live proposers concerned), `note`, `at`. **A Rejection's note lives here only** (no column on `households`); "when it last changed" is `max(at)` for the Household. Never deleted.
- `household_contacts.added_by_proposer` and `guests.added_by_proposer`: which proposer added each Contact link and Guest on a Proposed Household (null: not added through a proposal, or added by an acceptor). A proposer sees and edits only their own; #129 merges and splits by it.
- Existing Households are backfilled with a `direct` proposal by their Proposer and `proposed` and `accepted` history.

A Proposed Household is a `households` row with `planning_status = 'proposed'` and **no Proposer yet** (set at Acceptance, with `accepted_by` and `accepted_at`). Withdrawing sets the proposer's `withdrawn_at`; the Household becomes `withdrawn` when no live proposer is left. `rejected` is the Household's.

**Acceptance hook (Spec 3.3, #174):** `accept` calls `invitations.apply_default_invitations` inside its transaction, after the status change, so every accepted Household is invited to the Default Invitation Ceremonies, and a failure there fails the Acceptance. Spec 2.1's direct create calls it too. See [invitations.md](invitations.md#default-invitations-and-the-acceptance-hook-174).

### The Planning module (`planning.py`)

One interface; each operation checks its rules and writes its `planning_history` row in the same transaction. It writes Households, Contacts and Guests through `households.py` internals (Contact normalisation, `add_guests` and the Size Cap, `household_history`), so Spec 2.1's rules apply unchanged.

| Call | Does |
| :-- | :-- |
| `propose(actor, body, enter_rsvps, how)` | a Household with name, at least one Contact, Preferred Channel and Language, Guests and a note; `proposed` history. `422` per field (`contacts: required`), `409 household_full`, ages need Enter RSVPs |
| `edit(actor, id, body, enter_rsvps, reach=None)` | `name`/Side/Language/Channel/`note`, `add_contacts`, `remove_contacts`, `add_guests`, `update_guests`, `remove_guests`; a proposer's edit touches only what they added; with an `AcceptReach` (an acceptor's edit before deciding) anything. Never leaves no Contact. `409 not_proposed` once decided or withdrawn. `edited` history when something changed |
| `withdraw(actor, id)` | while Proposed; `withdrawn` history |
| `accept(actor, id, {proposer_id}, reach)` | the chosen Proposer must be a live proposer the acceptor may accept for (`422 proposer_id: not_a_proposer`); sets status, Proposer, `accepted_by/at`; `accepted` history. The Household is then in the Proposer's Circle |
| `reject(actor, id, {note?}, reach)` | status `rejected`, `rejected` history with the note |
| `mine`, `view_own`, `queue`, `detail`, `contact_check` | the reads below |

Quota counting (#128, below), merge, split and join (#129) and Change Proposer (#131) will be added here; Bulk Import (Spec 2.3, [bulk-import.md](bulk-import.md)) calls `propose_on`, `edit_on` and `accept_on`, the same methods on the caller's connection, with the sheet's proposer and the uploader as the one who entered it, so an import can't bypass Acceptance.

### Proposal reach (`access.py`)

Not the Circle reach above: it answers "which proposals?", read fresh on every request (a Reporting Admin change moves the queue on the next one). Exposed as SQL to join, like `reach()`:

- `proposer_reach(user)` (`ProposerReach`): Households the person has a `proposals` row on, in any status (so My proposals can show where each stands; only a Proposed, live one shows details). Needs Propose Households.
- `accept_reach(user)` (`AcceptReach`): with **Accept for Anyone** every Proposed Household with a live proposer; with **Accept Households** those with a live proposer who is the person or whose current `users.reports_to` is the person. `clause(alias, decided=True)` also includes decided ones, so a late second click is `409 not_proposed`, not `404`; `proposers_clause()` is who they may accept *for*.
- `may_propose(user, household)` and `may_accept(user, household)` answer for one Household.

`accept_households` and `accept_for_anyone` are **not** `household_scoped` (that flag means accepted-Household reach and puts a route in `STAFF_CATALOGUE`). Their routes use `route_policy.require_proposal("own" | "accept")`: `401`, the fixed `403`, or `404 {"error": "not_found"}` outside reach, identical to a missing id, logged as `household refused`. `proposal_routes(app)` lists them.

### Endpoints (`proposals_routes.py`)

| Route | Needs | |
| :-- | :-- | :-- |
| `POST /api/proposals` | Propose Households | propose; `201` with the proposer's view |
| `GET /api/proposals/mine` | Propose Households | My proposals (status Proposed, Accepted, Rejected, Withdrawn; `changed_at`; `rejection_note`) and the `notice` that nothing has been sent |
| `GET /api/proposals/contact-check?kind=&value=` | Propose Households | the live warning: `matches` of `{status, by, on, household_name}` for Proposed (live) and accepted Households sharing that phone or email; never other details |
| `GET`/`PATCH /api/proposals/{household_id}`, `POST …/withdraw` | proposer reach | own proposal; only what the caller added; Accepted/Rejected/Withdrawn show status only |
| `GET /api/acceptance-queue` | Accept Households or Accept for Anyone | oldest first by first live proposal |
| `GET`/`PATCH /api/acceptance-queue/{household_id}` | accept reach | details, every proposer with note, who added what, `history`, `earlier_rejections` (another Rejected Household sharing a phone or email), edit before deciding |
| `POST …/accept` (`{proposer_id}`), `POST …/reject` (`{note?}`) | accept reach | decide; `409 not_proposed` if already decided |

Logs: `household proposed`, `proposal edited`, `proposal withdrawn`, `household accepted`, `household rejected` with `household`, `by` (and `person`) only.

### Direct create

Spec 2.1's `households.create` (an Admin's Add a Household) also writes a `direct` proposal and `proposed` and `accepted` history for the creator, in the same transaction.

### Seed

`seed_proposals.py`: Proposed Households in each Admin's queue (`inviter-1`, `inviter-2` → `admin-1`; `inviter-3` → `admin-2`; each Admin's own) and one Rejected (with its note). See [seed-data.md](seed-data.md).

### Web

`Proposals.tsx` (My proposals `/proposals`, Propose a Household `/proposals/new` with the live Contact warning, one proposal `/proposals/<id>`) and `AcceptanceQueue.tsx` (`/acceptance-queue`, `/acceptance-queue/<id>` with one-tap Accept and Reject). Home shows the links by Permission. The acceptor's edit-before-deciding is in the API (`PATCH /api/acceptance-queue/{id}`) but has no screen yet.

### Tests

- `api/tests/test_proposals.py`: propose (normalised Contacts, validation, Size Cap, Enter RSVPs, note length), a Proposed Household invisible to every Household route and search, My proposals, edit and withdraw, the queue per Admin and for the Super Admin (oldest first), a Reporting Admin change moving the queue, accept (Circle, own proposal, chosen Proposer, Accept for Anyone granted by the Super Admin only), reject with note and propose again, the planning history, the contact check, ids-only logs (a proposal note and the Known Seed Guest never reach a line), the seed.
- `api/tests/test_proposal_access.py`: `PROPOSAL_CATALOGUE`, one entry per `require_proposal` route: the rightful caller (live probe), another proposer or another Admin (`404`, none of the data), Inviter and Coordinator (`403`), signed out (`401`), a missing id (`404` like outside reach); a proposal route with no entry fails the build.
- `api/tests/test_migrations.py`: `0018` backfill, expand, no downgrade, the constraints.
- `web/src/Proposals.test.tsx`, `web/src/AcceptanceQueue.test.tsx`.

**Adding a proposal route (later tickets):** use `require_proposal`, add a `PROPOSAL_CATALOGUE` entry.

### Known issues

- The acceptor's screen can't edit before deciding yet (the API can).

## Invitation Quotas (#128)

No migration: the Quota is Spec 1.2's setting (`planning_settings.effective_quota`: own, else the Role's default; none for Coordinators) and usage is counted from `proposals` and `households`.

### Rules

- **Usage** (in Households, never people) = the person's live proposals (`withdrawn_at` null) on `proposed` Households + `accepted` Households whose `proposer_id` is them. A merged Proposed Household counts for each live proposer until accepted, then only for the Proposer. Rejected, Withdrawn and joined proposals count nothing.
- **Refusal** `409 {"error": "over_quota", "quota", "used", "message"}` for everyone, the Super Admin included (they raise the Quota). Applies to: `propose` (adds 1), `accept` (checks the **chosen Proposer**; adds 0, because the Household already counts as Proposed, so only a Quota lowered below the count refuses), Spec 2.1's `households.create` (adds 1: no way round Quotas), and later Change Proposer (#131, new Proposer, adds 1) and Bulk Import (Spec 2.3, through `propose_on`; its preview counts the same Quota in sheet order).
- **Lowering a Quota** keeps every Household; it only blocks further proposals and Acceptances.
- **Concurrency:** `planning.check_quota(conn, person, adding)` runs inside the write's transaction and first locks the person's `users` row (`FOR UPDATE`), so two proposals at once queue and the second counts the first's committed row. Lock order is Household, then user.

### Module and endpoints

| Call | Does |
| :-- | :-- |
| `planning.usage(conn, ids)` | `{id: (proposed, accepted)}`: the one counting query |
| `planning.check_quota(conn, person, adding=1, own=True)` | the refusal; `own=False` words the message for an acceptor |
| `Planning.my_quota(person)` | `{quota, source, proposed, accepted, used}`; also `quota` in `GET /api/proposals/mine` |
| `Planning.quota_usage(user, everyone)` | the view below |

`GET /api/quota-usage` needs **Accept Households** (Admins; Inviters and Coordinators get the fixed `403`, signed out `401`). Without **Accept for Anyone** it lists the caller and the Inviters whose `reports_to` is them now (read fresh: a Reporting Admin change applies on the next request); with it (the Super Admin) every proposing person, plus `totals` and `worst_case` `{quotas, size_cap, guests}` (active proposers' Quotas × Household Size Cap). A deactivated person shows only while something of theirs still counts, and isn't in the totals. Each person: `quota`, `source`, `proposed`, `accepted`, `used`, `active`.

### Web

"Used X of Y" (`QuotaLine`, `Quotas.tsx`) on Propose a Household and My proposals; `/quota-usage` (screen `quota-usage`) from Home for Accept Households holders. The API's `message` is shown on a refusal.

### Seed

`seed_quotas.py` gives `inviter-2` a Quota of 16 (was 5), and the Super Admin 100 (the e2e tests add Households as them: at the default 20, the seeded 17 plus a few runs would hit the Quota): the seed accepts 14 Households under them and one is proposed, so 5 would start them over. Seeded state must be valid; `test_quotas.py` checks nobody starts over.

### Tests

`api/tests/test_quotas.py`: usage counts; Withdrawn and Rejected free a place; Acceptance keeps the total; over-Quota proposal refused for an Inviter, Admin and Super Admin; a refusal leaves nothing behind; lowering keeps Households; Acceptance refused after a Quota is lowered; an Admin's direct create counts and is refused; two simultaneous proposals can't both take the last place; refusal log has no names or notes; the usage view per Admin, after a Reporting Admin change, for the Super Admin (totals, worst case); seeded state valid; Inviter and Coordinator `403`, signed out `401`. Web: `Quotas.test.tsx`.
## The Inviter's Circle and Contact correction (#130)

### Data (migration `0019`, phase `expand`, no downgrade)

`contact_corrections`: `seq` (identity, for newest-first), `household_id`, `contact_id` (the Contact after the change; the removed one for a removal), `kind` (`phone`, `email`, `postal`), `action` (`fixed`: value changed and relinked, `added`, `removed`, `changed`: apps or owner only), `actor_id`, `old_value` and `new_value` (jsonb: `{"value": …}`, the postal fields, or `{"apps": …}` / `{"owner_guest_id": …}`; null for the missing side), `at`. It holds personal values, so it is read only through the access check and never logged. Rows are never changed or deleted.

### Circle view (`circle.py`)

`Circle` lists and opens Households within a `Reach` and corrects their Contacts. Every query joins `Reach.clause()`; nothing is filtered afterwards, so **the list equals what can be opened** (a removed Household is in neither). The Circle Household view is an explicit allow-list: `id`, `name`, `default_side`, `preferred_language`, `preferred_channel`, `reasons`, `guests` (`id`, `name`, `side`), `contacts`. No bookings, costs, ID Proofs, ages, diet, access needs or staff notes. Later specs (Dispatch status, RSVP status, Ceremony Updates) add their columns to `_LIST` and `view()` there, behind the same reach.

**Invitation status** ([invitation-dispatch.md](invitation-dispatch.md)): for a holder of **Send to Circle** (Household-scoped since Spec 4.4; Inviter and Admin default) each row also carries `invitation_status`, `GET /api/circle?invitation_status=not_sent` filters, and the Household view has the Send Invitation sheet and Dispatch history.

**Reasons** (`access.py`): `Reach.reasons(alias)` gives a `text[]` per Household: `accepted_under_you`, `own_household` and `added_by_admin` from `circle_reasons_sql` (next to `circle_sql`), or `every_household` for a holder of Reach every Household. The web maps codes to words (`REASON_LABELS`).

### Contact correction

`Households.add_contact`, `update_contact` and `remove_contact` take `correction=True`, which also writes the `contact_corrections` row in the same transaction. Rules, normalisation, shared Contacts, `409 already_linked` and `422` per field are Spec 2.1's, unchanged; nothing refused is recorded. `Circle` calls them only for a Household it can open (`404` otherwise). A Spec 2.1 route (an Admin's own edit) does not record a correction: it is in the Household history.

### Endpoints (`circle_routes.py`)

| Route | Needs | |
| :-- | :-- | :-- |
| `GET /api/circle` | Fix Contacts | My Circle; `limit`, `offset` |
| `GET /api/circle/{household_id}` | Fix Contacts, Household in reach | the Circle Household view |
| `POST /api/circle/{household_id}/contacts` | same | add; `201` with the view and `contact` |
| `PATCH …/contacts/{contact_id}` | same | fix; `POST …/contacts/{contact_id}/remove` removes it from this Household only |
| `GET /api/households/{household_id}/contact-corrections` | Manage Households, Household in reach | the record, newest first (Admins and the Super Admin by default) |

All use `require_household`: outside reach, a Proposed Household and a missing id answer the same `404`. Logs: `contact corrected` with `household`, `id`, `outcome`, `by` only.

### Web

`Circle.tsx` (My Circle `/circle`, Circle Household `/circle/<id>`, reusing `HouseholdContacts` with a `base` path so the same Contact forms call the Circle routes) and `ContactCorrections.tsx` (a section of the Admin Household screen). Home shows My Circle by Permission.

### Tests

- `api/tests/test_circle.py`: list and reasons, list equals openable, a Household accepted under the Inviter appears on the next request, the view's allow-list, Reach every Household, outside-Circle `404` on every route, Proposed in nobody's Circle, Coordinator `403`, signed out `401`, a second proposer of a Household accepted under someone else sees only Accepted.
- `api/tests/test_contact_corrections.py`: fix, add, remove and apps-only are recorded with old and new; Spec 2.1's rules; shared Contact fixed for this Household only; another Household's Contact `404`; the record's access; a corrected phone number and the Known Seed Guest never appear in a log line.
- `STAFF_CATALOGUE` has an entry for every route above; `api/tests/test_migrations.py` covers `0019`; `web/src/Circle.test.tsx`, `web/src/ContactCorrections.test.tsx`.

### Known issues

- The record shows an Inviter's corrections only; an Admin's own Contact edit is in the Household history.
- Two proposers on one Household (merge, #129) is simulated in tests by inserting the second `proposals` row.


## Merge, split and join (#129)

Migration: none (the `0018` tables already carry `how` merged/joined, the per-proposer `added_by_proposer` columns and the planning events).

### Rules

- **Merge** (`Planning.propose_detailed`, inside the same transaction and after the Quota check, which applies to the merging proposer): the normalised phone/email values of the new Contacts are matched (`_live_matches`) against live Contacts of `proposed` Households that still have a live proposer. Match → the proposer gets a `proposals` row `how='merged'` on the **oldest** match (a withdrawn row of theirs is revived) with their note, unmatched Contacts and Guests (a name equal ignoring case isn't added twice; Size Cap applies), and a `merged` history row. Several matches: the history note is `SEVERAL_NOTE`, which is the "several matches" flag (`flags.several_matches`). Names and postal addresses are never matched. A proposer already live on a match gets `409 already_proposed`.
- **A matched Contact is shared, not copied:** the Contact stays one link added by the first proposer; the merger is recorded in `household_history` (`action='contact_shared'`, `actor_id`=merger). Proposers see Contacts where `added_by_proposer` is them *or* they appear in a `contact_shared` row; the acceptor sees `added_by` and `also_given_by`.
- **Per-proposer views:** `view_own` returns `merged`, `proposers: [{id, name, you}]` (names only, never notes) and only their own Contacts and Guests; My proposals adds `merged` and `other_proposers` (names). The acceptor's `detail` adds `flags`, `shares_with_accepted` and per-proposer `may_accept_for` (the "Accept under" choices). Queue items carry `flags`. Reach is unchanged: a merged Household is in every relevant Admin's queue, and Accept checks the chosen Proposer against the acceptor.
- **Split** (`POST /api/acceptance-queue/{id}/split {proposer_ids}`, `201 {id}`): the chosen proposers must be live and ones the acceptor may accept for (`422 proposer_ids: not_a_proposer`), and not all of them (`all_proposers`). A new `proposed` Household is created from the old one's fields; their proposals, Contact links and Guests move (by `added_by_proposer`); `_share_after_split` keeps a shared Contact on every side that still has a party to it. `split` history on both.
- **Join** (`POST /api/acceptance-queue/{id}/join {household_id}`): the target must be one of the accepted Households sharing a phone/email (`flags.shares_accepted_household`, `shares_with_accepted`, acceptor only); every live proposer must be one the acceptor may accept for (else `409 split_first`). Each is recorded on the accepted Household as a `proposals` row `how='joined'`; the Proposed Household is closed as `withdrawn` **leaving its proposers' rows live**, which is how a join reads: `_status` shows the proposer only "Accepted" with their own household name. `joined` history on both. Quota counts only live proposals on `proposed` Households and accepted Households' Proposers, so a joined proposer counts nothing. `proposer_reach` and `accept_reach` ignore `joined` rows, so the proposer can never open the accepted Household and an Admin can't reach it through the queue. "Accept as separate" is the ordinary Accept.
- The "never merged with an accepted Household" case also shows when a proposal merges into a Proposed one: the flag is computed live from the Household's Contacts.

Routes are in `PROPOSAL_CATALOGUE` (`needs="merged"` / `"flagged"` set up the probe). Logs: `household merged`, `household split` (`household`, `new_household`, `by`), `household joined` (`household`, `joined_to`, `by`): ids only.

### Seed

`p-rao` ("Rao family"): proposed by `inviter-1`, merged by `inviter-3` (an email and a Guest), so it is in both Admins' queues.

### Tests

`api/tests/test_merge_split_join.py` (merge on phone/email in any format, never names or postal addresses, Guests, Quota counting for each proposer until accepted then only the Proposer, several matches, visibility, queues of both Admins, split, join, access and logs); `PROPOSAL_CATALOGUE` entries; web: `AcceptanceQueue.test.tsx`, `Proposals.test.tsx`.

### Known issues

- A Contact one proposer shares with another is shown as theirs, but removing it is only for whoever added it.
- Join needs all of a Household's proposers to be ones you may accept for; otherwise split first.
- There is no seeded Proposed Household flagged against an accepted one; to try Join on staging, propose a phone from an accepted seed Household (e.g. the Known Seed Guest's) as another Inviter.

## Admins manage Circles and Proposers (#131)

### Data (migration `0023`, phase `expand`, no downgrade)

- `circle_entries`: `inviter_id`, `household_id`, `kind` (`own` | `added`), `added_by`, `added_at`, `removed_at`, `removed_by` (both set together or neither). **Ended, never deleted.** Partial unique indexes: one live `own` per Inviter (`circle_entries_one_own`) and one live entry per Inviter and Household (`circle_entries_one_live`).
- `planning_history.event` gains `circle_added`, `circle_removed`, `own_household_marked` (the CHECK is widened; Change Proposer uses the existing `proposer_changed`, `proposers` = [old, new]). For the circle events `proposers` holds the Inviter.

### Rules (`circles.py`)

- **Manage Circles** (`manage_circles`, Admin default, Super Admin holds every Permission) is **not** Household-scoped: an Admin may put any accepted Household in any Circle. So its routes use plain `require` and need no `STAFF_CATALOGUE` entry; `test_circle_admin.py` has the per-route cross-person checks (Inviter and Coordinator `403`, signed out `401`).
- The Circle now has three ways in (`access.circle_sql`): `households.proposer_id = person`, a live `own` entry, a live `added` entry. Reasons `accepted_under_you`, `own_household`, `added_by_admin` (a Household can have several). Read fresh on every request, so adding, removing and Change Proposer apply on the Inviter's next request.
- Only **accepted**, not removed Households; Proposed ones answer `404`. Coordinators have no Circle (`404`). Adding or marking for a deactivated person is `409 person_inactive`; removing still works.
- Marking Own ends the person's previous Own entry (recorded `circle_removed` for that Household) and any live `added` entry for the same Household, then inserts the new one. Adding something already in the Circle (accepted under them, or a live entry) is `409 already_in_circle`; marking the current Own again `409 already_own`; removing a Household that is in the Circle only because it is accepted under them is `409 not_an_entry` (change the Proposer).
- **Change Proposer**: the new Proposer must be an active person who holds Propose Households (`422 proposer_id: not_a_proposer`), not the current one (`409 already_proposer`); `check_quota(conn, new, 1)` runs in the same transaction after locking the Household (lock order: Household, then user), refusing `409 over_quota`. Only `households.proposer_id` changes: the old proposer's `proposals` row stays as the record of who put it forward, so it still shows in their My proposals as Accepted. Quota usage follows `proposer_id`, so the old Proposer's count drops and the new one's rises at once.
- A deactivated Inviter changes nothing by itself: their waiting proposals stay in their Admin's queue (`users.reports_to` is kept) and their accepted Households stay counted until Change Proposer (tested).

### Endpoints (`circles_routes.py`, all need Manage Circles)

| Route | |
| :-- | :-- |
| `GET /api/circles` | people with a Circle (active proposers; a deactivated one while something is still theirs): `quota`, `used`, `circle_size` |
| `GET /api/circles/{person_id}` | the Circle panel: each Household with `reasons`, `entry` (`own`, `added` or null) and its `proposer` |
| `POST /api/circles/{person_id}/households` `{household_id}` | add; `201` with the panel |
| `POST /api/circles/{person_id}/households/{household_id}/remove` | end the live entry |
| `POST /api/circles/{person_id}/own` `{household_id}` | mark the Own Household |
| `POST /api/circles/households/{household_id}/proposer` `{proposer_id}` | Change Proposer (kept under `/api/circles`, so `/api/households` stays Manage Households only) |

Logs (ids only): `circle entry added`, `circle entry removed`, `own household marked` (`person`, `household`, `by`), `proposer changed` (`household`, `to`, `by`); an `over_quota` refusal logs `quota refused`.

### Seed

`seed_circles.py` (last step): `inviter-3` gets an Own Household (the first Household accepted under `admin-1`) and an entry added by `admin-1` (the first accepted under `admin-2`), with their history rows. Quotas are unaffected (usage counts the Proposer only).

### Web

`CirclesAdmin.tsx`: the **Inviters' Circles** panel on People (shown to Manage Circles holders; Admins don't get the staff list, which needs Manage People) and **Change Proposer** on the Admin Household screen. Home links it ("Inviters' Circles" for an Admin, People for the Super Admin). My Circle shows the new reasons.

### Tests

`api/tests/test_circle_admin.py` (add, remove, Own, history, Change Proposer and Quota, deactivated Inviter, access, logs), `test_migrations.py` (`0023`), `web/src/CirclesAdmin.test.tsx`.

### Known issues

- A Household's history screen shows Spec 2.1's history only; planning history events have no screen yet.
- The Change Proposer person list shows every active proposer; it doesn't hide those at their Quota (the API refuses).
