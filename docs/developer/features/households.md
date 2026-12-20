# Households

**What it does:** Admins and the Super Admin keep the wedding's list of Households and their Guests: add a Household (name, default Side, Preferred Language, Preferred Channel, home city) with its Guests, find it by Household or Guest name, filter by Side and Language, open it, edit it and add or rename Guests. Every change goes into the **Household history** in the same transaction.

Spec 2.1 (issue #13). This page describes ticket #134, the thin slice; #136 (Contacts) and #138 (Guest details and removal) append their sections below. Decisions: [ADR-006](../../adr/006-guest-list-bulk-import.md), [ADR-009](../../adr/009-planning-proposals-and-quotas.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md), [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md), [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md). The access check and route policy are in [people-and-permissions.md](people-and-permissions.md).

## How it works

### Data (migration `0006`, phase `expand`, no downgrade)

One migration creates the whole of Spec 2.1's data model, so #136 and #138 need no migration. Enumerations are `text` with check constraints (a later spec widens one with an expand migration). Nothing is deleted: removal is `removed_at` / `removed_by`.

| Table | Columns | Notes |
| :-- | :-- | :-- |
| `households` | `id`, `name` (1–200), `default_side` (`bride`, `groom`), `preferred_language` (`en`, `kn`, `ta`, `hi`; default `en`), `preferred_channel` (`email`, `whatsapp`, `signal`, `telegram`, `hand_delivery`, `post`, or null), `home_city` (≤ 100), `created_by`, `created_at`, `updated_at`, `removed_at`, `removed_by` | Spec 2.2's #126 adds planning status and Proposer here. |
| `contacts` | `id`, `kind` (`phone`, `email`, `postal`), `value` (E.164 phone or lower-case email; null for postal), `apps` (`whatsapp`, `signal`, `telegram`; phones only), `address_lines`, `city`, `pin` (6 digits; postal only), `created_by`, `created_at` | Unique index on `(kind, value)` for phone and email: one Contact per value wedding-wide. Postal is not de-duplicated. A value never changes. Used from #136. |
| `household_contacts` | `id`, `household_id`, `contact_id`, `owner_guest_id` (null: the Household's), `created_by`, timestamps, `removed_at`, `removed_by` | One live link per Household and Contact. Used from #136. |
| `guests` | `id`, `household_id`, `name` (1–200), `side`, `diet` (`veg`, `non_veg`, `jain`, null = not answered), `food_needs` (`no_sugar`, `low_salt`, `satvik`, `vegan`), `access_needs` (`wheelchair`, `no_stairs`, `walking_help`), `birth_date`, `stated_age` (0–120; at most one of the two), `staff_note` (≤ 200), `origin` (`staff`, `household`), `added_by`, `details_entered_by` / `_how` / `_at`, timestamps, `removed_at`, `removed_by` | #134 writes name, Side, origin `staff`, `added_by`. Health Notes are not here (Spec 2.4). |
| `household_history` | `id`, `seq` (identity, the order), `household_id`, `guest_id`, `contact_id`, `actor_id` (a User; null for a seeded entry before a Super Admin exists), `how` (`app`, `phone`, `in_person`, `family_list`), `action`, `changes` (`{field: {old, new}}`), `at` | Append-only. A database record, not a log. |

### Modules (`api/src/wedding_api/`)

- `households.py`, **the Households module**, the only writer of these tables (seed steps aside). `Households(engine, clock)` with `create`, `get`, `search`, `update`, `add_guest`, `update_guest`, `history`. Each write is one transaction that locks the Household row (`_lock_household`: `FOR UPDATE`, live only, else `NotFound`) and appends one history row per change through `_record` (a create with Guests writes `household_created` plus one `guest_added` each; an edit that changes nothing writes nothing). Bodies are dicts validated here; a bad field raises `Invalid({field: code})`, never with the value. Later tickets add their methods here and call `_record`; Specs 2.2–2.4 and 4.3 call this module and never write the tables.
- `households_routes.py`: the endpoints, mounted in `app.py`. Logs ids and counts only (`household created id=… guests=… by=…`).
- `seed_households.py`: the seed step (see [seed-data.md](seed-data.md)).

### Endpoints (all under `/api`, staff Session, JSON, ids are UUIDs)

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `POST /households` | `manage_households` | `{name, default_side, preferred_language?, preferred_channel?, home_city?, how?, guests?: [{name, side?}]}`. Guests without a Side take `default_side`. `201` with the Household. |
| `GET /households` | `manage_households` | `q` (Household or live Guest name, any case; `%` and `_` are literal), `side` (default Side or any live Guest's Side), `language`, `limit` (1–200, default 50), `offset`. `{households: [{id, name, default_side, preferred_language, preferred_channel, home_city, guest_count, sides: {bride, groom}, warnings}], total}`, by name. Removed Households excluded. |
| `GET /households/{household_id}` | `manage_households` | `{id, name, default_side, preferred_language, preferred_channel, home_city, created_at, removed, guests: [{id, name, side, diet, food_needs, access_needs, staff_note, origin}], contacts: [], warnings: []}`. Guests by name; removed Guests left out. |
| `PATCH /households/{household_id}` | `manage_households` | Any of the five fields, and `how`. `preferred_channel: null` and a blank `home_city` clear them. Changing `default_side` never changes existing Guests. |
| `POST /households/{household_id}/guests` | `manage_households` | `{name, side?, how?}`. `201` with the Household. |
| `PATCH /households/{household_id}/guests/{guest_id}` | `manage_households` | `{name?, side?, how?}`. #138 adds the other Guest fields. |
| `GET /households/{household_id}/history` | `manage_households` | `{entries: [{id, at, action, how, actor: {id, name} or null, guest_id, contact_id, changes}], total}`, newest first, `limit` / `offset`. Readable for a removed Household. |

Answers: `404 {"error": "not_found"}` for an unknown or malformed id, a removed Household (writes), and a Guest that isn't in the Household of the path (nothing returned or changed). `422 {"error": "invalid_request", "fields": {field: code}}` with codes such as `required`, `too_long`, `invalid_side`, `invalid_language`, `invalid_channel`, `invalid_city`, `invalid_how`, `invalid_guests`, `nothing_to_change`; a Guest in a create is `guests.<n>.<field>`. Bad paging is `422 invalid_request` without fields. `how` defaults to `app` ("typed in by me").

### Web (`web/src/Households.tsx`, labels in `householdLabels.ts`)

- `/households`: count, **Add a Household** (name, Default Side, Preferred Language, Preferred Channel, Home city, Guests one name per line), **Search Households**, **Side** and **Language** filters, the list (Guest count, Side mix, city, Channel, Language), **Show more** pages of 50.
- `/households/<id>`: the details, **Edit Household** (with **How were these details given?**), the Guests with their Side and an **Edit** form each, and **Add a Guest** (Side preset to the default).
- Home shows **Households** to people whose `/api/my-access` lists `manage_households`. A `403` shows the shared no-permission message.
- Screenshot routes `households`, `household-add`, `household-detail`, `household-edit` in `web/e2e/routes.ts` (the detail is the Known Seed Guest's Household, id `6a25e01d-5aec-539a-ab8f-5f5eb1379dea`).

## Permissions and access checks

Every route uses `require("manage_households")` (Admin Role default; the Super Admin holds it). Inviters and Coordinators get the fixed `403`, signed-out callers a bare `401`. No new Permission. The Household id is in every path so that Spec 2.2's #126 can add Household reach (`404` outside reach) as one check on it. Birth date, age and minors' details (`enter_rsvps`) arrive with #141.

## Tests

`api/tests/test_households.py`, through the HTTP API against real PostgreSQL and the seed wedding:

- create with Guests (default Side, per-Guest Side), defaults; list row shape; the Seed Cast listed and paged; search by Guest name in any case, `%` literal; Side and Language filters; bad filters refused per field;
- edit (default Side change leaves Guests alone, new Guests take the new default); one history entry per change with actor, how, old and new; a no-op edit writes none; seeded history; the Super Admin manages too;
- validation per field, no echo, nothing written;
- **access**: Inviter and Coordinator `403` on every route with the Known Seed Household unchanged; signed out `401` on every route; a deactivated Admin refused on the next request; another Household's Guest through this Household's path is `404` and both Households unchanged; unknown and malformed ids `404`; the route inventory shows all seven routes need exactly `manage_households`;
- **logs**: after calling every route with the Known Seed Guest's Household (and their name in a search and a create), none of their name, email, phone or address appears in a server log line.

`test_seed.py` covers the cast in the tables; `test_migrations.py` covers `0006` (expand, upgrades from `0005`, the database's own checks). `web/src/Households.test.tsx` and `web/e2e/households.e2e.ts` cover the screens.

## Known issues

- Search terms travel in the query string. The API writes no access log (`--no-access-log`), but anything else that logs URLs (a CloudFront access log, if ever turned on) would see Guest names. Keep such logs off or move search to a `POST` body.
- `contacts` and `warnings` are always empty until #136; Size Cap and Age Group wait for Spec 1.2 (#140, #141).
- Search is `LIKE` on lower-cased names with no index on Guest names; fine for hundreds of Households.

## Sections added by later tickets

(#136 Contacts and the history screen, #138 Guest details and removal, #140 Size Cap, #141 Age Group append here.)
