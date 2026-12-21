# Places and Availability

**What it does:** the wedding's real places (stations, airports, hotels, venues, homes) and, as Spec 6.1's later tickets land, what is on offer in each city (Gateways, Hotels, Room Types, Travel Options, Vendors, Vehicle Types). This page covers **Places** (Spec 6.1, ticket #303) and **Hotels, Room Types and Room Blocks** (#305); each later ticket adds its section here.

Decisions: [ADR-015](../../adr/015-place-search-google-with-manual-pins.md) (pins, 25-day Google refresh, straight-line distances), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (logs). Glossary: **Place**, **Pin source**, **Unpinned queue**.

## The Places module (`api/src/wedding_api/places.py`)

The only writer of `places` rows, and the one read interface later specs use. Every function takes a SQLAlchemy `conn` (the caller owns the transaction), like `ceremonies.py`.

| Function | What it does |
| :-- | :-- |
| `find_or_create_from_search(conn, details, by, kind, city)` | The Place for a picked suggestion (`PlaceDetails`): the existing one for its Google place ID (following `merged_into`), or a new pinned one with source `google`. Returns `(place, created)`. |
| `create_typed(conn, body, by)` | A Place typed by hand: `name`, `city`, optional `address`, `kind`, `pin`. Unpinned (`never_pinned`) unless `pin` is given, then source `hand`. |
| `pin(conn, place_id, pin_input, details)` | A search pick (`details`) sets source `google` and the Google place ID; a pasted link or `lat,lng` sets source `hand` (parsed by `home_location.parse_home_location`, #136; no Google call). |
| `edit(conn, place_id, body)` | Name, address, city, kind. Never the pin. |
| `merge(conn, from_id, into_id, by)` | Folds a duplicate into another; see below. |
| `get`, `list_places(conn, city, unpinned)`, `unpinned(conn)` | Reads. Lists show only `shared` Places not merged away, by city then name. |

Writes raise `PlaceError(code, status, fields)`; nothing changes. Codes: `invalid_request` (with `fields`), `pin_unreadable` (422; never echoes the input or the parser's reason), `not_found` (404), `place_merged` (409: edit or pin of a merged Place), `already_merged` (409), `same_place` (422), `google_place_taken` (409, with the `place_id` that holds it), `nothing_changes`.

### Pin source and Unpinned

`pin_source` is `google` (a pin from place search; refreshed every 25 days by #311) or `hand` (pasted; never overwritten). A hand pin on a Google Place sets `hand` and keeps the Google place ID, so the same station is still one Place. A Place with no pin is **Unpinned** with `unpinned_reason` `never_pinned` (or `refresh_failed`, set by #311). The table's check constraints keep `lat`, `lng`, `pin_source` and `unpinned_reason` consistent whatever writes.

### The merge hook

`merge` sets `merged_into` on the duplicate and keeps the row; lists hide it, `GET /api/places/{id}` still shows it with `merged_into`, and picking its Google place ID again returns the surviving Place. Hotels (#305) already register one; a ticket that adds rows pointing at `places.id` (Gateways #307, Hotels #305, Transfer Needs #309, venues #308, Travel Options #313) calls once at import:

```python
from wedding_api import places
places.register_reference_mover(lambda conn, from_id, into_id: conn.execute(...))  # re-point your rows
```

Registered so far: `schedule_changes.py` (#308) moves `ceremonies.venue_place_id`, `schedule_changes.against_venue_place_id` and a waiting proposal's `changes.venue_place_id`. A Ceremony's venue Place is set only by a confirmed Schedule Change; the staff Ceremonies read returns it as `venue_place`, never a link response. The Schedule Change form uses `PlacePicker` in create mode with `kind="venue"`.

`merge` runs every mover inside its own transaction, so a failure leaves nothing half moved. A mover must tolerate unique constraints (two Gateways for one city, for instance) by dropping the duplicate row.

## Data

Table `places` (migration `0035`, phase `expand`): `id`, `name`, `address`, `city`, `kind` (`station`, `airport`, `hotel`, `venue`, `home`, `other`), `lat`/`lng` (6 decimals, both or neither), `pin_source`, `google_place_id` (unique where not null), `pin_fetched_at`, `unpinned_reason`, `scope` (`shared` | `household`), `household_id` (set exactly when `household`), `merged_into`, `created_by`, `created_at`, `updated_at`. Only `shared` Places are created so far; `household` ones come with #309, which also registers the Household eraser with #213 (a `shared` Place holds no Guest or Household data). The seed (`seed_places.py`) adds the fake search's places for Bengaluru, Puducherry and Chennai as Google pins (ids `fake:<slug>`), a hand-pinned family home and an Unpinned guest house.

## Routes (`places_routes.py`)

All need `manage_setup` or `manage_bookings` (`require_any`), except merge (`manage_setup`). Inviters and Coordinators get the fixed `403`.

| Route | Notes |
| :-- | :-- |
| `GET /api/places/search?q=&session=&city=` | Suggestions only; nothing stored. Blank `q` answers `[]` without asking the provider. `PlaceSearchUnavailable` is `503 {"error": "place_search_unavailable", "code"}`. |
| `POST /api/places` | `{place_ref, session, kind?, city?}` (201 new, 200 existing) or typed `{name, address?, city, kind?, pin?}`. |
| `GET /api/places?city=&unpinned=` | Shared Places not merged away. |
| `GET /api/places/{id}` | One Place; unknown or malformed id is `404 not_found`. |
| `PATCH /api/places/{id}` | `name`, `address`, `city`, `kind`. |
| `POST /api/places/{id}/pin` | `{place_ref, session}` (source google) or `{pin}` (source hand). |
| `POST /api/places/{id}/merge` | `{into}`. |

### Logging

Search text, typed addresses and pins are personal data. The access log carries only the route template (`request_ids.py`), so a `GET` with `q` in its query string is safe; the module's own lines carry ids, counts, enums and codes only. `test_places.py` proves a search text, a typed address and the known seed Guest's name never reach a log line.

## Vendors and Vehicle Types (#306)

Self-contained in `vendors.py` (the only writer; reads below), `vendors_routes.py` and migration `0037_vendors.py` (expand; no Guest or Household data, so no eraser for #213).

- **Tables.** `vendors`: name, `kind` (`caterer`, `event_organizer`, `decorator`, `hotel`, `cab_agency`, `other`), `cities text[]` plus `all_cities` (true means `cities` is empty), `contact_phone`, `contact_email` (business data), `note`, `active`. `vehicle_types`: name, `seats` (check ≥ 1), `usual_price_per_trip` (whole INR, optional), `step_free`, `wheelchair_ready` (check: implies `step_free`), cities as above, `active`. Never deleted: deactivate with `active: false`.
- **Reads for other modules** (Hotels link `vendor_id`; Travel Options link both): `vendor_get(conn, id)`, `vendor_list(conn, active=None, kind=None, city=None)`, `vehicle_type_get(conn, id, costs=False)`, `vehicle_type_list(conn, active=None, city=None, costs=False)`. A `city` filter matches `all_cities` rows too. Vehicle Type reads omit the price unless `costs=True` (the caller holds `view_costs`).
- **Routes.** `GET/POST /api/vendors`, `GET/PATCH /api/vendors/{id}`, `GET/POST /api/vehicle-types`, `GET/PATCH /api/vehicle-types/{id}`. Writes need `manage_setup`; reads `manage_setup` or `manage_bookings`; Coordinators and Inviters get the fixed 403. List filters: `active`, `kind` (vendors), `city`. Unknown id: `404 not_found`.
- **Prices.** `usual_price_per_trip` is absent from every read for callers without `view_costs`; any write that mentions it without `view_costs` is `422 price_needs_view_costs`.
- **Validation.** `422 seats_below_one`, `422 wheelchair_needs_step_free` (checked on the merged result of a PATCH), otherwise `422 invalid_request` with `fields`. No error echoes a value.
- **Logs.** `vendor added/edited/refused`, `vehicle type added/edited/refused` with ids, a field count, the code and the actor only; never a name, phone, email or price.
- **Screens.** `/vendors` and `/vehicle-types` (`Vendors.tsx`), sections **Vendors** and **Vehicle Types**, `manage_setup`; the price field and line show only with `view_costs`.
- **Tests.** `api/tests/test_vendors.py`, `test_migrations.py` (upgrade from `0036`), `web/src/Vendors.test.tsx`, `web/e2e/vendors.e2e.ts`; screenshots `vendors`, `vendor-add`, `vehicle-types`, `vehicle-types-costs`, `vehicle-type-edit`.

## The place picker (`web/src/PlacePicker.tsx`)

One component for every screen that needs a Place (staff screens now, link pages later). Search as you type (250 ms debounce, a session token per search, stale answers ignored), pick, or **Can't find it** → name, address, city, kind and an optional pasted map link. Props: `mode` (`"create"` default: a pick or typed Place is created and `onPicked(place)` called; `"choose"`: `onChosen({place_ref, session})`, for pinning an existing Place), `apiBase` (default `/places`; link pages pass `/link/places`), `fetcher` (default `apiFetch`; link pages pass one that carries the link), `city` (suggestions there first), `kind`, `label`.

## Screens

`/places` (`Places.tsx`, section **Places**, `manage_setup`): Places by city with a pin source badge (Google pin, Hand pin, Unpinned); **Add a place** opens the picker; **Edit or pin** opens name, address, city and kind, pin from a pasted link, pin by search, and (Manage Setup only) **Merge into**. `/places/unpinned` (section **Unpinned queue**, `manage_bookings`): the same cards for Places with no pin. The Setup home now admits anyone holding the Permission of at least one section and shows only theirs.

## Tests

`api/tests/test_places.py` (HTTP API, real PostgreSQL, seed wedding, the fake search), `test_migrations.py` (upgrade from `0034` and the table's constraints), `web/src/Places.test.tsx`, `Setup.test.tsx`, `web/e2e/places.e2e.ts`; screenshots `places`, `place-edit`, `place-add-search`, `place-add-typed`, `places-unpinned`, `setup-bookings`. The route inventory test covers every new route's declaration.

## Hotels, Room Types and Room Blocks (#305)

Module `api/src/wedding_api/hotels.py` (the only writer; routes in `hotels_routes.py`; migration `0038`, phase `expand`, `down_revision` `0037`; the chain is 0035 → 0036 → 0037 → 0038).

**Data:** `hotels` (`place_id` unique: one Hotel per Place, `id_required_at_check_in`, `check_in_time`, `check_out_time`, `note`, `vendor_id` an optional link to `vendors` (#306): any existing Vendor, `422 invalid_request` with `fields.vendor_id = unknown_vendor` otherwise, `null` clears it; reads carry `vendor_id` and `vendor_name`), `room_types` (`hotel_id`, `name` unique per Hotel ignoring case, `sleeps` >= 1, `max_occupancy` >= sleeps, `usual_price_per_night` and `extra_bed_price` as whole-rupee integers or null, `features text[]`, `active`; never deleted), `room_block_nights` (primary key `room_type_id, night`; `rooms_held` >= 0; `release_date` <= `night`). The checks live in the database too. No Guest or Household data, so no eraser (#213).

**Feature codes** (Spec 6a.2 maps Access Needs onto these; the web labels are in `hotelTypes.ts`): `ground_floor_or_lift`, `accessible_bathroom`, `western_toilet`, `ac`, `extra_bed_allowed`. Wheelchair maps to `accessible_bathroom` and `ground_floor_or_lift`; "Can't manage stairs" and "Needs help walking" to `ground_floor_or_lift`.

**Reads for other specs:** `hotels.id_required_at_check_in(conn, hotel_id)` (True/False, None if unknown; Spec 9.1) and the `id_required_at_check_in` field of every Hotel read; `list_hotels`, `get_hotel`, `list_room_types`, `list_blocks`. Callers pass `costs=True` only for a `view_costs` holder to see prices.

| Route | Who | Notes |
| :-- | :-- | :-- |
| `GET /api/hotels?city=` | `manage_setup` or `manage_bookings` | Hotel with Place name and city; no Room Types. |
| `POST /api/hotels` | `manage_setup` | `{place_id, vendor_id?, id_required_at_check_in?, check_in_time?, check_out_time?, note?}`; `409 hotel_exists` (with `hotel_id`); a merged or unknown Place is `422`. |
| `GET`, `PATCH /api/hotels/{id}` | read: either; write: `manage_setup` | Detail includes `room_types`. The Place is fixed. |
| `GET`, `POST /api/hotels/{id}/room-types` | as above | `{name, sleeps, max_occupancy?, features?, usual_price_per_night?, extra_bed_price?, active?}`; `max_occupancy` defaults to sleeps; `409 room_type_name_taken`. |
| `PATCH /api/room-types/{id}` | `manage_setup` | Any of those; `active: false` deactivates. There is no DELETE. |
| `GET`, `POST /api/room-types/{id}/blocks` | as above | POST is a run: `{first_night, last_night, rooms_held, release_date}` (at most 60 nights), one row per night, upsert, answers `201 {blocks}` for the run. |
| `PATCH /api/room-types/{id}/blocks/{night}` | `manage_setup` | `{rooms_held?, release_date?}` for one night; unknown night `404`. |

Errors: `422 max_below_sleeps`, `422 block_release_after_night` (a run's release date must be on or before its first night), `422 price_needs_view_costs` (any price key in the body without `view_costs`, even `null`), `422 invalid_request` with `fields`, `404 not_found`. Prices are absent from every read without `view_costs`. Coordinators and Inviters get the fixed 403 before the id is looked at; Manage Bookings holders can only read.

**Merging Places:** `hotels.py` registers a reference mover, so a merge moves the duplicate's Hotel to the survivor; if both Places have a Hotel the merge is `409 hotel_on_both_places` and nothing moves.

**Logging:** events `hotel added/edited/refused`, `room type added/edited`, `room block set`, `room block night edited` carry ids, counts and codes only; names, notes and prices never appear (`test_hotels.py` checks, with the known seed Guest's name in a note).

**Screen:** `/hotels` (`Hotels.tsx`, section **Hotels**, `manage_setup`; Manage Bookings holders can open the URL and read). Add a Hotel with the `PlacePicker` (kind `hotel`), open a Hotel to edit its details, Room Types (prices only for `view_costs` holders) and a **Room Block** panel: the nights list with per-night **Edit**, and **Hold rooms for a run of nights**.

**Tests:** `api/tests/test_hotels.py`, `test_migrations.py` (upgrade from `0037`, constraints), `web/src/Hotels.test.tsx`, `web/e2e/hotels.e2e.ts`; screenshots `hotels`, `hotel-open`, `hotel-room-block`, `hotel-room-type-costs`, `hotel-add`.

**Known issues:** a Room Type deactivated while it has block nights keeps them (nothing reads them as available yet; Room Drafting, #40, must skip inactive Room Types). Run entry overwrites overlapping nights without asking.

## Known issues

- The release-compat smoke GETs every parameterless route bare, so `GET /api/places/search` answers `200` with no suggestions rather than `422` when `q` is missing.
- Merging keeps the target's own pin; it does not copy a pin from the duplicate to an Unpinned target.
- Future work (Spec 6.1 #309, link actor): `places.created_by` references `users`, so a Place created by a Household through its Magic Link (which has no `users` row) will need a column change (a nullable `created_by` plus a link-actor column, or a different reference) in a new expand migration.
- The three setup route modules (`places_routes.py`, `vendors_routes.py`, `hotels_routes.py`) share `setup_routes.py` (`read_json`, `refusal`, `FLAGS`/`bad_flag`, `CITY_MAX`, `SETUP_PERMISSIONS`, `may_view_costs`); a change to one of those applies to all three.
