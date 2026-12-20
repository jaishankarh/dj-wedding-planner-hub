# Super Admin settings

**What it does:** stores, validates and serves the planning rules the Super Admin sets: the **Household Size Cap**, the **Age Group** bands and **Invitation Quotas** (with each proposing Role's **Default Quota**). It is the only place later specs read them from. **Enforcement lives with the features:** Spec 2.1 refuses a Guest beyond the Size Cap and derives Age Groups, Spec 2.2 counts Households against Quotas, Spec 2.3 rejects Bulk Import rows over Quota.

Spec 1.2 (issue #11), tickets #132 (Size Cap), #135 (Age Group bands), #137 (Quotas). Decisions: [ADR-009](../../adr/009-planning-proposals-and-quotas.md) (Quotas, Size Cap, "reductions remove nobody"), [ADR-001](../../adr/001-backend-and-rbac.md), [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md), [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md) (the Size Cap counts everyone).

## How it works

### Data (migration `0006`, phase `expand`, no downgrade)

- `planning_settings`: one row (`id = 1`, like `enter_rsvps_rules`): `household_size_cap` (1–50, default 8; a `CHECK` backs the service's validation), `updated_at`, `updated_by`. The migration inserts the defaults, so every environment (production included) has them without seeding.
- `settings_history`: append-only, never updated or deleted: `setting` (a name such as `size_cap`), `person_id` (the person a per-person setting concerns, else null), `old_value`, `new_value` (integers; null means "none"), `changed_by`, `changed_at`. One row per value that actually changed, written in the same transaction as the change.

### Module (`api/src/wedding_api/planning_settings.py`)

The service later specs call. Each function takes an open connection and reads the database every time (nothing cached), so a change applies on the very next request:

| Call | Answers |
| :-- | :-- |
| `size_cap(conn)` | the current Household Size Cap (Spec 2.1: Household Link, Admin edits and Bulk Import all enforce this one number) |

Writes go through `change(conn, Changes, by)`, which validates (never the routes), records the history and raises `SettingsError(code)` (HTTP `422`) changing nothing. `history(conn, setting=, person_id=)` reads the history newest first.

### Endpoints

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `GET /api/planning-rules` | signed in (`SIGNED_IN_ONLY`) | `{size_cap}`: the rules every staff person works within. No Quotas, no personal data. |
| `GET /api/settings` | `manage_settings` | every setting. |
| `PUT /api/settings` | `manage_settings` | any of `{size_cap}`; answers with every setting. `422 size_cap_out_of_range`. Saving the same value records nothing. |
| `GET /api/settings/history` | `manage_settings` | `{changes: [{setting, setting_label, person, old, new, by, at}]}`, newest first; `?setting=`, `?person=<id>`. |

### Permissions and access checks

- **`manage_settings`** (group Settings) is registered with `grantable_by=()`: never granted, in no Role's bundle, so only the Super Admin holds it (like `manage_people`). A grant naming it gets `400 not_grantable` for the Super Admin and the fixed `403` for anyone else.
- `GET /api/planning-rules` is listed in `SIGNED_IN_ONLY` (route inventory).
- Logs: `settings changed settings=<names> by=<id>` and the standard refusal line. Never values of personal settings, names or emails.

### Web

- `web/src/Settings.tsx` at `/settings` (Super Admin; **Settings** on Home): the Size Cap form, with a warning when the number typed is lower than the current one ("doesn't remove anyone"), and the settings history. `NoPermission` on `403`. Screenshot route `settings`.
- `PlanningRules` (same file) on My access for everyone: the Size Cap, read-only. Screenshot route `planning-rules` (signed in as a Coordinator; `as` in `web/e2e/routes.ts` signs the screenshot in as another seeded person).

## Tests

`api/tests/test_planning_settings.py` (HTTP API, real PostgreSQL, seed wedding; the module is never called directly):

- a fresh migrate (no seed) has Size Cap 8;
- the Super Admin changes it and an Admin's next read sees it; out of range (0, -1, 51, 1000) is `422 size_cap_out_of_range` with nothing changed and no history; 1 and 50 are allowed;
- every change is in the history with who, old and new; saving the same value adds nothing;
- `manage_settings` is never grantable and in no Role's bundle; a grant naming it is refused;
- Admin, Inviter and Coordinator get the fixed `403` on every settings route, nothing changes; signed out `401` everywhere; every Role reads the planning rules and the body never mentions a Quota;
- logs carry ids and setting names only; the Known Seed Staff person never appears.

Web: `web/src/Settings.test.tsx` (screen, warning, refusal text, `NoPermission`, Planning rules on My access) and `web/e2e/settings.e2e.ts` (change the Size Cap, history, a Coordinator sees the new number and is refused Settings).

## Known issues

- Nothing enforces the Size Cap yet: Households arrive with Spec 2.1.
