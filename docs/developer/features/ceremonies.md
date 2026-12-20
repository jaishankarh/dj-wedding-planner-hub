# Ceremonies

**What it does:** records the wedding's **Ceremonies** (glossary): each with a name, a **Ceremony Kind**, a city, and a schedule that starts as **Date to be announced** and *Venue to be announced*. Every staff person reads the programme; Manage Setup holders add Ceremonies and change their name and Kind. A Ceremony's **schedule** (date, start time, venue, city) is never written by these routes: only a confirmed **Schedule Change** sets it (#184). This module is the only writer of Ceremony rows and the one read interface later specs use; the Household Link, Invitations and Bookings never query its tables.

Spec 3.1 (issue #18), tickets #181 (Ceremonies, Kinds, read interface), #182 (a Kind's default city). Decisions: [ADR-019](../../adr/019-invitations-before-ceremony-dates.md) (Date to be announced, only the Super Admin confirms a schedule), [ADR-004](../../adr/004-domain-travel-and-costs.md) (Kind default cities).

## How it works

### Data (migration `0010`, phase `expand`, no downgrade)

- `ceremony_kinds`: the fixed pair, inserted by the migration so every environment (production included) has them: `key` (`marriage`, `reception_party`; text with a `CHECK` so a later expand can extend it), `label` (Marriage; Reception & Party), `default_city` (Bengaluru; Puducherry), `updated_at`, `updated_by`.
- `ceremonies`: `id` (UUID), `name` (1–80 characters), `kind` (references `ceremony_kinds`), `city` (1–60, required, pre-filled from the Kind), `date` (null is Date to be announced; a calendar date in India), `start_time` (null, or a time in Indian Standard Time; only with a date, by a `CHECK`), `venue` (null is Venue to be announced; up to 120 characters, plain text until Places arrive in Epic 6), `created_by`, `created_at`, `removed_at`, `removed_by` (soft removal, #186). Index on `(date, start_time)` for live rows.
- `ceremony_kind_history` (migration `0011`, #182, expand): append-only, one row per change to a Kind's default city: `kind`, `old_city`, `new_city`, `changed_by`, `changed_at`.

### Module (`api/src/wedding_api/ceremonies.py`)

| Call | Answers |
| :-- | :-- |
| `ceremonies(conn)` | every Ceremony not removed, in **programme order**: dated ones by date then start time (untimed after timed on the same day), then Date to be announced ones in the order added (then by name). |
| `ceremony(conn, id)` | one Ceremony, or `None` if unknown or removed. |
| `first_ceremony_date(conn)` | **C**: the earliest date among live, dated Ceremonies; `None` while none is dated. A Date to be announced Ceremony never holds C back. |
| `is_dated(conn, id)` | whether it has a date (ADR-019: the Household Link opens travel and stay questions only then; Venue to be announced doesn't hold them back). |
| `kinds(conn)`, `city_suggestions(conn)` | both Kinds; the Kinds' default cities then every city in use, one spelling per city (case-insensitive). |
| `set_kind_city(conn, kind, body, by)`, `kind_history(conn)` | change a Kind's default city (trimmed, 1–60; writes one history row when it changes; **no existing Ceremony moves**, only new ones take it); the history newest first. |
| `add(conn, body, by)`, `edit(conn, id, body, by)` | the only Ceremony writes here; raise `CeremonyError(code, status)` and change nothing. |

Each Ceremony is shaped `{id, name, kind, kind_label, city, date, start_time ("HH:MM"), venue, dated}`.

### Endpoints

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `GET /api/ceremonies` | signed in (`SIGNED_IN_ONLY`) | `{ceremonies, first_ceremony_date, undated_count}`. |
| `GET /api/ceremonies/{ceremony_id}` | signed in | one Ceremony plus `history` (its confirmed Schedule Changes; empty until #184). `404 not_found` for an unknown, removed or malformed id. |
| `GET /api/ceremony-kinds` | signed in | `{kinds: [{key, label, default_city}], city_suggestions}`. |
| `POST /api/ceremonies` | `manage_setup` | `{name, kind}`; `201` with the Ceremony: city from the Kind, nothing announced. `422 schedule_change_required` if the body names `date`, `start_time`, `venue` or `city`; `422 invalid_name` (1–80 after trimming), `unknown_kind`, `invalid_request` (any other field, or not an object). Values are never echoed. |
| `PATCH /api/ceremony-kinds/{kind}` | `set_ceremony_kind_city` (the Super Admin) | `{default_city}`; answers with the Kind. `422 invalid_city` (1–60 after trimming), `422 invalid_request` (any other field), `404 not_found` (unknown Kind). The same city again records nothing. |
| `GET /api/ceremony-kinds/history` | `set_ceremony_kind_city` | `{changes: [{kind, kind_label, old, new, by, at}]}`, newest first. |
| `PATCH /api/ceremonies/{ceremony_id}` | `manage_setup` | any of `{name, kind}`; answers with the Ceremony and `kind_city_differs` (true when the new Kind's default city isn't the Ceremony's city: the city never moves; the screen points to a Schedule Change). Same `422`s, plus `nothing_changes` for an empty body and `404 not_found`. |

### Permissions and access checks

- Reads are `SIGNED_IN_ONLY` (listed explicitly): they hold no personal data and every staff Role, Inviters and Coordinators included, needs the programme.
- Writes need `manage_setup` (granted by the Super Admin; the seed grants it to `admin-2`). A Kind's default city needs `set_ceremony_kind_city`, never granted, so only the Super Admin (ADR-004); Manage Setup holders and Admins are refused.
- No Household data is exposed, so nothing is added to the cross-Household suite; every endpoint has cross-person tests instead.
- Logs: `ceremony added ceremony=<id> by=<id>`, `ceremony edited ceremony=<id> fields=<names> by=<id>`, `ceremony refused code=<code> by=<id>`, `ceremony kind city changed kind=<key> by=<id>`. Never names, venues or cities (ADR-021).

### Seed

`seed_ceremonies.py` (dev and staging only; production gets the two Kinds and no Ceremonies): Haldi, Mehendi & Sangeet, Muhurtham (Marriage), Reception and Beach Party (Reception & Party), all Date to be announced, added by `admin-2`, ids `uuid5(SEED_NAMESPACE, "ceremony:<key>")`. A rename in the app survives a re-seed.

### Web

`web/src/Ceremonies.tsx`: `/ceremonies` (the programme, for everyone; **Add a Ceremony** for Manage Setup holders), `/ceremonies/new` (name and Kind; shows the city it will get), `/ceremonies/<id>` (the schedule read-only; **Edit name and Kind** for Manage Setup holders, with a note when the new Kind's default city differs). `web/src/CeremonyKinds.tsx` (`/ceremony-kinds`, the **Ceremony Kinds** Setup section): both Kinds for everyone; **Change default city** (with city suggestions) and the history for the Super Admin only. Formatting in `web/src/ceremonyText.ts` (staff screens, English only; Guest-facing Ceremony text is #190 through Spec 4.2).

## Tests

- `api/tests/test_ceremonies.py`: both Kinds from a bare migrate; add with the Kind's city and nothing announced; names trimmed, 1–80; schedule fields refused on create and edit with nothing written; Kind change keeps the city and reports `kind_city_differs`; programme order, C and `undated_count`; every Role reads; Inviter, Coordinator and an Admin without Manage Setup get the fixed `403`; an Inviter granted Manage Setup may add; signed out `401`; route inventory; seed has both Kinds and re-seeding adds none; logs never carry a name or city.
- `api/tests/test_ceremony_kinds.py` (#182): the Permission is never grantable; a new city pre-fills new Ceremonies and moves no existing one; history and no-op saves; city validation; suggestions de-duplicated case-insensitively; Admin, Manage Setup holder, Inviter and Coordinator refused with no data; signed out `401`; logs carry the Kind key, never a city.
- `web/src/Setup.test.tsx`, `web/e2e/ceremonies.e2e.ts`; screenshots `ceremonies`, `ceremony-add`, `ceremony-edit`, `ceremonies-coordinator`, `ceremony-kinds`, `ceremony-kinds-admin`.

## Known issues

None yet.
