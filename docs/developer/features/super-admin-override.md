# Super Admin Override

**What it does:** one mechanism, built once, for "the Super Admin's word is final here". The Super Admin overrides a value; it becomes read-only to everyone else, shows **Set by the Super Admin** (with the date) wherever it appears, keeps the earlier value in its history, and stays that way until the Super Admin **lifts** it (the value is kept). Values that can be overridden are listed once in the **Override registry**; every route that writes such a value asks the one **override lock check**. The first value is a person's View ID Proofs grant.

Spec 1.2 (issue #11), tickets #133 (override, lock check, lift) and #139 (Overrides screen, history, the kit for later slices). Decisions: [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md) (with its 2026-12-20 amendment: `SUPER_ADMIN_ONLY`), [ADR-001](../../adr/001-backend-and-rbac.md), [ADR-005](../../adr/005-guest-uploads-and-id-security.md) (View ID Proofs), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md).

## How it works

### Data (migration `0007`, phase `expand`, no downgrade)

- `overrides`: `id`, `kind`, `target` (opaque text; a person's id for View ID Proofs), `value` and `previous_value` (jsonb), `reason` (≤ 200, Super Admin only), `set_by`, `set_at`, `changed_at`, `lifted_at`, `lifted_by`, `lift_note`. Never deleted. A partial unique index `overrides_one_live (kind, target) WHERE lifted_at IS NULL` allows one live override per value.
- `override_history`: append-only events `overridden`, `changed`, `lifted`, each with `kind`, `target`, `old_value`, `new_value`, `note` (the reason or lift note), `by_id`, `at`.

The previous API version ignores both tables; grants it writes simply have no override.

### Modules (`api/src/wedding_api/`)

- `overrides.py`: the **Override registry** (`REGISTRY`, `register(Kind(...))`) and override, change and lift. A `Kind` names: `name`, `label`, `target_label`, `describe(conn, target)` (display name, `None` if the target doesn't exist), `read(conn, target)` (the current value, read from the feature), `validate(value)` (normalised value or `OverrideError("invalid_value")`), `apply(conn, target, value, by)` (sets it **through the feature's own service** as the Super Admin, in the same transaction as the override record, so the feature's invariants and its own history still hold), `show(value)` (plain English), and `write_routes` (each `WriteRoute(method, path, when, call)` used by the registry contract test). `register` refuses a kind without write routes.
- `override_lock.py`: **the lock check**, free of imports but the logging module, so any feature service can call it: `check(conn, kind, target, actor)` raises `Overridden` for anyone but the Super Admin while a live override exists (and logs the `override refused` event with `kind`, `target` and `by`); `status(conn, kind, targets)` gives `{target: {"since": …}}` for a batch, for embedding the marker in other endpoints' responses (no reason); `OVERRIDDEN_BODY` is the fixed `409` body.
- `route_policy.py`: the fourth explicit list **`SUPER_ADMIN_ONLY`** and its dependency `require_super_admin()`: signed out `401`; anyone but the Super Admin the fixed `403` with the `permission refused` log event (`user`, `permission=super_admin_only`, `route`). The inventory counts such a route only when it is both listed and uses the dependency.

**The first kind, `view_id_proofs`.** Target: a person's id. Value: `{"held": false, "scope": null}` or `{"held": true, "scope": "all" | ["hotel-id", ...]}`. `apply` revokes the live grant (if its scope differs or the value is "not held") and grants the new one through `grants.revoke` / `grants.grant` with the note "Super Admin Override" (the reason never goes into the grant, since Admins see grant notes). The Super Admin can't be a target (`422 not_overridable`); a deactivated person can't be given it (`409 person_not_active`). `grants.OVERRIDABLE` maps the Permission to the kind, and `grants.grant` / `grants.revoke` ask the lock check after their Permission check.

### Endpoints

All `SUPER_ADMIN_ONLY`:

| Method and path | Notes |
| :-- | :-- |
| `POST /api/overrides` | `{kind, target, value, reason?}` → `201` with `{id, kind, kind_label, target, value, value_label, previous, reason, set_at, changed_at, lifted_at, lift_note}`. `409 already_overridden` (change it instead), `404 kind_not_found` / `target_not_found`, `422 invalid_value` / `not_overridable`, `422 invalid_request` for a reason over 200 characters. |
| `PUT /api/overrides/{kind}/{target}` | `{value, reason?}`: change while overridden; it stays overridden. `409 not_overridden`. |
| `POST /api/overrides/{kind}/{target}/lift` | `{note?}`: the value stays as it is. `409 not_overridden`. |
| `GET /api/overrides/kinds` | `{kinds: [{name, label, target_label}]}`: the registry. |
| `GET /api/overrides` | `{overrides: [...]}`: every live override, newest first, each with `target_name`, `current` (the feature's value now, read through the kind), `value_label`, `reason`, `set_at`, `set_by`. `?kind=`; an unknown kind `404`. |
| `GET /api/overrides/history` | `{events: [{event, kind, kind_label, target, target_name, old, new, old_label, new_label, note, by, at}]}`, newest first (200 at most). `?kind=`, `?target=`. |

Feature responses that show an overridable value carry `override: {"since": …} | null`. Today: `GET /api/directory/staff` and `GET /api/directory/id-proof-holders`. A write by anyone but the Super Admin to an overridden value answers `409 {"error": "overridden", "message": "The Super Admin set this. Only they can change it."}`, after the usual `401` / `403`.

### Web

- `web/src/OverrideMarker.tsx`: the shared **Set by the Super Admin** marker (`<OverrideMarker mark={item.override} />`, date only).
- `web/src/Overrides.tsx` at `/overrides` (Super Admin; **Overrides** on Home): live overrides with Lift (optional note) and the history filterable by kind; `NoPermission` on `403`. Screenshot route `overrides`.
- `web/src/IdProofs.tsx`: the marker on holders and directory people; for an Admin, an overridden person has no Revoke and isn't offered under Give. For the Super Admin, each directory person has **Override** (Not held / Held, all hotels / Held, chosen hotels, optional reason), or **Change** and **Lift** when overridden. Screenshot routes `id-proofs-override` (the form) and `id-proofs-admin` (an Admin's view).

### Logs

Events `override set`, `override changed`, `override lifted` and `override refused`, each with `kind`, `target` (an id) and `by` (an id), through `logs.event`. Never reasons, notes, values (hotel identifiers) or names.

## Adding an overridable value (for later slices)

Registered so far besides `view_id_proofs`: `household_invitation`, `exclusion` and `individual_invitation` (Spec 3.3 #176, [invitations.md](invitations.md#super-admin-override-176)); `attendance` (Spec 4.3 #196, [rsvp.md](rsvp.md#attendance-and-the-rsvp-module-196)), whose write route is a Magic Link route; and `headcount` (Spec 6c.1 #317, [headcounts.md](headcounts.md#revise-finalize-history-and-override-317); target the Headcount Item's id, value `{number, split}`, applying it finalizes). Approvals (Spec 6.2), bookings (6.3), Expense amounts, Payers and Split Strategies (7.1), Bearing Sides (7.3) and Exclusions (3.3) each register their own value. Never build another lock.

1. **Register the kind** in the feature's module (imported at startup, like `overrides.py` registers `view_id_proofs`): `overrides.register(overrides.Kind(name=..., label=..., target_label=..., describe=..., read=..., validate=..., apply=..., show=..., write_routes=(...), contract_actor=..., contract_target=...))`. `apply` sets the value through the feature's own service as the Super Admin (never raw SQL around the feature's rules). `write_routes` lists **every** route that writes the value, each with `when` (an override value under which that route would otherwise act) and `call(conn, target)` (its concrete path and body). `contract_actor` is the roster key of someone who may normally write it; `contract_target(conn)` a seeded target. A Magic Link route also sets `link_household(conn, target)`: the contract test then calls it with that Household's link instead of signing in.
2. **Ask the lock check** in the feature's write, after its Permission check: `override_lock.check(conn, "<kind>", target, actor)`, and answer `override_lock.Overridden` with `409` and `override_lock.OVERRIDDEN_BODY`. Put it in the service the routes share (as `grants.py` does), so no route is a side door.
3. **Embed the marker**: in every response that shows the value, add `override: override_lock.status(conn, "<kind>", targets).get(target)`; on the web, render `<OverrideMarker mark={item.override} />` and hide the edit controls from everyone but the Super Admin when it's set.
4. **The contract test runs by itself**: `test_every_registered_kinds_write_routes_refuse_others_while_overridden` in `api/tests/test_overrides.py` is parametrised over `overrides.REGISTRY`; it overrides `contract_target` with each route's `when`, calls the route as `contract_actor` and fails unless it answers `409 overridden`. Seed data must make the route otherwise succeed.
5. Docs: the feature's manual pages say the value can show **Set by the Super Admin**, and this page lists the new kind.

## Tests

`api/tests/test_overrides.py` (HTTP API, real PostgreSQL, seed wedding):

- override to held (with scope) and to not held, applied through the grant service; the Grant history shows it; Admin grant and revoke for that person then `409 overridden`, nothing changes; change keeps it overridden; one live override per value; change or lift when not overridden `409`; lift keeps the value, Admins act again, and it can be overridden again; the Super Admin's ordinary routes still work on an overridden person;
- bad targets and values (`404`, `422`) change nothing; unknown kind `404`; a reason over 200 refused;
- Admin, Inviter, Coordinator, and a person granted every grantable Permission get the fixed `403`; signed out `401`; Override is still not in the registry, not in the Super Admin's Permissions, not grantable;
- Admin responses carry the marker and date, never the reason;
- logs carry ids and kind names only: no reason, note, hotel identifier, name or email;
- `SUPER_ADMIN_ONLY`: the override routes are listed; a route using the dependency but not listed fails the inventory, as does one listed without it; such a route refuses an Admin with the fixed `403`.

- the Overrides reads (#139): kinds; live overrides with target name, current value and reason (lifted ones gone; `?kind=`; unknown kind `404`); the history newest first with earlier values, notes and who; Admin, Inviter and Coordinator get the fixed `403` on every read, signed out `401`;
- **the registry contract** (`api/tests/override_contract.py`, `contract_failures(app, kind)`): run over every registered kind, and proven to fail for a test kind whose write route skips the lock check (and pass when it asks); a kind without write routes can't be registered.

Web: `web/src/IdProofs.test.tsx` (Admin view, override, change, lift), `web/src/Overrides.test.tsx` (live list, lift with a note, history and its filter, `NoPermission`) and `web/e2e/overrides.e2e.ts` (override, an Admin sees the marker without Revoke or the reason, lift, the Admin revokes; override, review and lift on the Overrides screen, the history).

## Known issues

- An override records the value set; if the Super Admin later uses an ordinary route on the same value, the feature's current value is what screens show (read through the kind), and the override stays live until lifted.
