# Ceremonies

**What it does:** records the wedding's **Ceremonies** (glossary): each with a name, a **Ceremony Kind**, a city, and a schedule that starts as **Date to be announced** and *Venue to be announced*. Every staff person reads the programme; Manage Setup holders add Ceremonies and change their name and Kind. A Ceremony's **schedule** (date, start time, venue, city) is never written by these routes: only a confirmed **Schedule Change** sets it (#184). This module is the only writer of Ceremony rows and the one read interface later specs use; the Household Link, Invitations and Bookings never query its tables.

Spec 3.1 (issue #18), tickets #181 (Ceremonies, Kinds, read interface), #182 (a Kind's default city), #184 (Schedule Changes: propose, confirm, reach, reactions). Decisions: [ADR-019](../../adr/019-invitations-before-ceremony-dates.md) (Date to be announced, only the Super Admin confirms a schedule), [ADR-004](../../adr/004-domain-travel-and-costs.md) (Kind default cities).

## How it works

### Data (migration `0010`, phase `expand`, no downgrade)

- `ceremony_kinds`: the fixed pair, inserted by the migration so every environment (production included) has them: `key` (`marriage`, `reception_party`; text with a `CHECK` so a later expand can extend it), `label` (Marriage; Reception & Party), `default_city` (Bengaluru; Puducherry), `updated_at`, `updated_by`.
- `ceremonies`: `id` (UUID), `name` (1–80 characters), `kind` (references `ceremony_kinds`), `city` (1–60, required, pre-filled from the Kind), `date` (null is Date to be announced; a calendar date in India), `start_time` (null, or a time in Indian Standard Time; only with a date, by a `CHECK`), `venue` (null is Venue to be announced; up to 120 characters, plain text until Places arrive in Epic 6), `created_by`, `created_at`, `removed_at`, `removed_by` (soft removal, #186). Index on `(date, start_time)` for live rows.
- `schedule_changes` (migration `0012`, #184, expand): `id`, `ceremony_id`, `proposed_by`, `proposed_at`, `reason` (1–300 or null), the schedule it was **proposed against** (`against_date`, `against_start_time`, `against_venue`, `against_city`), `changes` (JSONB object: the changed fields among `date`, `start_time`, `venue`, `city`, each a new value or `null` to clear; a field not named is unchanged), `status` (`proposed`, `confirmed`, `declined`, `withdrawn`, `superseded`; text with a `CHECK`), `decided_by`, `decided_at` (null exactly while Proposed), `decision_note`, `reach_seen`. A partial unique index allows **one Proposed per Ceremony**. Never deleted: the Confirmed rows are the schedule history.
- `ceremony_kind_history` (migration `0011`, #182, expand): append-only, one row per change to a Kind's default city: `kind`, `old_city`, `new_city`, `changed_by`, `changed_at`.

### Venue Place (migration `0036`, phase `expand`, #308)

`ceremonies.venue_place_id` and `schedule_changes.against_venue_place_id` reference `places`. `venue_place_id` is a fifth schedule field (in `SCHEDULE_FIELDS`, `schedule_of`, `apply_schedule`): a proposal may carry it (a `shared`, unmerged Place of kind `venue` or `hotel`, or `null` to clear), `propose` and `confirm` validate it (`422` `unknown_venue_place`, `venue_place_merged`, `venue_place_not_shared`, `venue_place_wrong_kind`), and it is written to the Ceremony only by a confirmed Schedule Change through `apply_schedule`. The preview returns `before_venue_place` and `after_venue_place` (id, name, city, pin, pin source). The staff Ceremonies read returns `venue_place` (`id`, `name`, `lat`, `lng`, `pin_source`); no Magic Link route returns it (a test proves `GET /api/link` carries no Place). `schedule_changes.py` registers a Places reference mover that re-points Ceremonies, `against_venue_place_id` and waiting proposals' `changes`. No Guest or Household data, so no eraser.

### Module (`api/src/wedding_api/ceremonies.py`)

| Call | Answers |
| :-- | :-- |
| `ceremonies(conn)` | every Ceremony not removed, in **programme order**: dated ones by date then start time (untimed after timed on the same day), then Date to be announced ones in the order added (then by name). |
| `ceremony(conn, id)` | one Ceremony, or `None` if unknown or removed. |
| `first_ceremony_date(conn)` | **C**: the earliest date among live, dated Ceremonies; `None` while none is dated. A Date to be announced Ceremony never holds C back. |
| `is_dated(conn, id)` | whether it has a date (ADR-019: the Household Link opens travel and stay questions only then; Venue to be announced doesn't hold them back). |
| `day_of(conn, id, lock=False)` | id, name, date and `removed_at` of one Ceremony, removed or not (Ceremony Hot Periods, #193, follow its day; `lock` holds the row). |
| `dated_days(conn)` | every dated, not removed Ceremony: id, name, date (seeding Ceremony Hot Periods). |
| `name_sql(column)` | a SQL expression for the Ceremony name of the id in `column`, so another module's query shows the name without naming a Ceremony table (the Hot Periods list). |
| `kinds(conn)`, `city_suggestions(conn)` | both Kinds; the Kinds' default cities then every city in use, one spelling per city (case-insensitive). |
| `set_kind_city(conn, kind, body, by)`, `kind_history(conn)` | change a Kind's default city (trimmed, 1–60; writes one history row when it changes; **no existing Ceremony moves**, only new ones take it); the history newest first. |
| `apply_schedule(conn, id, schedule)`, `locked_schedule(conn, id)` | internal, for the Schedule Change module only: write a whole schedule; read it with the row locked. No route calls `apply_schedule`. |
| `LISTED_SQL`, `PROGRAMME_ORDER` | the Ceremonies still listed as a subquery to join (alias it `c`; columns `id, name, kind, city, date, start_time, created_at`) and the programme order, for SQL that must join where a call can't go (Spec 3.3's Invitation resolver). A Ceremony removed here drops out of every query joining it. |
| `add(conn, body, by)`, `edit(conn, id, body, by)` | the only Ceremony writes here; raise `CeremonyError(code, status)` and change nothing. Adding, or a rename, registers the name for translation in the same transaction. |
| `for_guest(conn, id, language)` | **a Ceremony as a Guest reads it** (#190): `{id, name, kind, dated, date, start_time, venue, venue_tba, city}` in `en`, `kn`, `ta` or `hi` (anything else is English); `None` if unknown or removed. The one render function: Specs 4.3 (Household Link), 4.4 (messages) and 5.4 (Ceremony Updates) call it and never format a Ceremony themselves. See *Ceremonies for Guests* below. |
| `name_in(conn, id, language)`, `name_key(id)`, `register_name(conn, id, name)` | a Ceremony's **name as Guests read it** in a language (Translation Correction, else machine text, else English), its translation key `ceremony.<id>.name`, and its registration (Spec 4.2, #170). |

**Names translated on save (#170).** A Ceremony's name is staff-written fixed text: `POST /api/ceremonies` and a rename through `PATCH` register it with the translation layer and, right after the commit, machine-translate it into Kannada, Tamil and Hindi (the same name again, or a Kind change, sends nothing). A translator failure never fails the save: the name stays pending, Guests see English, and **Translate again** on the translation edit screen or the next deploy's `translate-catalogue` fills it. Names appear on `/translations` under **Show: Ceremony names**. Venues and cities are never translated. See [translations](translations.md#translatable-text-fixed-text-staff-write-170).

Each Ceremony is shaped `{id, name, kind, kind_label, city, date, start_time ("HH:MM"), venue, dated, has_proposed_change}`.

### Ceremonies for Guests (#190)

`ceremonies.for_guest` reads the Ceremony through the module's own row query and returns strings ready to show:

- **name**: `name_in` (Translation Correction, else machine text made from the current English, else English).
- **date**: Babel's CLDR `full` date for `<language>_IN` (the same data the web's `Intl` uses), e.g. *Sunday, 14 February 2027*, *रविवार, 14 फ़रवरी 2027*; while undated, the Catalogue string `ceremony.date_tba`.
- **start_time**: CLDR `short` time (*7:30 AM*; English uses a narrow no-break space before AM), or `null` with no time or no date.
- **venue**: the venue as typed, or the Catalogue string `ceremony.venue_tba`; **city** as stored. Venues and cities are never translated.

It never calls the translation provider (names are translated once on save, #170, and the two labels by the catalogue sync), never sees Guest data and logs nothing. Staff endpoints keep returning English. Dependency: `babel` (BSD, pure Python, CLDR data).

### Endpoints

| Method and path | Needs | Notes |
| :-- | :-- | :-- |
| `GET /api/ceremonies` | signed in (`SIGNED_IN_ONLY`) | `{ceremonies, first_ceremony_date, undated_count}`. |
| `GET /api/ceremonies/{ceremony_id}` | signed in | one Ceremony plus `proposed_change_id` (the waiting one, or null) and `history`: its confirmed Schedule Changes newest first, `{id, before, after, changed, proposed_by, proposed_at, confirmed_by, confirmed_at, reason}` (`reason` only for its proposer and the Super Admin). `404 not_found` for an unknown, removed or malformed id. |
| `GET /api/ceremony-kinds` | signed in | `{kinds: [{key, label, default_city}], city_suggestions}`. |
| `POST /api/ceremonies` | `manage_setup` | `{name, kind}`; `201` with the Ceremony: city from the Kind, nothing announced. `422 schedule_change_required` if the body names `date`, `start_time`, `venue` or `city`; `422 invalid_name` (1–80 after trimming), `unknown_kind`, `invalid_request` (any other field, or not an object). Values are never echoed. |
| `PATCH /api/ceremony-kinds/{kind}` | `set_ceremony_kind_city` (the Super Admin) | `{default_city}`; answers with the Kind. `422 invalid_city` (1–60 after trimming), `422 invalid_request` (any other field), `404 not_found` (unknown Kind). The same city again records nothing. |
| `GET /api/ceremony-kinds/history` | `set_ceremony_kind_city` | `{changes: [{kind, kind_label, old, new, by, at}]}`, newest first. |
| `POST /api/ceremonies/{ceremony_id}/schedule-changes` | `propose_schedule_change` or `manage_setup` (`require_any`) | any of `{date, start_time, venue, city}` (each a value, `null` to clear, or omitted to leave) and `reason` (required, 1–300, except from the Super Admin). `201` with the change. `422 date_in_past`, `invalid_date` (`YYYY-MM-DD`), `invalid_time` (`HH:MM`), `time_without_date`, `invalid_venue` (≤120), `invalid_city` (1–60; can't be cleared), `nothing_changes`, `reason_required`, `invalid_reason`, `invalid_request`; `409 change_already_proposed` with `change_id`; `404 not_found`. |
| `GET /api/schedule-changes` | `propose_schedule_change` or `manage_setup` | `{changes: [{id, ceremony, status, before, after, changed, proposed_by, proposed_at, reason, mine, decided_by, decided_at, decision_note, reach_seen}]}`; `?status=`, `?ceremony=<id>`. |
| `GET /api/schedule-changes/{change_id}/preview` | `confirm_schedule_change` | the confirm screen's data (above). `404 not_found`. |
| `POST /api/schedule-changes/{change_id}/confirm` | `confirm_schedule_change` | `{reach_seen}` (a whole number ≥ 0, else `422 invalid_request`). `409 reach_changed` with `reach`, `409 not_proposed`, `409 schedule_moved_since_proposal`, `404 not_found`, `500 reaction_failed`. |
| `PATCH /api/ceremonies/{ceremony_id}` | `manage_setup` | any of `{name, kind}`; answers with the Ceremony and `kind_city_differs` (true when the new Kind's default city isn't the Ceremony's city: the city never moves; the screen points to a Schedule Change). Same `422`s, plus `nothing_changes` for an empty body and `404 not_found`. |

### Schedule Changes (`api/src/wedding_api/schedule_changes.py`, #184)

| Call | Does |
| :-- | :-- |
| `propose(conn, ceremony_id, body, by, now)` | validates and records a Proposed change against the current schedule (locked). Only the fields that actually change are stored. The Super Admin's own proposal supersedes a waiting one (`superseded`, decided by them); anyone else gets `change_already_proposed`. |
| `changes(conn, viewer, status=, ceremony_id=)` | Proposed ones oldest first (the queue), then decided ones newest first. The Super Admin sees all; others every Proposed one and their own decided ones. Reasons and decision notes only for the proposer and the Super Admin. |
| `preview(conn, change_id, viewer)` | `before` (the Ceremony's schedule now), `after`, `changed`, proposer, reason, `reach`, `no_invitations_sent_yet`, `stale` (the schedule moved since the proposal). |
| `confirm(conn, change_id, reach_seen, by, now)` | in the caller's transaction: refuses `not_proposed`, `schedule_moved_since_proposal` (schedule ≠ proposed against), `reach_changed` (the reach provider's count ≠ `reach_seen`); applies the schedule through `ceremonies.apply_schedule`, marks it Confirmed with `reach_seen`, then calls every reaction. |
| `history(conn, ceremony_id, viewer)` | the Ceremony's confirmed changes. |

**Dates** are calendar dates in India: "in the past" means before today in India (UTC + 5:30) by the app clock; today is allowed. A start time needs a date (`time_without_date`), so postponing to Date to be announced clears the time too.

**Extension points** (each set once in code by a later spec, never by configuration):

- **Reach provider:** `schedule_changes.set_reach_provider(fn)`, where `fn(conn, ceremony_id) -> {"households": n, "no_invitations_sent_yet": bool}` counts Households already sent an Invitation to the Ceremony. The default (`no_invitations_yet`) answers 0 with `no_invitations_sent_yet`. Spec 4.4 (#25, via the Dispatch log's `status_query`, #214) replaces it; Spec 5.4 marks the same set.
- **Confirmed-change reactions:** `schedule_changes.register_reaction(fn)`, where `fn(conn, change_id, ceremony_id, before, after)` runs inside the confirm transaction (`before` and `after` are schedules as text). One that raises rolls the whole confirm back: the API answers `500 reaction_failed` and nothing changes. None is registered yet: Spec 5.4 (#31) marks Households as needing a Ceremony Update; Epic 6 re-derives Required Nights, Legs and Transfers. Register at import in your own module and import it from `app.py`.

### Permissions and access checks

- Reads are `SIGNED_IN_ONLY` (listed explicitly): they hold no personal data and every staff Role, Inviters and Coordinators included, needs the programme.
- Writes need `manage_setup` (granted by the Super Admin; the seed grants it to `admin-2`). A Kind's default city needs `set_ceremony_kind_city`, never granted, so only the Super Admin (ADR-004); Manage Setup holders and Admins are refused.
- Proposing needs `propose_schedule_change` (every Admin by Role) or `manage_setup` (so an Inviter or Coordinator granted Manage Setup may propose); one declaration with `require_any`. Preview and confirm need `confirm_schedule_change`, never granted: nobody but the Super Admin confirms, whatever they hold (ADR-019 amendment).
- No Household data is exposed, so nothing is added to the cross-Household suite; every endpoint has cross-person tests instead.
- Logs: `ceremony added ceremony=<id> by=<id>`, `ceremony edited ceremony=<id> fields=<names> by=<id>`, `ceremony refused code=<code> by=<id>`, `ceremony kind city changed kind=<key> by=<id>`, `schedule change proposed|confirmed|superseded change=<id> ceremony=<id> [reach=<n>] by=<id>`, `schedule change refused code=<code> by=<id>`, `schedule change reaction failed change=<id> error=<exception type> by=<id>` (never the exception's message). Never names, venues or cities (ADR-021).

### Seed

`seed_ceremonies.py` (dev and staging only; production gets the two Kinds and no Ceremonies): Haldi, Mehendi & Sangeet, Muhurtham (Marriage), Reception and Beach Party (Reception & Party), Mehendi & Sangeet (13 Feb 2027, 6 pm, so C is 13 Feb), Muhurtham (14 Feb, 7:30 am) and Reception (16 Feb, 7 pm) dated with invented venues, Haldi and Beach Party Date to be announced, added by `admin-2`, plus one Proposed change waiting (the Haldi's first date, by `admin-1`), ids `uuid5(SEED_NAMESPACE, "ceremony:<key>")`. A rename in the app survives a re-seed. Each seed name is registered for translation (the session's `translate-catalogue` translates them).

### Web

`web/src/Ceremonies.tsx`: `/ceremonies` (the programme, for everyone; **Add a Ceremony** for Manage Setup holders), `/ceremonies/new` (name and Kind; shows the city it will get), `/ceremonies/<id>` (the schedule read-only; **Edit name and Kind** for Manage Setup holders, with a note when the new Kind's default city differs). `web/src/ScheduleChanges.tsx` (#184): `/ceremonies/<id>/propose` (the form starts from the current schedule with Date/Venue to be announced boxes and city suggestions, and sends only what changed; for the Super Admin, **Check and confirm** goes straight to the confirm screen), `/schedule-changes` (the Super Admin's queue, oldest first, with **Check and confirm**; for others what is waiting and their own proposals' status), `/schedule-changes/<id>` (the confirm screen: Now and After with changed rows highlighted, proposer, reason, reach; a changed reach reloads it with a warning). The Ceremony screen shows the waiting change, **Propose a Schedule Change** (or **Change the schedule** for the Super Admin) and the schedule history. Home shows **Schedule Changes** to anyone who may propose or confirm. `web/src/CeremonyKinds.tsx` (`/ceremony-kinds`, the **Ceremony Kinds** Setup section): both Kinds for everyone; **Change default city** (with city suggestions) and the history for the Super Admin only. The Setup home (`web/src/Setup.tsx`) and the top of `/ceremonies` both show C and the Date to be announced count from the list response (`firstCeremonyText`, `undatedText`). Formatting in `web/src/ceremonyText.ts` (staff screens, English only; Guest-facing Ceremony text is #190 through Spec 4.2).

## Tests

- `api/tests/test_ceremonies.py`: both Kinds from a bare migrate; add with the Kind's city and nothing announced; names trimmed, 1–80; schedule fields refused on create and edit with nothing written; Kind change keeps the city and reports `kind_city_differs`; programme order, C and `undated_count`; every Role reads; Inviter, Coordinator and an Admin without Manage Setup get the fixed `403`; an Inviter granted Manage Setup may add; signed out `401`; route inventory; seed has both Kinds and re-seeding adds none; logs never carry a name or city.
- `api/tests/test_ceremony_kinds.py` (#182): the Permission is never grantable; a new city pre-fills new Ceremonies and moves no existing one; history and no-op saves; city validation; suggestions de-duplicated case-insensitively; Admin, Manage Setup holder, Inviter and Coordinator refused with no data; signed out `401`; logs carry the Kind key, never a city.
- `api/tests/test_schedule_changes.py` (#184): `require_any` passes with either, refuses with neither (logging the first name), counts in the inventory; the two Permissions; first date, partial change, clearing back to Date to be announced; every `422`; India dates; reason rules; one waiting, the Super Admin's supersedes; who may propose (an Inviter or Coordinator with Manage Setup may); the list's visibility and order; preview; confirm applies and records reach; `reach_changed`; `not_proposed`; stale proposal refused; a test reaction runs in the transaction and a failing one rolls everything back; nobody else confirms even holding every grantable Permission; no route but confirm writes a schedule; seed; logs never carry a reason, venue, city or date.
- `api/tests/test_first_ceremony.py` (#187): a seed Guest who turns 18 between today and a newly confirmed C changes Age Group on the next read, an earlier confirmed date becomes C and clearing it moves C back, with the Guest's row (and its `xmin`) untouched; a Date to be announced Ceremony never holds C back and the count matches; `is_dated` per Ceremony (unknown and removed are not dated); no module but `ceremonies.py`, `schedule_changes.py` and the seed names a Ceremony table in SQL.
- `api/tests/test_ceremony_for_guests.py` (#190): the render function table-driven in all four languages for a dated Ceremony with time and venue, a dated one without, and a Date to be announced one, through the fake translator; English before anything is translated and for an unknown language; unknown or removed is `None`; rendering makes no translator call; a Kannada correction survives a rename, a rename back and re-translation; the staff list stays English; nothing rendered reaches a log line.
- `web/src/Setup.test.tsx` (C and the undated count on the Setup home and the Ceremonies screen), `web/src/ScheduleChanges.test.tsx`, `web/e2e/ceremonies.e2e.ts`; screenshots `ceremonies`, `ceremony-add`, `ceremony-edit`, `ceremonies-coordinator`, `ceremony-kinds`, `ceremony-kinds-admin`, `schedule-propose`, `schedule-propose-venue`, `schedule-changes`, `schedule-changes-admin`, `schedule-confirm`.

## Known issues

None yet.

Ceremony Assets (the **Assets & links** section of this Ceremony's screen) are a separate module: see [ceremony-assets.md](ceremony-assets.md).
