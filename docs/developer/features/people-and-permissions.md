# People and Permissions

**What it does:** staff become Users with one Role; a single access check answers "may this User do this Permission?"; every route declares what it needs, and a test fails the build if one doesn't. The Super Admin adds people.

Spec 1.1 (issue #10). Decisions: [ADR-001](../../adr/001-backend-and-rbac.md), [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md). Sign-in and Sessions belong to [staff-sign-in.md](staff-sign-in.md).

Each ticket of the spec appends its own section under **Sections added by later tickets**; keep the rest stable.

## How it works

### Data (migration `0003`, phase `expand`, no downgrade; the first of Spec 1.1's three: `0004` adds grant history, `0005` the Enter RSVPs tables)

- `users.reports_to uuid` (nullable, references `users`): the Admin an Inviter reports to. Nothing writes it yet (ticket #83).
- `grants`: `id`, `user_id`, `permission` (a registry name), `scope jsonb` (null, `"all"`, or a list of opaque identifiers such as hotel ids), `grantor_id`, `note`, `source` (`direct` or `request`), `granted_at`, `revoked_at`, `revoked_by`. A revoked grant keeps its row (history); the access check ignores rows with `revoked_at`.

### Modules (`api/src/wedding_api/`)

- `permissions.py`: the **registry**. `register(name, group, description, grantable_by, takes_scope, default_roles)`; `REGISTRY` maps names to `Permission`. A later slice registers its Permissions at import, in this file, beside its feature's description. `grantable_by=()` means never granted (only the Super Admin has it, e.g. `manage_people`). Spec 2.2 #127 adds `accept_households` (Admin default) and `accept_for_anyone` (never a default; only the Super Admin grants it); they are not `household_scoped` (that means accepted-Household reach): their reach is **proposal reach** (see [proposals-and-circles.md](proposals-and-circles.md)). There is **no Super Admin Override entry**, and `register` refuses a name containing "override". No Role other than the Super Admin carries a cost Permission, Bulk Send, Approve Travel & Stay, View ID Proofs, View Health Notes, Manage Setup, View Developer Docs, Enter RSVPs or `manage_people` by default; Admin, Inviter and Coordinator carry only their everyday abilities (`manage_households`, `import_households`, `propose_households`, `view_day`, ...). **Import Households** (`import_households`, group Households, Admin default, grantable by the Super Admin only) gates every `/api/imports` route (Spec 2.3, [bulk-import.md](bulk-import.md)).
- `access.py`: **the one staff access check**. `Access(engine).may(user, permission, scope=None)` and `.effective_permissions(user)`. Effective = Role default bundle + live grants; the Super Admin holds every registered Permission (including ones registered later) with no rows. It reads `users` and `grants` on every call: nothing is cached, so a grant, revocation, Role change or deactivation applies on the next request. A scoped Permission checked with a scope holds if a grant's scope is `"all"` or lists it; checked without a scope it holds if any live grant exists. The Magic Link check is separate: `magic_links.link_scope` ([magic-links.md](magic-links.md)).
- `route_policy.py`: `require(permission, scope=None)` is the FastAPI dependency every staff route uses (`user=require("manage_people")`). Signed out: bare `401` (same as `/api/auth/me`). Signed in without it: `403` with the fixed body `{"error": "forbidden", "message": "You don't have permission to do this."}`, and a `permission refused` log event (level `warning`, fields `user`, `permission`, `route` with the route template) and nothing else ([logging-and-alarms.md](logging-and-alarms.md)). The lists `PUBLIC`, `MAGIC_LINK` and `SIGNED_IN_ONLY` name the routes that deliberately need no Permission. `MAGIC_LINK` is in use since #155: `GET /api/link` is its first entry; each route listed there must take `magic_links.link_scope`, a route taking it must be listed, and each needs a cross-Household catalogue entry ([magic-links.md](magic-links.md)). `undeclared_routes(app)` is the inventory: it must return `[]` (a test runs it on the real app), and it reports both Magic Link mistakes.
- `people.py`: the People endpoints, mounted in `app.py` with one `include_router` line. `permissions.ASSIGNABLE_ROLES` is the one list of Roles the app may give; `super_admin` is never in it.
- Shared route helpers in `route_policy.py`: `signed_in_user(request)` (401 if nobody), `refuse(request, user, permission)` (the one logged fixed 403) and `parse_uuid`. `require`, the grant routes, `rsvp_access` and `my_access` all use them.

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
2. Put `user=require("<name>")` on the route. A route that needs nothing is added to `PUBLIC` or `SIGNED_IN_ONLY` in `route_policy.py`, in the same change. A route reached with a Magic Link goes in `MAGIC_LINK`, takes `Depends(link_scope)` and gets a cross-Household catalogue entry ([magic-links.md](magic-links.md#the-cross-household-test-catalogue)).
3. Add a test that a User without it gets `403` and no data. The inventory test fails the build otherwise.
4. A Permission about Households is registered `household_scoped=True`; its routes use `require_household` (one Household) or join `access.reach(user, name).clause()` (lists), and get a staff cross-Household catalogue entry. See [Household reach](#household-reach-spec-22-126).

## Tests

`api/tests/test_people.py` (shared sign-in fixtures in `api/tests/staff_harness.py`): all through the HTTP API against real PostgreSQL with the fake email provider and the seed wedding; the access module is never called directly.

- adding an Admin: welcome email, that Admin signs in; unique email whatever the capitals; the Super Admin Role (and Guest, unknown) refused; invalid input refused without echo;
- Admin, Inviter, Coordinator get `403` (fixed body) on every People endpoint, signed-out callers get a bare `401`, and a deactivated person's live Session is refused on the next request;
- the Super Admin holds every registered Permission without a grant row, including one registered by the test; the registry has no override entry; no other Role carries a sensitive Permission; each Role has only its own everyday abilities;
- a grant applies on the very next request and a revoked grant is ignored; scoped grants hold only for their scope (grant rows are set up in SQL here, as no grant endpoint exists until #84);
- the route inventory fails for a route that declares nothing, passes real routes, and walks router-included routes;
- refused checks log user id, Permission and route template only (read from the logging module's real output), and the known seed User's name and email (and a new person's) never appear in a log line.

`test_migrations.py` proves `0003` upgrades from `0002` and is expand-only.

## Why some routes are SIGNED_IN_ONLY

Grant, revoke and the two Enter RSVPs asking routes need no one Permission: who may grant a Permission is per Permission, and the registry's `grantable_by` (read by `grants.grantable_by`) is the check, kept in that one place. Asking for Enter RSVPs depends on the Super Admin's stored rules. These handlers therefore decide by Role through the registry, still answer an unauthorised caller with the fixed `403` (and the same `403`, whatever name they send, for a Permission name that isn't registered: only the Super Admin is told `not_grantable`), and are listed in `SIGNED_IN_ONLY` so the inventory test stays honest. See the 2026-12-19 amendment to [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md). The docs site's area, by contrast, is decided by effective Permissions alone (`docs_pass.docs_area`).

## Decisions kept, on purpose

- **A Role change ends all of the person's Sessions** (`role-changed`), so the new Role's screens and Permissions apply from a fresh sign-in. A reporting-Admin change doesn't.
- **The Docs Pass lasts up to 15 minutes after View Developer Docs is revoked** (ADR-028): the signed cookie isn't re-checked until it expires.
- A person is never their own reporting Admin (`check_reporting_admin` refuses it, e.g. an Admin with no Inviters changed to Inviter).

## Known issues

- The inventory relies on `effective_route_contexts()` of FastAPI's lazily included routers (FastAPI 0.16x); if an upgrade changes that, `test_the_inventory_walks_routes_added_through_routers_too` fails loudly.
- Fixed (#148): logging used the standard `logging` module with ids only, scrubbed by convention. Every log call now goes through the central logging module ([logging-and-alarms.md](logging-and-alarms.md)), which masks unknown fields and personal-data shapes, and a suite-wide test fails the run if a seed person's details reach any log line. The events keep their names (`permission refused`, `permission granted`, `person added`, …); the Enter RSVPs decision line is now `enter rsvps request decided` with `outcome`.

## Sections added by later tickets

(Role changes and the Inviter's reporting Admin, deactivation, grants and Enter RSVPs, My access and View Developer Docs are appended here by their tickets.)

### Grants: granting and revoking Permissions (ticket #84)

**What it does:** the Super Admin gives and takes away the Permissions only they may give (`grantable_by` in the registry) to any active staff person, whatever their Role, with an optional note of up to 200 characters. Admins, Inviters and Coordinators can't. Ticket #85 (Admin grants View ID Proofs) and #86 (an approved Enter RSVPs request grants) reuse the same service.

**Data (migration `0004`, phase `expand`).** `grants.revoke_note text` (why it was revoked), `grants.request_id uuid` (the Enter RSVPs request an approval granted from; null for direct grants; #86 creates that table and may add the foreign key), and a unique index `grants_one_live` on `(user_id, permission) WHERE revoked_at IS NULL`: one live grant of a Permission per person (scoped ones too: to change a scope, revoke and grant again). A revoked row stays forever (history); nothing deletes grants.

**Modules.**

- `grants.py` is the one place a Permission is given or taken away. `grant(conn, person_id=, permission=, grantor=, scope=None, note=None, source="direct", request_id=None)` and `revoke(conn, grant_id=, revoker=, note=None)` take an open connection and never commit, so #86 can approve a request and grant in the same transaction (`source="request"` requires `request_id`, `"direct"` forbids it; the request's reason goes in `note`). They raise `GrantError(code, status)` and write nothing on refusal. `grantable_by(permission, role)` is the check, read from the registry. Refusals: `not_grantable` (unknown name, anything containing "override", or `grantable_by=()` such as `manage_people`), `forbidden` 403 (the grantor's Role is not in `grantable_by`, or anyone but the Super Admin granting to themselves), `scope_not_allowed` / `invalid_scope` (a scope only for Permissions that take one: `"all"` or a non-empty list of ids; default `"all"`), `person_not_found` 404, `person_not_active` 409, `holds_everything` (the Super Admin), `already_held_by_role` 409, `already_granted` 409; revoking: `grant_not_found` 404, `already_revoked` 409, `super_admin_permissions_fixed` (the Super Admin's Permissions can't be revoked), `forbidden` 403.
- Reading, in the same file: `person_access` / `people_access` (what each active person holds and why: `super_admin`, `role_default`, `granted`, `via_request`), `holders` (per Permission) and `history` (a grant event and, if revoked, a revoke event, newest first). These mirror `Access`; a test checks each person's view equals what `/api/my-access` says they hold.
- `grants_routes.py`: the endpoints, mounted in `app.py` with one line. New registry entry `manage_permissions` (never granted): needed to read the views.

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `GET /api/access/permissions` | `manage_permissions` | The Permissions the Super Admin may grant: name, group, description, scope, Role defaults. Never contains Super Admin Override. |
| `GET /api/access/people?q=&role=&permission=` | `manage_permissions` | Search by name or email, filter by Role and by Permission held; each person with the names they hold. `422` for an unknown Role or Permission. |
| `GET /api/access/people/{id}` | `manage_permissions` | One person's holdings with source, note, grantor and `grant_id` (to revoke). `404` unknown. |
| `GET /api/access/holders?permission=` | `manage_permissions` | Per Permission: who holds it and why. |
| `GET /api/access/history?person=&permission=` | `manage_permissions` | Every grant and revocation: who, what, when, note, source, `request_id`. |
| `POST /api/access/people/{id}/grants` | signed in; `grantable_by` decides | `{permission, scope?, note?}` → `201` the grant. |
| `POST /api/access/grants/{id}/revoke` | signed in; `grantable_by` decides | `{note?}` → `200` the revoked grant. |

The two POST routes are in `SIGNED_IN_ONLY` in `route_policy.py` because who may do which depends on the Permission (the registry), not on one Permission. Both log ids and the Permission name only. Every grant applies on the person's next request, with no re-login, because `Access` reads the database each time.

**Docs site.** `docs_area(role, permissions)` (`docs_pass.py`) gives the `all` area to anyone whose effective Permissions include `view_developer_docs` (the Super Admin holds every Permission); `auth.py` passes `Access.effective_permissions(user)`. The areas themselves did not change, so the edge function and its vectors are untouched.

**Web.** `web/src/Access.tsx` (`AccessPanel`, under the staff list on `/people`): Who holds what lists the individually granted kind (no Role carries them by default); People (search, Role and Permission filters, tap a person to see what they hold and why, revoke with a note, grant with a note), Who holds what, History. Screenshot routes `access-person`, `access-holders`, `access-history`.

**Seed.** `seed_grants.py` adds four invented example grants ([seed-data.md](seed-data.md)).

**Tests.** `api/tests/test_grants.py` (HTTP API, real PostgreSQL): grant applies on the next request; every Super Admin-only Permission to every Role and revoked; revoked rows kept and re-grant allowed; duplicates, unknown, deactivated, Super Admin, never-granted, Override names refused; scope rules; note rules; Admin, Inviter and Coordinator get `403` on every grant and revoke route and `403` with no data on every view, signed-out `401`; an Admin-grantable test Permission can be granted to others but never to oneself; views agree with `/api/my-access`; search and filters; history; View Developer Docs gives the `all` pass and revocation takes it away; the seed examples; logs carry no names or notes. `test_migrations.py` covers `0004`.

**Known issues.** A person's open Docs Pass keeps its area for up to 15 minutes after a revocation. Changing a scoped grant's scope is revoke-then-grant. The People tab's staff list (from #81) and the Access list are separate lists.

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


### Enter RSVPs rules and requests (ticket #86)

Enter RSVPs is the one Permission whose Role defaults and askers the Super Admin configures, so it has stored rules and a request flow instead of a registry default. Migration `0005` (expand, no downgrade) adds the tables; the previous API version ignores them.

**Data**
- `enter_rsvps_rules`: one row (`id = 1`): `default_roles text[]` (`admin`, `inviter` since migration `0055`, ADR-022; created empty in `0005`. `0055` set it only where it was empty and `updated_by` null, that is, the Super Admin had never saved the rules: no history is kept, and `updated_by` is set by a change to the default or requester Roles alike, so after either one the default stays as it was), `requester_roles text[]` (initially `admin`, `inviter`), `updated_at`, `updated_by`.
- `enter_rsvps_requester_people`: named people who may ask whatever their Role.
- `enter_rsvps_requests`: `requester_id`, `reason` (max 200 characters, becomes the grant's note), `status` (`requested`, `approved`, `declined`), `requested_at`, `decided_by`, `decided_at`, `decision_note`. A partial unique index allows one `requested` row per person, so a double tap or a race cannot create two. Nothing is deleted. `grants.request_id` now has a foreign key to this table (every existing row is null).

**Modules**
- `role_defaults.py`: `default_roles_map(conn)` is the one place that says which Roles hold a Permission by default: the registry's `default_roles`, except `enter_rsvps`, which comes from `enter_rsvps_rules`. `access.py`, `grants.py` (already-held check, holders, history) and `my_access.py` all ask it, so a rule change applies on the next request and the registry's value for `enter_rsvps` is never consulted. A new setting-driven Permission gets its own branch in `default_roles_map`.
- `rsvp_access.py`: the service and router (mounted in `app.py`).

**Endpoints**

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `GET /api/rsvp-access/rules` | `manage_permissions` | `{default_roles, requester_roles, requester_people: [{id, name, role}]}` |
| `PUT /api/rsvp-access/rules` | `manage_permissions` | Any of the three keys; a key not sent is unchanged. `422` for a Role that is not admin, inviter or coordinator, or a person who is unknown, deactivated or the Super Admin. |
| `GET /api/rsvp-access/requests[?status=]` | `manage_permissions` | The queue, waiting first then newest: each with `person {id, name, role}`, `reason`, `status`, `decision_note`, `decided_by`. |
| `POST /api/rsvp-access/requests/{id}/approve` | `manage_permissions` | Optional `{note}`. In one transaction: `grants.grant(..., source="request", request_id=id, note=<the reason>)`, then the request becomes `approved`. A refusal from the grant (the person was deactivated or now holds it by Role: `409`) rolls the decision back. `409 already_decided`, `404 request_not_found`. |
| `POST /api/rsvp-access/requests/{id}/decline` | `manage_permissions` | Optional `{note}` (max 200) the requester sees. Grants nothing. |
| `GET /api/rsvp-access/mine` | signed in (`SIGNED_IN_ONLY`) | The caller only: `{may_ask, in_rules, holds, request}` where `request` is their latest. `may_ask` is false while they hold it or a request waits. |
| `POST /api/rsvp-access/requests` | signed in (`SIGNED_IN_ONLY`) | `{reason}`. Eligibility is the rules, checked in the handler: outside them `403`; already holds it `409 already_holds`; one waiting `409 request_pending`; blank reason `422`. A declined person, or one whose approved grant was later revoked, may ask again. |

**Revoking.** A granted or approved-by-request holder is revoked with the existing `POST /api/access/grants/{id}/revoke` (same note, same history; the request stays `approved` as the record of the decision, and the person may ask again). A Role-default holder has no grant to revoke, and the spec says a Role default cannot be removed from one person, so the mechanism is the rule: the Super Admin takes the Role out of `default_roles` (`PUT /api/rsvp-access/rules`), which removes it from everyone with that Role on their next request. To let one person of that Role keep it, grant it to them directly after taking the Role out (a direct grant is allowed once the Role no longer holds it).

**Web:** `web/src/RsvpAccess.tsx`: `RsvpRequestCard` on My access (`/my-access`; the ask form and Requested / Approved / Declined status with the decline note; hidden from people outside the rules) and `RsvpAccessAdmin` at `/rsvp-access` (Super Admin, linked from Home): the queue with Approve and Decline, the two rules, and who holds it with Revoke. Screenshot route `rsvp-access`.

**Tests:** `api/tests/test_rsvp_access.py` (rules read and change and apply at once, validation, ask / pending / outside the rules / already holds / signed out, approve grants once with source and reason in the history, decline grants nothing and shows the note, ask again, a failed grant rolls the decision back, revoke for default, granted and approved-by-request holders, and that no one but the Super Admin reads the queue or decides, and `mine` never shows another person's request); `web/src/RsvpAccess.test.tsx`; `web/e2e/rsvp-access.e2e.ts`.

**Known issues:** rule changes are not listed in the grant history (only grants and revocations are); a request already waiting stays in the queue if its person later falls outside the rules, and can still be approved. Nobody is emailed about a decision: the requester sees it on My access.

### Admins grant View ID Proofs (ticket #85)

**What it does:** an Admin (or the Super Admin) grants and revokes View ID Proofs, for `"all"` hotels or a list of hotel identifiers (`takes_scope`; the ID Proofs slice enforces the scope per hotel). No migration and no new rule in `grants.py`: the `view_id_proofs` registry entry already has `grantable_by=(super_admin, admin)` and the shared routes (`POST /api/access/people/{id}/grants`, `POST /api/access/grants/{id}/revoke`) decide by it. So an Admin cannot grant it to themselves (`403`, the Super Admin alone may self-grant), cannot grant or revoke any other Permission (`403`), may revoke any View ID Proofs grant whoever made it, and every action lands in `history` (the Super Admin sees it under Access). Inviters and Coordinators get `403`. Holding it by grant doesn't let a holder grant it onwards. Admins never hold `manage_permissions`, so the Super Admin's `/api/access` reads stay `403` for them.

**Admin reads (`directory_routes.py`, one `include_router` line in `app.py`).** Both need `view_staff_directory` (an Admin Role default; the Super Admin holds it too):

| Method and path | Notes |
| :-- | :-- |
| `GET /api/directory/staff` | `{people: [{id, name, role, reports_to, reports_to_name}]}`, active people only. No email. |
| `GET /api/directory/id-proof-holders` | `{permission: "view_id_proofs", holders: [{grant_id, person_id, name, role, scope, note, granted_by, granted_at}]}`: live grants of active people (the Super Admin holds it implicitly and isn't listed). `grant_id` is what the Admin revokes with. |

Both are fixed queries that can only name `view_id_proofs`; a test puts notes on cost, Approve Travel & Stay, Health Notes and Bulk Send grants and checks they never appear in either body.

**Web.** `web/src/IdProofs.tsx` at `/id-proofs` (linked from Home for Admin and Super Admin): holders with Revoke, a Give form (person, all or chosen hotels, note) that offers neither oneself, the Super Admin nor existing holders, and the directory; `NoPermission` on `403`. Screenshot route `id-proofs`.

**Tests.** `api/tests/test_admin_id_proofs.py` (HTTP API, real PostgreSQL): Admin and Super Admin grant (all and chosen hotels, scope validation); self-grant refused; every other Permission refused for an Admin; Inviter and Coordinator refused to grant or revoke; revoking another's grant and the history entry; an Admin can't revoke other Permissions; the `/api/access` reads stay `403` for Admins; both directory views for Admin, with the leak test, `403` for Inviters and Coordinators, `401` signed out; route inventory. `web/e2e/id-proofs.e2e.ts`.

**Known issues.** Hotel identifiers are free text until the Setup slice provides hotels; the API stores whatever non-empty strings it gets. Changing a scope is revoke then grant.

**Super Admin Override (Spec 1.2, #133).** A person's View ID Proofs is the first value in the Override registry. `grants.grant` and `grants.revoke` ask the override lock check (`override_lock.check`, via `grants.OVERRIDABLE`) after their Permission check, so for anyone but the Super Admin a grant or revocation of View ID Proofs for an overridden person is `409 {"error": "overridden", "message": "The Super Admin set this. Only they can change it."}` and nothing changes. Both directory reads add `override: {since} | null` per person (never the reason), and the screen shows the shared marker and hides Give and Revoke for them. Details: [super-admin-override.md](super-admin-override.md).


### Setup Permissions (Spec 3.1)

- **`set_ceremony_kind_city`** (group Setup, #182): change a Ceremony Kind's default city. `grantable_by=()` and in no Role's bundle, so only the Super Admin holds it (like `manage_settings`); a grant naming it is `400 not_grantable`. Guards `PATCH /api/ceremony-kinds/{kind}` and `GET /api/ceremony-kinds/history`; a Manage Setup holder is refused with the fixed `403`. See [Ceremonies](ceremonies.md).
- **`delete_ceremony_asset_files`** (group Setup, #179): delete a Ceremony Asset's file for good (links already sent stop working within the hour). `grantable_by=()` and in no Role's bundle, so only the Super Admin holds it; a grant naming it is `400 not_grantable`. Guards `POST /api/ceremonies/{id}/assets/{asset_id}/delete-file`; an Admin holding Manage Invitations gets the fixed `403`. See [Ceremony Assets](ceremony-assets.md).
- **`propose_schedule_change`** (group Setup, #184): propose a Schedule Change and see the ones waiting. Admin Role default; grantable by the Super Admin.
- **`confirm_schedule_change`** (group Setup, #184): confirm (and, with #186, decline) Schedule Changes and remove Ceremonies. `grantable_by=()`: only the Super Admin.
- **`manage_hot_periods`** (group Setup, #185): add, change, switch off and delete Hot Periods, and retry one whose schedule is not in place. Admin Role default (so Admins hold it with no grant); grantable by the Super Admin, who also holds it as always. Guards every `/api/hot-periods` route. See [Hot Periods](hot-periods.md).
- **`require_any(*names)`** (`route_policy.py`, #184): a dependency that passes when the person holds **any one** of the named Permissions, else `401` / the fixed `403`, logging the refusal with the **first** name like `require` does. It sets `required_permission` (the first name) and `required_permissions`, so the route inventory counts it as declared. Used for "any Admin or anyone holding Manage Setup": `require_any("propose_schedule_change", "manage_setup")`.

### Manage Headcounts (Spec 6c.1, #300)

**`manage_headcounts`** (group Headcounts): add, rename and remove Headcount Items and see each one's Proposed Headcount (counts only). Admin Role default; grantable by the Super Admin, who also holds it as always. Guards every Headcount route. See [Headcounts](headcounts.md).

### Handle Deletion Requests (Spec 4.1, #212)

**`handle_deletion_requests`** (group Guests): see, log and close Deletion Requests. `grantable_by=()` and in no Role's bundle, so only the Super Admin holds it; a grant naming it is `400 not_grantable`. Guards every `/api/deletion-requests` route ([privacy-and-consent.md](privacy-and-consent.md#deletion-requests-deletion_requestspy-212)).

### Edit Translations and Edit Legal Translations (Spec 4.2, #167)

Two Permissions in the group **Guests' languages**, registered in `permissions.py`:

- `record_attendance` (Spec 4.3, #199): see who is coming and record attendance on a Household's behalf. Group RSVPs, Household-scoped, registry default Roles Admin and Inviter, never Coordinator. The RSVP routes accept it or `enter_rsvps` ([rsvp.md](rsvp.md#staff-routes-199)).
- `enter_rsvps`: record attendance, ages, minors' details and Health Notes on a Household's behalf, and see its travel, stay and transfer answers. There is no staff route or screen to enter those three; that comes with #203 (its Role default is a stored rule, above).
- `request_assistance` (Spec 4.3, #200): see stay answers, Travel Legs, Transfer Needs and Assistance Request states on the staff RSVP panel (as `enter_rsvps` does). Group RSVPs, Household-scoped, registry default Role Admin. On its own it shows no attendance answers. It writes nothing: there is no staff route or screen for travel, stay or transfer answers; entering them on a Guest's behalf (ADR-022) comes with #203 ([rsvp.md](rsvp.md#stay-window-stay-need-and-assistance-requests-200)).
- `edit_translations`: correct translations on the translation edit screen ([translations.md](translations.md#the-translation-edit-screen)). Registry default Roles Admin, Inviter and Coordinator, but, as for Enter RSVPs, the **stored rule decides**: `edit_translations_rules` (one row, migration `0013`, `default_roles` initially `{admin,inviter,coordinator}`, limited to those three by a check constraint), read by `role_defaults.default_roles_map`, so the one access check, the grants service and My access all follow it. `GET`/`PUT /api/staff/translation-rules` (`manage_permissions`, i.e. the Super Admin) read and change it; `422 unknown_role` for anything else. A Role default is never removed from one person: to take it from someone, take their Role out and grant it to whoever keeps it (a direct grant is allowed once the Role no longer holds it; `already_held_by_role` otherwise).
- `edit_legal_translations`: needed as well to correct, revert or retry a catalogue string marked `legal` (Privacy Notice and consent wording, Spec 4.1). In no Role's default; `grantable_by` the Super Admin only. A refusal is the fixed `403`, logged naming `edit_legal_translations`.

Tests: `api/tests/test_translation_edit.py` (registration and defaults, every staff Role may correct by default, signed out `401` on every route, taking a Role out gives its people the fixed `403`, a revoked grant takes it from one person, only `manage_permissions` changes the rule, legal strings); `test_people.py` and `test_my_access.py` now expect `edit_translations` in the Inviter and Coordinator bundles.


### Household reach (Spec 2.2, #126)

The one access check also answers **for a Household**. A Permission registered `household_scoped=True` (`manage_households`, `fix_contacts`, `bulk_send`, `enter_rsvps`, `record_attendance`, among others) holds only for the Households within the person's **Reach**: every accepted Household with **Reach every Household** (`reach_every_household`, Admin Role default, granted only by the Super Admin), otherwise their Circle. `access.may(user, name, household=H)` checks one; `access.reach(user, name)` returns a `Reach` whose `clause(alias)` callers join into their query. `route_policy.require_household(name)` answers `404 not_found` outside reach, exactly like a missing Household, and logs `household refused` with ids only. Read fresh on every request. Details, data and tests: [proposals-and-circles.md](proposals-and-circles.md#household-reach-126). `access.household_reach(user)` gives the same Reach whatever the Permission, for routes whose Permissions must not widen what a person sees: the Health Notes routes use it for Enter RSVPs (Household-scoped) and View Health Notes (not), answering `404` outside it and logging `guest refused` ([health-notes.md](health-notes.md#permissions-and-access-checks), Spec 2.4).
