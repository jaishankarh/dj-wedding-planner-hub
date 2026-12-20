# Proposals and Circles

**What it does:** decides which Households each staff person can see and act on (**Reach**), and how a Household gets onto the guest list: put forward as a **Proposed Household**, counted against the proposer's **Invitation Quota**, accepted or rejected in an **Acceptance Queue**, and then part of its **Proposer**'s **Circle**. Spec 2.2 ([#14](https://github.com/jaishankarh/dj-wedding-planner-hub/issues/14)). Decisions: [ADR-009](../../adr/009-planning-proposals-and-quotas.md) (Quotas and Acceptance), [ADR-006](../../adr/006-guest-list-bulk-import.md) (no way round Acceptance, Bulk Import included), [ADR-001](../../adr/001-backend-and-rbac.md) and [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md) (access by Permission, never by Role name), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (the one staff access check).

Tickets: #126 Household reach in the one staff access check (this page's first section); #127 propose and the Acceptance Queue; #128 Invitation Quotas; #129 merging, splitting and joining; #130 the Inviter's Circle and Contact correction; #131 Admins manage Circles and Proposers. Each adds a section below.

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
- anyone else reaches their **Circle**: accepted Households whose `proposer_id` is them. `circle_sql()` is the one definition; #131 adds live Circle entries (Own Household, added by an Admin) to it;
- Proposed, Rejected and Withdrawn Households are in nobody's reach.

Everything is read from the database on every call: a grant, a revocation, a deactivation, an Acceptance or a Proposer change applies on the next request. Decided by Permission, never by Role name; the Super Admin holds every Permission, so reaches every accepted Household.

**Registry** (`permissions.py`): `register(..., household_scoped=True)` marks a Permission that holds only within reach. Household-scoped now: `manage_households` (Spec 2.1's routes) and `fix_contacts` (Inviter default; its routes come in #130). `propose_households` is now an Admin default as well as an Inviter one.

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
