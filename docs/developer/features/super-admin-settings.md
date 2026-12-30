# Super Admin settings

**What it does:** stores, validates and serves the planning rules the Super Admin sets: the **Household Size Cap**, the **Age Group** bands and **Invitation Quotas** (with each proposing Role's **Default Quota**), and the families' names for the Privacy Notice ([privacy-and-consent.md](privacy-and-consent.md)). It is the only place later specs read them from. **Enforcement lives with the features:** Spec 2.1 refuses a Guest beyond the Size Cap and derives Age Groups, Spec 2.2 counts Households against Quotas (`planning.usage`, `check_quota`), Spec 2.3 rejects Bulk Import rows over Quota.

Spec 1.2 (issue #11), tickets #132 (Size Cap), #135 (Age Group bands), #137 (Quotas). Decisions: [ADR-009](../../adr/009-planning-proposals-and-quotas.md) (Quotas, Size Cap, "reductions remove nobody"), [ADR-001](../../adr/001-backend-and-rbac.md), [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md), [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md) (the Size Cap counts everyone).

## How it works

### Data (migration `0006`, phase `expand`, no downgrade)

- `planning_settings`: one row (`id = 1`, like `enter_rsvps_rules`): `household_size_cap` (1–50, default 8; a `CHECK` backs the service's validation), `updated_at`, `updated_by`. The migration inserts the defaults, so every environment (production included) has them without seeding. Migration `0008` (#135, expand) adds `child_from` (5), `teen_from` (13), `adult_from` (18) with a `CHECK` for 1 ≤ Child from < Teen from < Adult from ≤ 25; an age below Child from is Infant. Migration `0009` (#137, expand) adds `default_quotas` (one row per proposing Role `super_admin`, `admin`, `inviter`; `quota` 0–1000, 20 each, inserted by the migration) and `person_quotas` (`user_id` primary key, `quota` 0–1000, `set_by`, `set_at`): at most one own Quota per person; clearing deletes the row and the history keeps the record.
- Migration `0050` (#208, expand) adds `planning_settings.families_names` (nullable text, 1–120); read with `families_names(conn)`.
- `settings_history`: append-only, never updated or deleted: `setting` (a name such as `size_cap`), `person_id` (the person a per-person setting concerns, else null), `old_value`, `new_value` (integers; null means "none"), `old_text`, `new_text` (text settings: the Help Number, [card-qr.md](card-qr.md), and a choice such as `sending_account`; `history()` returns the text when there is one, else the number; migration `0022`), `changed_by`, `changed_at`. One row per value that actually changed, written in the same transaction as the change.

The Headcount rates ([headcounts.md](headcounts.md)) keep their values in their own table and record changes here with `record_change`, though Admins (Manage Headcounts) may change them.

### Module (`api/src/wedding_api/planning_settings.py`)

The service later specs call. Each function takes an open connection and reads the database every time (nothing cached), so a change applies on the very next request:

| Call | Answers |
| :-- | :-- |
| `size_cap(conn)` | the current Household Size Cap (Spec 2.1: Household Link, Admin edits and Bulk Import all enforce this one number) |
| `bands(conn)` | `{child_from, teen_from, adult_from}` |
| `effective_quota(conn, person_id)` | `{"quota": n, "source": "own" \| "role_default"}`, or `None` for a Coordinator (anyone not in a proposing Role). A person's own Quota replaces the Role's Default Quota and survives a Role change between proposing Roles; while they're a Coordinator it's kept but gives `None`. For Specs 2.2 and 2.3 to refuse the same overflow. |
| `worst_case(conn)` | `{"quotas", "size_cap", "guests"}`: the sum of active proposers' effective Quotas, times the Size Cap (ADR-009). Deactivated people and non-proposers aren't counted. |
| `default_quotas(conn)`, `proposers(conn, q=, role=)` | the Default Quotas; active proposers with `quota`, `source`, `role_default`. |
| `age_group(conn, age)` | `"infant"`, `"child"`, `"teen"` or `"adult"` for a whole age in years, from the current bands (Specs 2.1, 4.3, 8.1). Age Groups are derived on read, never stored: Spec 2.1 passes the Guest's age as of the first Ceremony (or today while Date to be announced). `group_for(edges, age)` is the pure rule, for computing many Guests from one `bands()` read. |

Writes go through `change(conn, Changes, by)`, which validates (never the routes), records the history and raises `SettingsError(code)` (HTTP `422`) changing nothing. `history(conn, setting=, person_id=)` reads the history newest first.

### Endpoints

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `GET /api/planning-rules` | signed in (`SIGNED_IN_ONLY`) | `{size_cap, bands: {child_from, teen_from, adult_from}}`: the rules every staff person works within. No Quotas, no personal data. |
| `GET /api/planning-rules/age-group/{age}` | signed in (`SIGNED_IN_ONLY`) | `{age, age_group, label}`; `422 invalid_age` unless a whole number 0–130. |
| `GET /api/settings` | `manage_settings` | every setting. |
| `PUT /api/settings` | `manage_settings` | any of `{size_cap, child_from, teen_from, adult_from}` (strict whole numbers), `default_quotas: {role: n}` and `families_names` (text; `""` clears, `422 families_names_too_long` over 120); answers with every setting, including `default_quotas` and `worst_case`. Everything is validated before anything is written: `422 size_cap_out_of_range`, `no_infant_band` (Child from below 1), `adult_from_out_of_range` (above 25), `bands_out_of_order` (overlap or backwards), `quota_out_of_range` (0–1000), `not_a_proposing_role`, `invalid_request` (not a whole number). Saving the same value records nothing. |
| `GET /api/settings/quotas` | `manage_settings` | `{people: [{id, name, role, quota, source, role_default}]}`: active proposers (no Coordinators); `?q=` (part of a name), `?role=` (`super_admin`, `admin`, `inviter`; anything else `422`). |
| `PUT /api/settings/quotas/{person_id}` | `manage_settings` | `{quota}` (strict whole number): set their own Quota; answers with their effective Quota. `422 quota_out_of_range`, `422 no_quota_for_coordinators`, `404 person_not_found`. |
| `DELETE /api/settings/quotas/{person_id}` | `manage_settings` | clear it (history `new` is null); they fall back to the Role's Default Quota. Clearing when there is none records nothing. |
| `GET /api/my-quota` | signed in (`SIGNED_IN_ONLY`) | `{quota, source}` for the caller only (`null`s for a Coordinator); takes no parameter that could name anyone else. |
| `GET /api/settings/history` | `manage_settings` | `{changes: [{setting, setting_label, person, old, new, by, at}]}`, newest first; `?setting=`, `?person=<id>`. |

### Permissions and access checks

- **`manage_settings`** (group Settings) is registered with `grantable_by=()`: never granted, in no Role's bundle, so only the Super Admin holds it (like `manage_people`). A grant naming it gets `400 not_grantable` for the Super Admin and the fixed `403` for anyone else.
- `GET /api/planning-rules`, `GET /api/planning-rules/age-group/{age}` and `GET /api/my-quota` are listed in `SIGNED_IN_ONLY` (route inventory). Only the Super Admin sees anyone else's Quota.
- Logs (through `logs.event`): `settings changed` with `count` and `by`, `quota set` / `quota cleared` with `person` and `by`, and the standard `permission refused` event. Never values of personal settings, names or emails.

### Web

- `web/src/Settings.tsx` at `/settings` (Super Admin; **Settings** on Home): the **Privacy Notice details** form (families' names, with the not-ready warning), the Size Cap form, with a warning when the number typed is lower than the current one ("doesn't remove anyone"); the Age Groups form with a live "who falls where" preview; the **Invitation Quotas** section (`web/src/Quotas.tsx`: the worst case, Default Quotas, the proposer list with search and Role filter, Set Quota with a "removes no Household" warning when lowering, Use Role default); and the settings history. `NoPermission` on `403`. Screenshot routes `settings` and `settings-quota`.
- `MyQuota` (`Quotas.tsx`) on My access for proposers (hidden for Coordinators). Screenshot route `my-quota` (as an Inviter).
- `PlanningRules` (same file) on My access for everyone: the Size Cap and the bands, read-only. Screenshot route `planning-rules` (signed in as a Coordinator; `as` in `web/e2e/routes.ts` signs the screenshot in as another seeded person).

## Tests

`api/tests/test_planning_settings.py` (HTTP API, real PostgreSQL, seed wedding; the module is never called directly):

- a fresh migrate (no seed) has Size Cap 8;
- the Super Admin changes it and an Admin's next read sees it; out of range (0, -1, 51, 1000) is `422 size_cap_out_of_range` with nothing changed and no history; 1 and 50 are allowed;
- every change is in the history with who, old and new; saving the same value adds nothing;
- `manage_settings` is never grantable and in no Role's bundle; a grant naming it is refused;
- Admin, Inviter and Coordinator get the fixed `403` on every settings route, nothing changes; signed out `401` everywhere; every Role reads the planning rules and the body never mentions a Quota;
- logs carry ids and counts only; the Known Seed Staff person never appears;
- bands (#135): defaults on a fresh migrate; every Role reads them; the Age Group answer at each edge (0, 4, 5, 12, 13, 17, 18, 95) and impossible ages refused; a change applies on the next request and is in the history; each band rule refused with its code and nothing changed (not even a Size Cap sent with it); only the Super Admin changes them.

- Quotas (#137): defaults on a fresh migrate and no own Quotas there (the seed's invented ones never reach production); the proposer list (no Coordinators), Role filter and name search; Default Quota changes apply to everyone without their own and are in the history; set and clear (history names the person); range and Coordinator refusals; an own Quota survives a Role change and is ignored while a Coordinator; the worst case before and after a Size Cap change and a deactivation; lowering below use allowed; Admin, Inviter and Coordinator get the fixed `403` on every Quota route and the everyone-read has no Quotas; My Quota ignores any attempt to name someone else; signed out `401`; logs carry ids only.

Web: `web/src/Settings.test.tsx` (screen, warning, refusal text, `NoPermission`, band preview and refusals, Planning rules on My access) and `web/e2e/settings.e2e.ts` (change the Size Cap, history, a Coordinator sees the new number and is refused Settings; move the Teen band, an Inviter sees the new bands; give an Inviter their own Quota, they see it on My access, clear it).

## Known issues

- Usage is counted by `planning.usage` (Spec 2.2 #128, see proposals-and-circles); the Settings screen itself still doesn't show how many are used. See Quota usage on Home.
- Nothing enforces the Size Cap or uses the bands yet: Households, Guests and their ages arrive with Spec 2.1.
