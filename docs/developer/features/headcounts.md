# Headcounts

Spec 6c.1 (#44). Built so far: Headcount Items and the Confirmed and Maximum of each one's Proposed Headcount (#300), Expected from the rules baseline with its explanation and rates (#304), the AI suggestion beside it (#310), revise, finalize, history and the Super Admin's override (#317), and Vendors per Ceremony with the Vendor sheet (#325). Still to come: journey Items (#327).

## How it works

`api/src/wedding_api/headcounts.py` is the Headcount module; `headcounts_routes.py` holds its routes. Functions take the caller's connection; nothing is cached, so a proposal follows each answer at once.

- `items`, `add_item`, `edit_item`, `remove_item`: Headcount Items. An edit changes the name, *include Infants* or the Vendor, never the Kind. Once the Headcount is finalized the only change allowed is linking a **first** Vendor (none to one); a rename, an *include Infants* change and re-linking or unlinking are `409 finalized` (sending the current value changes nothing). While an override is live, only the Super Admin may edit or remove the Item (`409 overridden`, after `404` and before body checks). Removal sets `removed_at`; a removed Item, or one of a removed Ceremony, is `not_found`.
- `invited_guest_facts(conn, ceremony_id, today)`: one `InvitedGuest` per invited Guest: ids, Side, Diet, Food Needs, Age Group and answer, plus what the baseline reads of their Household (its Side, home city, Proposer, the Proposers' Circles it is in, and the answers it gave for other Ceremonies, from `rsvp.answers_elsewhere`). No names, Contacts or addresses.
- `baseline(guests, rates, city)`: a pure function giving each unanswered Guest an `Estimate(rule, chance, blended)`.
- `tally(guests, kind, include_infants, city, rates)`: the counting rules and the explanation, a pure function.
- `rates`, `change_rates`: the baseline's rates.
- `proposal(conn, item_id, today)`: the Item plus the numbers. `proposal_and_question` also returns what to ask the estimator ([AI suggestion](#ai-suggestion-adr-018)).
- `ai_fallback`, `change_ai_fallback`: the Super Admin's fallback switch.
- `save`, `headcount`, `history`, `status`, `moved_since_finalized`: [the Headcount itself](#revise-finalize-history-and-override-317).

Who is invited comes from the Invitation resolver ([invitations.md](invitations.md), `invited_guests`) and answers from the RSVP module ([rsvp.md](rsvp.md), `answers_for`). Ages use the Age Group bands on C (`age_groups.first_ceremony_date`; today while no Ceremony is dated).

## Vendors and the Vendor sheet (#325)

- The Vendor record is Spec 6.1's (`vendors.py`, [places-and-availability.md](places-and-availability.md)). `vendors.set_ceremonies` replaces which listed Ceremonies one serves; `vendors.serving(conn, ceremony_id)` lists them. A Vendor read carries `ceremony_ids`.
- An Item's `vendor_id` must be a Vendor serving its Ceremony (`422 fields.vendor_id = "not_serving"`; also a composite foreign key). After finalizing it may only be set if there was none. Linking holds a share lock on the Vendor's row and `set_ceremonies` an update lock, so the two never cross: the later one gets `not_serving` or `linked_items`. Removing an Item clears its link. Taking a Ceremony away from a Vendor while a live Item is linked is `409 linked_items`.
- `headcounts.vendor_sheet(conn, vendor_id, ceremony_id)`: the Vendor's live Items for that Ceremony, joined only to **finalized** `headcounts` rows: a draft shows as not final, with null number, split and time. It selects no Guest, Household, Side or staff name. An unknown Vendor or Ceremony, or a Vendor not serving it, is `not_found`.
- `vendor_sheet_csv.render`: one row per Item, `not final yet` in **Number** when not final, UTF-8 with a byte-order mark, times in India time. A text cell starting with `=`, `+`, `-`, `@`, tab or return gets a leading `'`, so a spreadsheet never runs it as a formula (Item, Vendor and Ceremony names are typed by staff).
- The app never sends the sheet to a Vendor.

## Counting rules

| Number | Who |
| :-- | :-- |
| Confirmed | invited and attending |
| Maximum | invited and not answered Not attending (so attending plus not yet answered) |
| Expected | Confirmed plus the sum of the unanswered Guests' chances, rounded up |

- Excluded Guests, removed Guests, and Households that are removed or not accepted never count, so neither do Proposed or erased Households. (Erasure, #213, isn't built: today an erased Household means a removed one.)
- **Diet** not answered counts as Veg (builder decision, 2026-12-20).
- **Food Needs** are counted per need, so a Guest may count in several.
- **Side** is the Guest's Side.
- **Meals** numbers are plates. `plates.adult` is Adults and Teens, `plates.child` Children. Infants get no plate: they are left out of the total and of the Diet, Food Need and Side splits, and counted in `plates.infant`. A Meals Item can't include Infants.
- **Seats, Return gifts, Other** count people and leave Infants out unless *include Infants* is on. `plates` is `null`.

## Rules baseline (ADR-018)

Each unanswered Guest takes the first rule that fits their Household:

| Rule | When | Default rate |
| :-- | :-- | :-- |
| `answered_elsewhere` | a still-invited Guest of the Household answered attending another listed Ceremony | 90 |
| `local_silent` | the home city equals the Ceremony's city, ignoring case and outer spaces | 60 |
| `out_of_town_silent` | otherwise, including no home city | 35 |

- **Turnout blend:** take the Households that have answered for this Ceremony (every invited Guest has an answer), have the same Side (`households.default_side`) and are in the Circle of this Household's Proposer (`access.circle_sql`, so Own Household and added Households count). With at least 5 (`TURNOUT_MIN`) of them, the chance is the average of the rate and the share of their invited Guests attending. A Household with no Proposer is never blended.
- Chances are exact fractions. Expected is rounded up. Its Diet parts, its Side parts and (Meals) its adult and child plates are apportioned by **largest remainder** (a tie goes to the first: Veg, Bride, adult), so each set adds up to Expected. Food Need counts aren't a partition: each is rounded up on its own and never exceeds Expected. Infant plates are counted apart, rounded up.
- `explanation`: `{added, unanswered, groups: [{rule, households, guests, rate, blended_households, likely}]}`. `added` is Expected minus Confirmed, `rate` is the set rate (before blending), `likely` the group's summed chances to one decimal. It covers the Guests the Item counts (so not Infants in Meals); empty groups are left out. Counts only.

## AI suggestion (ADR-018)

A second opinion on Expected, never used until a person finalizes a number.

1. `headcount_ai.aggregates(...)` (pure) turns the Item's counted Guests (and those of them who declined) into **buckets** of Guests who share a Side, the local flag and how their Household answered for other Ceremonies.
2. The route closes its database connection, then calls the **Headcount estimator** provider with those aggregates and the Super Admin's fallback setting.
3. The answer is added to the proposal as `ai`.

**The allow-list** (`HEADCOUNT_AI_FIELDS` in `headcount_ai.py`) is everything a model may see; `allow_listed` drops anything else, and `test_headcount_aggregates.py` fails when the builder emits a field that isn't on it. Adding an input means adding it there deliberately.

| Field | What |
| :-- | :-- |
| `days_to_ceremony`, `days_to_rsvp_deadline` | days from today, or null with no date. The deadline is C - 21 until per-Ceremony RSVP Deadlines (#319) exist |
| `buckets[].bucket` | 8 random hex characters made for this request |
| `buckets[].side`, `local`, `elsewhere` | `bride`/`groom`; home city equals the Ceremony's; `attending`, `not_attending`, `mixed` or `none` |
| `buckets[].invited`, `attending`, `not_attending`, `unanswered` | counts |
| `buckets[].diet`, `food_need`, `age_group` | counts over the bucket's invited, per fixed value |

Never sent: names, Contacts, addresses, home city text, Household, Guest, Ceremony or User ids, the Item's or Ceremony's name, Health Notes, free text.

**The estimator** (`providers/`, kind `headcount_estimator`): `suggest(aggregates, allow_fallback) -> HeadcountSuggestion(number, explanation) | HeadcountUnavailable(reason)`; it never raises for a model or network failure.

- **Fake** (dev, tests): attending plus half (rounded up) of the unanswered, with a fixed sentence. `make_unavailable()`; each request is kept in `headcount-estimator/calls.jsonl`.
- **Bedrock** (`bedrock_headcount.py`, staging and production): one `Converse` call in `ap-south-1` to the India profile (`in.<model id>`), with the fixed prompt (`headcount_prompt.py`) and the aggregates as JSON. Only `maxTokens` is set: newer Claude models refuse sampling settings and forced tools, so neither is sent and the answer is JSON in text. 10-second read timeout, one attempt.
- **Fallback outside India:** only when the setting is on **and** `HEADCOUNT_FALLBACK_PROFILE_ID` names a `global.anthropic.` profile **and** India's profile was unavailable: `throttled`, `timeout`, `network` or `service`. A bad answer, a model error, an unready model or a refused request (`bad_answer`, `model`, `access`) stays in India and shows as unavailable.
- **Answer:** `{"expected": whole number, "explanation": text}`; the number must lie between those attending and everyone who could still come, else `bad_answer`. The explanation is cut at 600 characters and shown as text, never HTML.
- **Cache:** successful answers only, in the Lambda instance's memory (128), keyed by a hash of the aggregates without their ids. An answer from outside India is reused only while the switch is on.

| `ai` | When |
| :-- | :-- |
| `{number, explanation}` | the model answered |
| `{unavailable: reason}` | `throttled`, `timeout`, `service`, `network`, `model`, `access`, `bad_answer`, `misconfigured` |
| `null` | no model set up (`unset`), nobody counted is unanswered, or `?ai=false` |

**Configuration** (SSM, `/wedding/<env>/`, written by the stack as `unset`, filled in by a person, #312): `headcount-model-id`, `headcount-profile-id`, `headcount-fallback-profile-id`. A profile that isn't `in.<model id>`, or a fallback that isn't global, is `misconfigured`: nothing is called, the API still starts, and `headcount estimator misconfigured` is logged. Settings are read at cold start. IAM: [infrastructure.md](infrastructure.md).

## Revise, finalize, history and override (#317)

A Headcount is `{number, split}` where `split` is `{by_diet, by_food_need, plates}`: every Diet and Food Need key, and for Meals `plates {adult, child, infant}` (otherwise `null`). All are whole numbers 0 to 100000. A proposal's Diet and plate parts add up to its number; numbers typed by staff needn't. There is no Side split.

- `save(conn, item_id, {number, split, finalize?, note?}, actor, now)`: locks the Item row, asks the override lock, then checks the body. While `proposed` it only saves; `finalize` makes it `finalized`, which is one-way. After that a change needs a note (`422 fields.note = "required"`); identical numbers change nothing. `finalized_by` and `finalized_at` are those of the last change to the final number.
- **History** (`headcount_changes`, append-only by convention: no code updates or deletes it) starts with the first finalizing (`from` null); drafts aren't logged.
- An Item with a finalized Headcount can't be removed (`409 finalized`), and only its first Vendor may still be linked.
- **Moved since finalized:** `|Expected - Finalized| > 5` or `> 5%` of Finalized (integer arithmetic).
- **`status(conn, today, ceremony_id=None)`** returns `[{item_id, ceremony_id, finalized, number, moved_since_finalized}]` for every live Item of listed Ceremonies (or one), for the Planning Digest (Spec 6b.1). It recounts each Ceremony with a finalized Item.
- **Override** (kind `headcount`, see [super-admin-override.md](super-admin-override.md)): target the Item id, value `{number, split}`; applying it goes through the same write, finalizes, and records the change with the note `Super Admin Override` (the reason stays in the override record). While live, everyone else's `PUT`, and their `PATCH` or `DELETE` of the Item, is `409 overridden`, after `401`/`403`/`404` and before body checks.
- Logs: `headcount revised`, `headcount finalized`, `headcount changed` with `headcount_item`, `ceremony`, `count` and `by`. Never notes.

## Data

`vendor_ceremonies` (`vendor_id`, `ceremony_id`, who and when) and `headcount_items.vendor_id` (migration `0053`, expand). Ids only, so no eraser.

`headcount_items` (migration `0049`): `ceremony_id`, `kind` (`meals`, `seats`, `return_gifts`, `other`), `name` (1 to 80 characters), `include_infants`, who made it and when, `removed_by`, `removed_at`. No Guest or Household data, so no eraser.

`headcount_rates` (migration `0050`): one row of the three rates as whole percents, inserted by the migration. Each changed rate is one `settings_history` row (`rate_<rule>`, [super-admin-settings.md](super-admin-settings.md)). Migration `0051` adds `ai_fallback` (default false); a change is a settings history row, `ai_fallback` `off`/`on`.

`headcounts` and `headcount_changes` (migration `0052`, expand): one `headcounts` row per Item once saved (`state`, `number`, `split` jsonb, `finalized_by`, `finalized_at`); `headcount_changes` (`item_id`, `actor_id`, `from_value`, `to_value` jsonb, `note`, `at`). Counts, staff ids and staff notes only, so no eraser.

## Endpoints

All need **Manage Headcounts** (except a Vendor's Ceremonies); changing `ai_fallback` also needs the Super Admin.

| Method and path | Does |
| :-- | :-- |
| `GET /api/ceremonies/{ceremony_id}/headcount-items` | `{"items": [{id, ceremony_id, name, kind, include_infants, vendor_id}], "vendors": [{id, name, kind, active}], "status": {item_id: {finalized, number, moved_since_finalized, override}}}`, oldest first |
| `POST /api/ceremonies/{ceremony_id}/headcount-items` | `{name, kind, include_infants?, vendor_id?}` → `201` the Item |
| `PATCH /api/headcount-items/{item_id}` | `{name?, include_infants?, vendor_id?}` → the Item; `409 finalized`, `409 overridden` |
| `DELETE /api/headcount-items/{item_id}` | `204` (marked removed); `409 finalized`, `409 overridden` |
| `GET /api/headcount-items/{item_id}/proposal` | `{item, confirmed, expected, maximum, by_diet, by_food_need, by_side, plates, explanation, ai}`; each split and plate value is `{confirmed, expected, maximum}`. `?ai=false` leaves `ai` null and calls no model |
| `GET /api/headcount-items/{item_id}/headcount` | `{state, number, split, finalized_at, finalized_by, moved_since_finalized, override}`; `override` is `{since}` or null |
| `PUT /api/headcount-items/{item_id}/headcount` | `{number, split, finalize?, note?}` → the same as `GET`. `409 overridden`, `422 invalid_request` |
| `GET /api/headcount-items/{item_id}/history` | `{events: [{at, by, from, to, note}]}`, newest first |
| `PUT /api/vendors/{vendor_id}/ceremonies` | **Manage Setup**: `{ceremony_ids}` → the Vendor. `409 linked_items`, `422 fields.ceremony_ids` |
| `GET /api/vendors/{vendor_id}/sheet?ceremony=` | `{vendor: {id, name, kind}, ceremony: {id, name, date, start_time, city}, items: [{item_id, name, kind, finalized, number, split, finalized_at}]}`; `&format=csv` downloads it |
| `GET /api/settings/headcounts` | `{answered_elsewhere, local_silent, out_of_town_silent, ai_fallback}` |
| `PUT /api/settings/headcounts` | any of the rates (whole numbers 0 to 100) and, Super Admin only, `ai_fallback` (boolean) → all four; `403` for anyone else sending `ai_fallback`, `422 invalid_request` changes nothing |

`401` signed out; the fixed `403` without the Permission; `404 not_found` for an unknown or removed Ceremony or Item; `422 {"error": "invalid_request", "fields": …}` for a wrong name, Kind or switch.

## Access and privacy

- `manage_headcounts` (group Headcounts) is an Admin Role default, grantable by the Super Admin. It is not Household-scoped: the answers are counts over every invited Household, with no names.
- Health Notes are never read: the module doesn't import `health_notes`, and Spec 2.4's exposure guard walks the proposal route ([health-notes.md](health-notes.md)).
- Log lines (`headcount item added`, `edited`, `removed`, `headcount proposed`, `headcount refused`, `vendor sheet read`, `vendor ceremonies changed`) carry ids, counts and codes, never an Item's name. `headcount estimate` carries the provider, outcome (`ok`, `unavailable`), `error_kind`, `cache_hit`, `outside_india` and the time taken: never the prompt, aggregates, number or explanation. `headcount ai fallback changed` carries `on`/`off`.

## Screens

`web/src/Headcounts.tsx` (the split's type and labels are shared with the two files below in `headcountSplit.ts`): `/ceremonies/<id>/headcounts` (Items, add) and `/ceremonies/<id>/headcounts/<item>` (the proposal with **AI suggestion** and **Why this Expected number**, **Headcount for the Vendor** with its history and override controls in `HeadcountFinal.tsx`, edit (name, Vendor, Infants), remove; the Vendors serving the Ceremony with their sheets; `VendorSheet.tsx` at `/ceremonies/<id>/vendor-sheet/<vendor>` (print and CSV); **Ceremonies served** on Setup → Vendors; the numbers load with `?ai=false` first, then the suggestion), reached from **Vendors and Headcounts** on a Ceremony; `/settings/headcounts` (the rates, and for the Super Admin the fallback switch), linked from both and from Settings.

## Seed data

`seed_headcounts.py`: a Meals Item on the Muhurtham, and Meals, Seats and Return gifts Items on the Reception, with fixed ids (`item_id(key)`). The caterer serves the Muhurtham and Reception and the decorator the Reception; the meals and chairs Items are linked to them.

## Tests

- `api/tests/test_headcount_baseline.py`: the pure baseline, table-driven: each rule, the turnout threshold, rounding, the explanation.
- `api/tests/test_headcounts.py`: a hand-counted Ceremony against every number and split; Infants; other Ceremonies, home city and turnout through the API; the rates; removed and Proposed Households; a Health Note; refusals; log lines.
- `api/tests/test_headcount_aggregates.py` (buckets, ids, allow-list), `test_headcount_ai.py` (the API with the fake: what is sent, the switch, logs), `test_bedrock_headcount_estimator.py` (stubbed Bedrock: India profile, fallback, timeout, cache, bad answers, set-up states).
- `api/tests/test_headcount_finalize.py`: revise, finalize, notes, history, removal, the moved rule at its boundaries, `status`, the override, refusals and logs; the registry contract in `test_overrides.py`.
- `api/tests/test_vendor_sheet.py`: serving Ceremonies, the Item link, finalized-only sheet with no names, Sides or health data, CSV formula guard, refusals, logs.
- `api/tests/test_health_notes_exposure.py`, `web/src/VendorSheet.test.tsx`, `web/src/Headcounts.test.tsx`, `web/src/HeadcountFinal.test.tsx`, `web/e2e/headcounts.e2e.ts`.

## Known issues

- Fixed in review, before release: an edit ignored the override lock and finalizing (both now refused); the fallback also ran after a bad answer (now only when India's profile is unavailable); Diet, Side and plate parts were each rounded up and could exceed Expected (now largest remainder); a link made while the Vendor stopped serving answered `500` (now locked).
- The adapter is tested only against a stubbed client; the first real call is on staging (#312). Check that the chosen model answers within 10 seconds and returns the JSON asked for.
- The cache is per Lambda instance, so a cold start or a second instance asks again (a few paise).
