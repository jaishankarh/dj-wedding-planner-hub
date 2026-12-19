# People and Permissions

**What it does:** staff become Users with one Role; a single access check answers "may this User do this Permission?"; every route declares what it needs, and a test fails the build if one doesn't. The Super Admin adds people.

Spec 1.1 (issue #10). Decisions: [ADR-001](../../adr/001-backend-and-rbac.md), [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md). Sign-in and Sessions belong to [staff-sign-in.md](staff-sign-in.md).

Each ticket of the spec appends its own section under **Sections added by later tickets**; keep the rest stable.

## How it works

### Data (migration `0003`, phase `expand`, no downgrade; the only migration of Spec 1.1)

- `users.reports_to uuid` (nullable, references `users`): the Admin an Inviter reports to. Nothing writes it yet (ticket #83).
- `grants`: `id`, `user_id`, `permission` (a registry name), `scope jsonb` (null, `"all"`, or a list of opaque identifiers such as hotel ids), `grantor_id`, `note`, `source` (`direct` or `request`), `granted_at`, `revoked_at`, `revoked_by`. A revoked grant keeps its row (history); the access check ignores rows with `revoked_at`.

### Modules (`api/src/wedding_api/`)

- `permissions.py`: the **registry**. `register(name, group, description, grantable_by, takes_scope, default_roles)`; `REGISTRY` maps names to `Permission`. A later slice registers its Permissions at import, in this file, beside its feature's description. `grantable_by=()` means never granted (only the Super Admin has it, e.g. `manage_people`). There is **no Super Admin Override entry**, and `register` refuses a name containing "override". No Role other than the Super Admin carries a cost Permission, Bulk Send, Approve Travel & Stay, View ID Proofs, View Health Notes, Manage Setup, View Developer Docs, Enter RSVPs or `manage_people` by default; Admin, Inviter and Coordinator carry only their everyday abilities (`manage_households`, `propose_households`, `view_day`, ...).
- `access.py`: **the one staff access check**. `Access(engine).may(user, permission, scope=None)` and `.effective_permissions(user)`. Effective = Role default bundle + live grants; the Super Admin holds every registered Permission (including ones registered later) with no rows. It reads `users` and `grants` on every call: nothing is cached, so a grant, revocation, Role change or deactivation applies on the next request. A scoped Permission checked with a scope holds if a grant's scope is `"all"` or lists it; checked without a scope it holds if any live grant exists. The Magic Link check is separate (Spec 0.2).
- `route_policy.py`: `require(permission, scope=None)` is the FastAPI dependency every staff route uses (`user=require("manage_people")`). Signed out: bare `401` (same as `/api/auth/me`). Signed in without it: `403` with the fixed body `{"error": "forbidden", "message": "You don't have permission to do this."}`, and a log line `permission refused user=<id> permission=<name> route=<template>` and nothing else. The lists `PUBLIC`, `MAGIC_LINK` and `SIGNED_IN_ONLY` name the routes that deliberately need no Permission. `undeclared_routes(app)` is the inventory: it must return `[]` (a test runs it on the real app).
- `people.py`: the People endpoints, mounted in `app.py` with one `include_router` line. `ASSIGNABLE_ROLES` is the one list of Roles the app may give; `super_admin` is never in it.

`create_app` puts `sessions` and `access` on `app.state`; `require` reads them from there.

### Endpoints

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `POST /api/people` | `manage_people` | `{name, email, role}`. `201` with the person and `welcome_sent`. `409 email_taken` (any capitals), `400 role_not_assignable` (Super Admin, Guest, unknown), `422 invalid_request` (blank name, bad email; nothing echoed). Sends a plain-text welcome from the `updates` email stream saying to sign in with an email code. A failed send doesn't undo the add (`welcome_sent: false`). |
| `GET /api/people` | `manage_people` | `{people: [{id, name, email, role, active, reports_to}]}`. |
| `GET /api/my-access` | signed in | `{role, permissions: [names]}`: what I hold now (the My access screen's data). |

Web: `web/src/People.tsx` at `/people` (Super Admin; linked from Home): the list and an **Add a person** form. Screenshot route `people` in `web/e2e/routes.ts`.

### Adding a Permission or a route (for later slices)

1. Register the Permission in `permissions.py` (name, group, description, who may grant, scope, default Roles).
2. Put `user=require("<name>")` on the route. A route that needs nothing is added to `PUBLIC`, `MAGIC_LINK` or `SIGNED_IN_ONLY` in `route_policy.py`, in the same change.
3. Add a test that a User without it gets `403` and no data. The inventory test fails the build otherwise.

## Tests

`api/tests/test_people.py` (shared sign-in fixtures in `api/tests/staff_harness.py`): all through the HTTP API against real PostgreSQL with the fake email provider and the seed wedding; the access module is never called directly.

- adding an Admin: welcome email, that Admin signs in; unique email whatever the capitals; the Super Admin Role (and Guest, unknown) refused; invalid input refused without echo;
- Admin, Inviter, Coordinator get `403` (fixed body) on every People endpoint, signed-out callers get a bare `401`, and a deactivated person's live Session is refused on the next request;
- the Super Admin holds every registered Permission without a grant row, including one registered by the test; the registry has no override entry; no other Role carries a sensitive Permission; each Role has only its own everyday abilities;
- a grant applies on the very next request and a revoked grant is ignored; scoped grants hold only for their scope (grant rows are set up in SQL here, as no grant endpoint exists until #84);
- the route inventory fails for a route that declares nothing, passes real routes, and walks router-included routes;
- refused checks log user id, Permission and route only, and the known seed User's name and email (and a new person's) never appear in a log line.

`test_migrations.py` proves `0003` upgrades from `0002` and is expand-only.

## Known issues

- The inventory relies on `effective_route_contexts()` of FastAPI's lazily included routers (FastAPI 0.16x); if an upgrade changes that, `test_the_inventory_walks_routes_added_through_routers_too` fails loudly.
- Logging uses the standard `logging` module with ids only; the central scrubbing logging module (ADR-021) isn't built yet, and the log test guards the rule meanwhile.

## Sections added by later tickets

(Role changes and the Inviter's reporting Admin, deactivation, grants and Enter RSVPs, My access and View Developer Docs are appended here by their tickets.)

### Manage people (ticket #83)

Code: `people_manage.py` (router, mounted from `people.py`), `check_reporting_admin` (also used by `POST /api/people`), seed step `reporting_step` in `seed.py`, web `web/src/PeopleManage.tsx`.

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `POST /api/people` | `manage_people` | Now also `inviter` (needs `reports_to`, an active Admin) and `coordinator` (no `reports_to`). |
| `PATCH /api/people/{id}` | `manage_people` | `{role?, reports_to?}`, at least one. Returns the person. A Role change ends all of the person's Sessions (`Sessions.end_all`, reason `role-changed`); a reporting-Admin change doesn't. Moving away from Inviter clears `reports_to`. Individual grants are never touched. |
| `POST /api/people/{id}/deactivate` | `manage_people` | Sets `active=false`, ends every Session (reason `deactivated`). Repeating is harmless. |
| `POST /api/people/{id}/reactivate` | `manage_people` | An Inviter needs an active reporting Admin. |

No delete route (405). Errors: `400 role_not_assignable` (Super Admin, Guest, unknown), `400 reporting_admin_required` (missing, unknown, not an Admin or inactive), `400 reporting_admin_not_applicable` (anyone but an Inviter), `409 admin_has_inviters` (an Admin with active Inviters changing Role or deactivating), `409 super_admin_fixed`, `409 reporting_admin_inactive` (reactivating an Inviter), `404 not_found`, `422 invalid_request` (empty PATCH). The target row and the Admin row are locked (`FOR UPDATE`) inside the transaction so two requests can't race past the Inviter check.

Seed: `SEED_REPORTING` gives inviter-1 and inviter-2 to admin-1, inviter-3 and the deactivated Inviter to admin-2; the step only fills a blank `reports_to`, so a re-seed keeps a reassignment.

Tests: `api/tests/test_manage_people.py` (every endpoint refused with 403 for Admin, Inviter and Coordinator and 401 signed out, with nothing changed); `web/e2e/people.e2e.ts`.

Known issues: deactivated Inviters keep their `reports_to`, so reactivating them is refused while that Admin is inactive or no longer an Admin; reassign them with PATCH first.

### My access (ticket #82)

`my_access.py` (router mounted in `app.py`; `GET /api/my-access` moved here from `people.py`). It only explains: *who holds what* still comes from `Access.effective_permissions`.

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `GET /api/my-access` | signed in | `{role, role_label, permissions: [names], held: [{name, group, description, sources, scopes?}]}`. `sources` is any of `role` (Role default bundle, or everything for the Super Admin), `granted` (`grants.source = direct`), `via_request` (`grants.source = request`). `scopes` appears only when a live grant carries one (`"all"` or a list). Only ever the caller. |
| `GET /api/role-bundles` | `manage_people` (Super Admin) | `{roles: [{role, label, permissions: [{name, group, description}]}]}` for `super_admin` (every registered Permission), `admin`, `inviter`, `coordinator`. |

Web: `web/src/MyAccess.tsx` at `/my-access` (linked from Home for everyone; Super Admin also gets the bundles, one collapsible per Role); `web/src/NoPermission.tsx` is the shared message for a 403 on a stale link (People uses it) with a link to My access. Screenshot route `my-access`.

Tests: `api/tests/test_my_access.py` (every Role sees its own Role and described Permissions; granted / via request / scoped / revoked; bundles Super Admin only; the bundle test fails if any non-Super Admin Role carries a cost Permission, Bulk Send, Approve Travel & Stay, View ID Proofs, View Health Notes, Manage Setup, View Developer Docs, `manage_people` or Enter RSVPs; signed-out 401; one person never sees another's grants), `web/src/MyAccess.test.tsx`, `web/e2e/my-access.e2e.ts`.
