# Households

**What it does:** Admins and the Super Admin keep the wedding's list of Households and their Guests: add a Household (name, default Side, Preferred Language, Preferred Channel, home city, an optional **Home location**) with its Guests, find it by Household or Guest name, filter by Side and Language, open it, edit it and add or rename Guests. Every change goes into the **Household history** in the same transaction.

Spec 2.1 (issue #13). This page describes ticket #134, the thin slice; #136 (Contacts, Household removal, the history screen; then, by the builder's change of 2026-12-20, postal addresses abroad and the Home location) and #138 (Guest details and removal) add their sections below. Decisions: [ADR-006](../../adr/006-guest-list-bulk-import.md), [ADR-009](../../adr/009-planning-proposals-and-quotas.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md), [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md), [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md). The access check and route policy are in [people-and-permissions.md](people-and-permissions.md).

## How it works

### Data (migration `0010`, phase `expand`, no downgrade)

One migration creates the whole of Spec 2.1's data model, so #136 and #138 need no migration. Enumerations are `text` with check constraints (a later spec widens one with an expand migration). Nothing is deleted: removal is `removed_at` / `removed_by`.

| Table | Columns | Notes |
| :-- | :-- | :-- |
| `households` | `id`, `name` (1–200), `default_side` (`bride`, `groom`), `preferred_language` (`en`, `kn`, `ta`, `hi`; default `en`), `preferred_channel` (`email`, `whatsapp`, `signal`, `telegram`, `hand_delivery`, `post`, or null), `home_city` (≤ 100), `home_lat` (`numeric(8,6)`, −90…90), `home_lng` (`numeric(9,6)`, −180…180), `created_by`, `created_at`, `updated_at`, `removed_at`, `removed_by` | The Home location is both coordinates or neither (`households_home_location_whole`). Spec 2.2's #126 adds planning status and Proposer here. |
| `contacts` | `id`, `kind` (`phone`, `email`, `postal`), `value` (E.164 phone or lower-case email; null for postal), `apps` (`whatsapp`, `signal`, `telegram`; phones only), `address_lines`, `city`, `postal_code` (upper case, ≤ 12 of `A–Z 0–9 space -`; null allowed abroad), `country` (ISO 3166-1 alpha-2; required for postal), `created_by`, `created_at` | Unique index on `(kind, value)` for phone and email: one Contact per value wedding-wide. Postal is not de-duplicated; `contacts_india_pin` makes an `IN` address carry a 6-digit PIN not starting `0`. A value never changes. Used from #136. |
| `household_contacts` | `id`, `household_id`, `contact_id`, `owner_guest_id` (null: the Household's), `created_by`, timestamps, `removed_at`, `removed_by` | One live link per Household and Contact. Used from #136. |
| `guests` | `id`, `household_id`, `name` (1–200), `side`, `diet` (`veg`, `non_veg`, `jain`, null = not answered), `food_needs` (`no_sugar`, `low_salt`, `satvik`, `vegan`), `access_needs` (`wheelchair`, `no_stairs`, `walking_help`), `birth_date`, `stated_age` (0–120; at most one of the two), `staff_note` (≤ 200), `origin` (`staff`, `household`), `added_by`, `details_entered_by` / `_how` / `_at`, timestamps, `removed_at`, `removed_by` | #134 writes name, Side, origin `staff`, `added_by`. Health Notes are not here (Spec 2.4). |
| `household_history` | `id`, `seq` (identity, the order), `household_id`, `guest_id`, `contact_id`, `actor_id` (a User; null for a seeded entry before a Super Admin exists), `how` (`app`, `phone`, `in_person`, `family_list`), `action`, `changes` (`{field: {old, new}}`), `at` | Append-only. A database record, not a log. |

### Modules (`api/src/wedding_api/`)

- `households.py`, **the Households module**, the only writer of these tables (seed steps aside). `Households(engine, clock)` with `create`, `get`, `search`, `update`, `add_guest`, `update_guest`, `history` (#136 and #138 add more below). Each write is one transaction that locks the Household row (`_lock_household`: `FOR UPDATE`, live only, else `NotFound`) and appends one history row per change through `_record` (a create with Guests writes `household_created` plus one `guest_added` each; an edit that changes nothing writes nothing). Bodies are dicts validated here; a bad field raises `Invalid({field: code})`, never with the value. Later tickets add their methods here and call `_record`; Specs 2.2–2.4 and 4.3 call this module and never write the tables.
- `households_routes.py`: the endpoints, mounted in `app.py`. Logs ids and counts only (`household created id=… guests=… by=…`).
- `seed_households.py`: the seed step (see [seed-data.md](seed-data.md)).

### Endpoints (all under `/api`, staff Session, JSON, ids are UUIDs)

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `POST /households` | `manage_households` | `{name, default_side, preferred_language?, preferred_channel?, home_city?, how?, guests?: [{name, side?}]}`. Guests without a Side take `default_side`. `201` with the Household. |
| `GET /households` | `manage_households` | `q` (Household or live Guest name, any case; `%` and `_` are literal), `side` (default Side or any live Guest's Side), `language`, `limit` (1–200, default 50), `offset`. `{households: [{id, name, default_side, preferred_language, preferred_channel, home_city, guest_count, sides: {bride, groom}, warnings}], total}`, by name. Removed Households excluded. |
| `GET /households/{household_id}` | `manage_households` | `{id, name, default_side, preferred_language, preferred_channel, home_city, created_at, removed, guests: [{id, name, side, diet, food_needs, access_needs, staff_note, origin}], contacts, warnings}` (Contacts and warnings: see #136 below). Guests by name; removed Guests left out. A removed Household still answers, with `removed: true`. |
| `PATCH /households/{household_id}` | `manage_households` | Any of the five fields, and `how`. `preferred_channel: null` and a blank `home_city` clear them. Changing `default_side` never changes existing Guests. |
| `POST /households/{household_id}/guests` | `manage_households` | `{name, side?, how?}` plus the #138 details. `201` with the Household. |
| `PATCH /households/{household_id}/guests/{guest_id}` | `manage_households` | `{name?, side?, how?}` and, from #138, `diet?`, `food_needs?`, `access_needs?`, `staff_note?` (see below). |
| `GET /households/{household_id}/history` | `manage_households` | `{entries: [{id, at, action, how, actor: {id, name} or null, guest_id, contact_id, changes}], total}`, newest first, `limit` / `offset`. Readable for a removed Household. |

Answers: `404 {"error": "not_found"}` for an unknown or malformed id, a removed Household (writes), and a Guest that isn't in the Household of the path (nothing returned or changed). `422 {"error": "invalid_request", "fields": {field: code}}` with codes such as `required`, `too_long`, `invalid_side`, `invalid_language`, `invalid_channel`, `invalid_city`, `invalid_how`, `invalid_guests`, `nothing_to_change`; a Guest in a create is `guests.<n>.<field>`. Bad paging is `422 invalid_request` without fields. `how` defaults to `app` ("typed in by me").

### Web (`web/src/Households.tsx`, labels in `householdLabels.ts`)

- `/households`: count, **Add a Household** (name, Default Side, Preferred Language, Preferred Channel, Home city, Guests one name per line), **Search Households**, **Side** and **Language** filters, the list (Guest count, Side mix, city, Channel, Language), **Show more** pages of 50.
- `/households/<id>`: the details, **Edit Household** (with **How were these details given?**), the Guests with their Side and an **Edit** form each, and **Add a Guest** (Side preset to the default).
- Home shows **Households** to people whose `/api/my-access` lists `manage_households`. A `403` shows the shared no-permission message.
- Screenshot routes `households`, `household-add`, `household-detail`, `household-edit` in `web/e2e/routes.ts` (the detail is the Known Seed Guest's Household, id `6a25e01d-5aec-539a-ab8f-5f5eb1379dea`).

## Permissions and access checks

Every route uses `require("manage_households")` (Admin Role default; the Super Admin holds it). Inviters and Coordinators get the fixed `403`, signed-out callers a bare `401`. No new Permission. The Household id is in every path so that Spec 2.2's #126 can add Household reach (`404` outside reach) as one check on it. Birth date, age and minors' details also need `enter_rsvps` (#140, below).

## Tests

`api/tests/test_households.py`, through the HTTP API against real PostgreSQL and the seed wedding:

- create with Guests (default Side, per-Guest Side), defaults; list row shape; the Seed Cast listed and paged; search by Guest name in any case, `%` literal; Side and Language filters; bad filters refused per field;
- edit (default Side change leaves Guests alone, new Guests take the new default); one history entry per change with actor, how, old and new; a no-op edit writes none; seeded history; the Super Admin manages too;
- validation per field, no echo, nothing written;
- **access**: Inviter and Coordinator `403` on every route with the Known Seed Household unchanged; signed out `401` on every route; a deactivated Admin refused on the next request; another Household's Guest through this Household's path is `404` and both Households unchanged; unknown and malformed ids `404`; the route inventory shows every Households route (twelve from #138) needs exactly `manage_households`;
- **logs**: after calling every route with the Known Seed Guest's Household (and their name in a search and a create), none of their name, email, phone or address, nor a Home location or a postal address abroad (accepted or refused), appears in a server log line.

`test_seed.py` covers the cast in the tables; `test_migrations.py` covers `0010` (expand, upgrades from `0009`, the database's own checks). `web/src/Households.test.tsx` and `web/e2e/households.e2e.ts` cover the screens.

## Known issues

- Search terms travel in the query string. The API writes no access log (`--no-access-log`), but anything else that logs URLs (a CloudFront access log, if ever turned on) would see Guest names. Keep such logs off or move search to a `POST` body.
- Search is `LIKE` on lower-cased names with no index on Guest names; fine for hundreds of Households.

## Sections added by later tickets

### The Household Size Cap (#141)

**What it does**: one capacity check, `Households.require_room(conn, household_id, count)`, answers "may this Household take `count` more Guests?". It **locks the Household row** (`FOR UPDATE`) for the rest of the transaction, counts every live Guest (`removed_at IS NULL`, Infants and every Age Group included), reads the live cap through `planning_settings.size_cap(conn)` (Spec 1.2's one reader, never a copy) and raises `HouseholdFull(size_cap, guest_count)` (a `Conflict`, `409 household_full` with `{"error", "size_cap", "guest_count"}`) when `live + count > cap`. It binds every Role, the Super Admin too: there is no bypass argument.

**The contract for Specs 2.3 (Bulk Import) and 4.3 (Household Link)**: Guests are added only through `Households.add_guests(conn, household_id, actor_id, how, guests, now)`, which runs `require_room(len(guests))` and then inserts each Guest with its `guest_added` history entry, all in the caller's transaction (`create` and `add_guest` use it too). Pass Guests already validated by `_guest_values`; catch `HouseholdFull` (or `Conflict`) and show the numbers. Never `INSERT INTO guests` anywhere else. A batch of N is checked as N at once, so a refused batch adds none of its Guests. `create` checks its N Guests against a Household with none; an over-size create rolls the whole Household back.

**Lowering the cap removes nobody**: `over_size_cap` appears in `warnings` on `get()` and on list rows (`OVER_CAP_SQL`: live Guests above the live cap), and `GET /api/households?over_cap=true|false` filters on it (`422 invalid_over_cap` otherwise). Raising the cap clears it and allows additions again. Both are read live, so there is nothing to recompute.

**Seed**: the last Household of the cast is filled to exactly the default cap of 8 with `seed_data.full_household_guests` (no random draws and outside the `Cast`, so the fingerprint tests hold).

**Tests**: `test_household_size_cap.py` (refused at the cap for Admin and Super Admin; the last place fits; Infants count; removed Guests don't; create over the cap rolls back; lowering flags and filters, raising re-allows; the public check; **two real threads on separate connections at cap − 1 give exactly one success**; a refused add writes nothing to another Household). `test_households.py` now includes the `over_cap` filter in its Inviter, Coordinator and signed-out refusals. Web: `HouseholdSizeCap.test.tsx`.

**Known issues (#141)**: the check runs when Guests are added, never when the cap is lowered, so a Household can sit over the cap until someone removes a Guest (by design). Moving a Guest between Households doesn't exist yet; when it does it must call `require_room` on the receiving Household.

### Contacts, the Preferred Channel warning, Household removal and the history screen (#136)

No migration: `contacts` and `household_contacts` are `0010`'s.

**Normalisation** (`contact_normalise.py`, pure; Bulk Import (Spec 2.3) and the Card QR (Spec 5.1) reuse it). Each function returns the stored spelling or raises `InvalidContact({field: code})` without the value.

| Function | Rule | Code |
| :-- | :-- | :-- |
| `normalise_phone(raw)` | Spaces, dashes, dots and brackets ignored; `00` read as `+`. 10 digits, 11 with a leading `0`, or 12 starting `91` → `+91` + the 10 digits (never starting `0`). Otherwise a `+` country code and 8–15 digits in all; `+91` needs exactly 10 more. | `value: invalid_phone` |
| `normalise_email(raw)` | Trimmed, lower-cased, `local@domain.tld`, at most 254 characters. | `value: invalid_email` |
| `normalise_postal(lines, city, postal_code, country=None)` | Lines trimmed (blank lines dropped, ≤ 300), city trimmed (≤ 100). `country` trimmed and upper-cased, one of the 249 ISO 3166-1 alpha-2 codes (`COUNTRIES`); not given (null) is `IN`. In India the postal code is a PIN: 6 digits not starting `0` (spaces allowed, removed). Elsewhere it is optional (blank or null is none) and free-form: spaces collapsed, upper-cased, at most 12 letters, digits, spaces or dashes. Returns `{address_lines, city, postal_code, country}`. | `address_lines`/`city`: `required`, `too_long`; `postal_code: invalid_pin` (India) or `invalid_postal_code` (abroad); `country: invalid_country` |

**Home location** (`home_location.py`, pure, no network call): `parse_home_location(raw) -> (lat, lng)`, rounded to 6 places (about 10 cm). It takes typed coordinates (`12.9716, 77.5946`, comma or space between), a Google Maps long link, or `{lat, lng}` numbers (what Spec 6.1's place search will pass). In a link the place's pin `!3d<lat>!4d<lng>` wins, then a `q=`, `query=`, `ll=`, `destination=` or `center=` parameter (URL-decoded), then the map's centre `@<lat>,<lng>`. Raises `InvalidLocation(code)`, never with the value:

| Code | When |
| :-- | :-- |
| `maps_short_link` | `maps.app.goo.gl/…`, `goo.gl/…` or `g.co/…`: the coordinates sit behind a redirect, and following it would mean fetching the link, which the app never does (no Google call before Spec 6.1). The screen asks for the long link from the address bar or the coordinates. |
| `invalid_location` | No coordinates found (a place name, a link without a pin, blank, longer than 2000 characters, not a string or `{lat, lng}` of numbers). |
| `location_out_of_range` | Latitude beyond ±90 or longitude beyond ±180. |

**Households module** (`households.py`) gains `add_contact`, `update_contact`, `remove_contact`, `remove` (the Household) and `lookup(kind, raw_value)`, the **contact lookup** (`[{id, name}]` of live Households with a live link to that phone or email, typed any way; Specs 2.2, 5.1 and 5.3 call it). Rules:

- A phone or email is one `contacts` row wedding-wide. Adding links it with `INSERT … ON CONFLICT (kind, value) DO NOTHING` then `SELECT … FOR UPDATE`, so two Households adding the same value at once share one row. A postal address is always a new row. A phone's `apps` belong to the number: linking an existing phone adds any newly ticked apps (never removes); `PATCH` with `apps` sets them for everyone who shares it. A new phone defaults to `["whatsapp"]`.
- **Correcting** (`PATCH` with `value`, or any postal field) never changes a row: it links the new value's Contact (existing or new, keeping apps and owner) and unlinks the old link (`removed_at`), in this Household only. One `contact_corrected` entry with `contact_id`, the value fields and any app or owner change, written against the new Contact. Without a value change, `contact_changed` (apps, `owner_guest_id`).
- **Removing** sets the link's `removed_at` / `removed_by`; the Contact row stays (history refers to it) and other Households keep their links. It can be linked again later.
- `owner_guest_id` must be a live Guest of this Household (`422 invalid_owner` otherwise); `null` is the Household's. #140 adds "and an adult" (`minor_cannot_own_contact`) in `_check_owner`. When a Guest is removed (#138), the links they own get `owner_guest_id = null` with a `contact_changed` entry each.
- **Warnings**: `UNREACHABLE_SQL` (one SQL fragment on alias `h`) is true when the Preferred Channel is Email with no live email, Post/Courier with no postal, or WhatsApp/Signal/Telegram with no live phone carrying that app. Hand Delivery and no Channel never warn. Used by `get` (`warnings`), `search` (each row's `warnings`, and the `unreachable` filter).
- **Search** `q` also matches a live linked Contact: an email (normalised, exact), or a phone when `q` is `+`/digits/separators with 4+ digits (exact normalised value, or the digits anywhere in the E.164 value, so `4321` finds "ends 4321").
- **Household removal** (`remove`): `removed_at` / `removed_by` and one `household_removed` entry (`removed: false → true`). Then: out of lists, search and lookup, and of other Households' `shared_with`; every write is `404`; `GET` still answers with `removed: true`; history readable.

**Endpoints** (all `manage_households`, Household id in the path):

| Method and path | Body | Answer |
| :-- | :-- | :-- |
| `GET /households?…&unreachable=true\|false` | | as before; `unreachable` filters on the warning (`422 invalid_unreachable` otherwise). Rows carry `warnings`. |
| `GET /households/{id}` | | `home_location: {lat, lng}` or null; `contacts: [{id, kind, value, apps, address_lines, city, postal_code, country, owner_guest_id, shared_with: [{id, name}]}]` (phones, emails, then postal; by value) and `warnings` (`unreachable_on_preferred_channel`). |
| `POST /households`, `PATCH /households/{id}` | `home_location?`: a pasted Maps link or typed `"lat, lng"` (a string), `{lat, lng}`, or null / blank to clear it | Stored as `home_lat` / `home_lng`; the history records `home_location: {old, new}` as `{lat, lng}` pins (or null). Setting the same pin again writes no entry. `422 home_location`: `maps_short_link`, `invalid_location`, `location_out_of_range`. Not in the list rows. |
| `POST /households/{id}/remove` | `{how?}` | `200` with the Household (`removed: true`); `409 {"error": "already_removed"}`; `404` unknown. |
| `POST /households/{id}/contacts` | `{kind, value}` (phone, email) or `{kind: "postal", address_lines, city, postal_code, country?}` (country defaults to `IN`); `apps?` (phone only), `owner_guest_id?`, `how?` | `201` with the Household plus `contact` (the linked one, with `shared_with`); `409 {"error": "already_linked"}` if this Household has it; `422` codes `invalid_kind`, `invalid_phone`, `invalid_email`, `required`, `too_long`, `invalid_pin`, `invalid_postal_code`, `invalid_country`, `invalid_apps`, `invalid_owner`, `invalid_how`. |
| `PATCH /households/{id}/contacts/{contact_id}` | any of `value` / postal fields (`address_lines`, `city`, `postal_code`, `country`; the others are kept, so changing only the country to one abroad keeps a PIN as its postal code), `apps`, `owner_guest_id` (null: the Household's), `how` | `200` with the Household; `409 already_linked` if the corrected value is already here; `422 nothing_to_change` for an empty body. |
| `POST /households/{id}/contacts/{contact_id}/remove` | `{how?}` | `200` with the Household. |

A Contact not linked (live) to the Household in the path is `404 not_found`, exactly like an unknown id, and nothing changes. Routes log `contact added household=… contact=… kind=… shared=n by=…` (ids, kind and a count only), `contact changed`, `contact removed`, `household removed`.

**Web**: `HouseholdContacts.tsx` (the Contacts section: list with apps, owner and "Also a Contact of N other Households: …"; **Add a Contact** with WhatsApp ticked by default; **Correct**; **Remove** with a confirm), the warning banner (`role=status`) and **Remove Household** (confirm, then back to the list) on the detail screen, **Only those that can't be reached** and a **Can't be reached** badge on the list, and `HouseholdHistory.tsx` at `/households/<id>/history` (newest first, who · how, when, fields old → new in words; ids hidden; **Show more**). Shared bits are in `householdUi.tsx` (styles, `Link`, `Select`) and `householdLabels.ts` (labels, `formatPhone`, `problemOf`, `mapsUrl`, `formatLocation`). A postal address has a **Country** select (`countries.ts`: the same 249 codes as the API, a test keeps them equal; names from the browser's `Intl.DisplayNames`; India first and default) and a **PIN code** field for India or a **Postal code** field abroad; it shows as "lines, city code" plus the country's name when not India. The add and edit Household forms have **Home location** (paste a Maps long link or type coordinates; empty clears it); the detail screen shows it as **Open in Maps ↗** (`https://www.google.com/maps/search/?api=1&query=<lat>,<lng>`, a plain link: the app itself calls nothing) with the coordinates, or "Not given". The history shows countries by name and pins as `lat, lng`. Screenshot routes: `household-contact-correct`, `household-contact-add-abroad` (uses the routes' `select` step), `household-remove`, `household-history`.

**Seed**: `seed_data.household_contacts(cast)` (same `DETAILS_RANDOM_SEED` stream, drawn after every Household's details; postal addresses are `IN`, plus one address abroad drawn after every Guest detail) and `seed_data.home_locations(cast)` (drawn last); see [seed-data.md](seed-data.md).

**Tests**: `test_contact_normalise.py` (table-driven: one number in eight spellings, foreign numbers, refusals without echo, emails in any case, postal per field, addresses abroad and their refusals, the web's country list equal to the API's); `test_home_location.py` (table-driven: typed coordinates and every link form give the pin, `!3d!4d` over `@`, any point on earth, short links, no coordinates, out of range, `{lat, lng}`); `test_households.py` (Home location on create, set/changed/cleared by edit with history old → new, refusals on create and edit without echo); `test_household_contacts.py` (add each kind, five spellings → one Contact, `already_linked`, foreign numbers, refusals per field with nothing written, a postal address abroad (with and without a postal code) and moved abroad by a correction, bad postal codes and countries, shared Contacts reported and correcting/removing in one Household leaving the other alone, correcting onto another Household's value, apps/owner/postal changes, search by phone any format and email any case, the warning per Channel appearing and clearing plus Hand Delivery and the filter, history entries with actor/how/changes, Household removal, another Household's Contact through this path `404` and unchanged, another Household's Guest as owner refused, the lookup); `test_households.py` covered all eleven routes (twelve from #138) for Inviter/Coordinator `403`, signed-out `401`, unknown and malformed ids `404`, the route inventory, and logs (the Known Seed Guest's phone, email and address through every Contact route, plus a Home location and an address abroad, accepted and refused); `test_seed.py` (Contacts of every kind, one shared phone, the Known Seed Guest's Contacts, a few unreachable, idempotent, details unchanged, one address abroad, Home locations); `test_migrations.py` (the database refuses an Indian address without a PIN, no country, a bad country or postal code, half a pin, a pin off the earth). Web: `HouseholdContacts.test.tsx` (address abroad, PIN and postal code refusals, the history's countries and pins), `Households.test.tsx` (Home location pasted, the short-link message, the Maps link, clearing), `e2e/households.e2e.ts`.

**Known issues (#136)**: a search by phone or email travels in the query string, like names (see above). A short Maps link can't be used (by design: reading it means fetching it); the Admin opens it and pastes the long link or the coordinates. The Home location isn't checked against the home city or country. A Maps link with neither a place pin nor a `q=` gives the map's centre, which is only as close as the map was when copied. Digit search is `LIKE` on Contact values with no trigram index; fine for hundreds of Households. Changing a shared phone's apps changes them for every Household that shares it, by design (they're the number's); the history entry is written only in the Household where the change was made.

### Guest details and removing a Guest (#138)

No migration: every column is `0010`'s (`diet`, `food_needs`, `access_needs`, `staff_note`, `details_entered_by` / `_how` / `_at`, `removed_at` / `removed_by`).

**Households module** (`households.py`): `GUEST_FIELDS` is now `name`, `side`, `diet`, `food_needs`, `access_needs`, `staff_note`, read by `_guest_values` for `create` (each `guests.<n>.<field>`), `add_guest` and `update_guest`. Rules:

- `diet`: `veg`, `non_veg`, `jain` or `null` (not answered; also how to clear it). `food_needs` (`no_sugar`, `low_salt`, `satvik`, `vegan`) and `access_needs` (`wheelchair`, `no_stairs`, `walking_help`): lists, stored and returned in that fixed order; `null` or `[]` is none. `staff_note`: trimmed, ≤ 200, blank or `null` is no note. Codes: `invalid_diet`, `invalid_food_needs`, `invalid_access_needs`, `too_long`, `invalid_staff_note`, never the value.
- **Provenance**: adding a Guest, and any `update_guest` that changes something, sets `details_entered_by` (the actor), `details_entered_how` (the request's `how`) and `details_entered_at`, in the same transaction as the `guest_added` / `guest_changed` history entry (which carries the same who and how, and the fields old → new). An edit that changes nothing touches neither. Seeded Guests are entered by the Super Admin, `family_list`, at the seed time. `origin` is always `staff` here (`household` is Spec 4.3's).
- `remove_guest(actor, household_id, guest_id, body)`: locks the live Household, finds the live Guest in it (else `NotFound`, so another Household's Guest, an unknown one and an already removed one are all `404`), sets `removed_at` / `removed_by`, writes `guest_removed` (`removed: false → true`), then sets `owner_guest_id = null` on every live link the Guest owned, with one `contact_changed` entry each (`owner_guest_id: <guest> → null`, same `how`). A removed Guest is gone from `get`, the list's counts and Side mix, and search; their history stays.
- Staff Notes appear in `get` and in the history, both behind `manage_households`, and nowhere else. They are never logged (the routes log ids only).

**Endpoints**: `GET /households/{id}` Guests gain `details_entered: {by: {id, name} | null, how, at}`. New: `POST /households/{id}/guests/{guest_id}/remove` (`{how?}`, `manage_households`): `200` with the Household; `404 not_found` for an unknown, removed or other Household's Guest, or a removed Household; `422` for a bad `how`. Logs `guest removed household=… guest=… by=…`.

**Web** (`Households.tsx`): each Guest row shows "Diet · needs" (`Diet not answered` when null), `Staff Note: …`, and "Last entered by <name> · <how> · <date>". `GuestDetailFields` (Diet select with **Not answered**, Food and Access Needs ticks, Staff Note with the "Not for diagnoses or medical details: those belong in a Health Note" hint and a counter) is shared by **Add a Guest** and each Guest's **Edit** form; a blank Diet is sent as `null`. **Remove Guest** (in the Edit form, with a confirm) calls the remove route. `HouseholdHistory.tsx` names the new fields (Diet `null` reads "not answered"). Labels in `householdLabels.ts` (`DIET_LABELS`, `FOOD_NEED_LABELS`, `ACCESS_NEED_LABELS`, the new field codes). Screenshot routes `household-guest-edit`, `household-guest-remove`.

**Seed**: `seed_data.guest_details(cast)` (by Guest id), drawn from the same `DETAILS_RANDOM_SEED` stream after every Contact, so no earlier seed detail moves (a fingerprint test pins the Households' details and Contacts as they were before #138). See [seed-data.md](seed-data.md).

**Tests**: `test_guest_details.py` (defaults; setting and clearing each detail, fixed order, "not answered" distinct; details on add; refusals per field without echo and nothing changed, 200 characters allowed; provenance per Guest across two people and a no-op edit leaving it alone; seeded provenance; removing a Guest out of the Household, counts and search with history kept; a removed Guest `404` for writes and refused as a Contact owner; owned Contacts become the Household's with a `contact_changed` entry; a removed Household's Guest `404`; another Household's Guest through this path `404` with both Households and history unchanged; Inviter, Coordinator `403` and signed-out `401`; **logs**: a Staff Note's text and the Known Seed Guest's details never in a log line). `test_households.py` covers all twelve routes in its access, 404 and route-inventory tests. `test_seed.py` (Diet mix, Food and Access Needs, Staff Notes, idempotent, the fingerprint). Web: `GuestDetails.test.tsx`, `e2e/households.e2e.ts`.

**Known issues (#138)**: fixed 2026-12-20: `GuestDetails.test.tsx` (and other Households web tests) failed now and then on a busy machine because they read the sent request before the click's handler had sent it; they now wait for it (see [troubleshooting](../troubleshooting.md#web-unit-tests-fail-now-and-then-undefined-is-not-valid-json-or-a-value-the-test-just-changed-is-old)). The history keeps a Staff Note's old text after it is cleared (by design: it is the record); a medical note written there by mistake stays readable to `manage_households` holders until Closing (Spec 9.2). Birth date, age and Age Group are #140 (below); the Size Cap is #141.

### Birth date or age and Age Group (#140)

No migration: `guests.birth_date` and `stated_age` (at most one set) are `0010`'s.

**Age Group** (`age_groups.py`, pure): `age_group(edges, birth_date, stated_age, on)` is `"infant" | "child" | "teen" | "adult"`; `age_on` is whole years on the date (a stated age is the age on the reference date, so it never ages; a 29 February birthday counts from 1 March); neither is an Adult. Band edges are read fresh from Spec 1.2's settings (`planning_settings.bands`, grouped by its `group_for`; not forked), so changing them changes every Age Group on the next read with no Guest write. **Never stored.** The reference date comes from `first_ceremony_date(conn, today)`, the one provider: it returns today (in `Asia/Kolkata`, from the injected clock) until Spec 3.1 supplies Ceremonies (and while the first is Date to be announced). A **minor** is any Age Group but Adult.

**Writes** (`households.py`): `create` (with Guests), `add_guest` and `update_guest` take `birth_date` (`YYYY-MM-DD`) and `stated_age` (whole number 0–120). `422` codes, on the field, never echoing the value: `invalid_birth_date`, `birth_date_in_future`, `birth_date_too_old` (before today minus 120 years), `invalid_age` (not an integer, a boolean, out of range), `age_and_birth_date` (both non-null in one body, on `stated_age`). On a PATCH, setting one clears the other; `null` clears. The values go into the history as ISO strings.

**Enter RSVPs gate.** The routes compute `access.may(user, "enter_rsvps")` (the one access check) and pass it in; the module raises `NeedsEnterRsvps` and the route answers the fixed `403` (logged as the usual refusal for `enter_rsvps`) when someone without it: sends a non-null age field on create or add; **changes** a birth date or age; or **changes** a minor's Diet, Food Needs, Access Needs or age. A request that changes nothing (the same age again) is not refused. Name, Side and Staff Note of a minor need only `manage_households`. Provenance is the existing `details_entered_by/how/at` and the `guest_changed` history entry.

**Minors can't own a Contact** (`minor_cannot_own_contact`, `422` on `owner_guest_id`, or on the age field being entered): `_check_owner` refuses an owner whose Age Group is not Adult (linking, and changing a Contact's owner); `update_guest` refuses an age change that would make a Guest who owns a live Contact a minor. Nothing is written in either case.

**Read** (`GET /households/{id}`): each Guest also has `birth_date` (ISO or null), `stated_age` and `age_group`. List rows are unchanged.

**Web**: every Guest row shows an **Age Group** pill and "Age N", "Born 2 Feb 2020" or "Age not given". The edit and add forms have **Birth date** and **or Age in years** (typing one clears the other); both are disabled with an explanation unless `/api/my-access` lists `enter_rsvps`, and a minor's Diet, Food and Access Needs are disabled likewise (the form then sends only the Staff Note, name and Side). The Contact owner choice lists adults only. Screenshot routes: `household-detail` (Age Groups), `household-guest-edit` (Super Admin, fields open), `household-guest-age-readonly` (Admin, fields read-only).

**Tests**: `api/tests/test_age_groups.py` (pure function at every band edge, birth date and stated age, two reference dates, leap day, other bands, the provider); `api/tests/test_guest_ages.py` (through HTTP: derived groups, band changes with no write, the 403 and success with provenance and history, a role granted Enter RSVPs, validation table, replace and clear, create and add, minor owner both ways, cross-Household `404`, Inviter/Coordinator `403`, signed out `401`, no age or name in a log line); seed tests in `test_seed.py`; `web/src/GuestAges.test.tsx`.

**Known issues (#140)**: a request that mixes a changed adult field with an age is refused as a whole if it lacks Enter RSVPs (nothing is partly saved). The seed ages are fixed from 2026-12-20, so seeded teens and children drift across band edges as the reference date moves; that is the point of deriving them. The reference date is today until Spec 3.1: a child who turns 13 before the wedding shows as a Child until Ceremonies exist.
