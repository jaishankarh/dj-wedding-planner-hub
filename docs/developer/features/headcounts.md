# Headcounts

Spec 6c.1 (#44). Built so far: Headcount Items and the Confirmed and Maximum of each one's Proposed Headcount (#300). Still to come: Expected from the rules baseline (#304), the AI suggestion (#310), revise, finalize and history (#317), Vendors per Ceremony and the Vendor sheet (#325), journey Items (#327).

## How it works

`api/src/wedding_api/headcounts.py` is the Headcount module; `headcounts_routes.py` holds its routes. Functions take the caller's connection; nothing is cached, so a proposal follows each answer at once.

- `items`, `add_item`, `edit_item`, `remove_item`: Headcount Items. An edit changes the name or *include Infants*, never the Kind. Removal sets `removed_at`; a removed Item, or one of a removed Ceremony, is `not_found`.
- `invitees(conn, ceremony_id, today)`: one `Invitee` (ids, Side, Diet, Food Needs, Age Group, answer) per invited Guest. No names, Contacts or addresses.
- `tally(invitees, kind, include_infants)`: the counting rules, a pure function.
- `proposal(conn, item_id, today)`: the Item plus the numbers.

Who is invited comes from the Invitation resolver ([invitations.md](invitations.md), `invited_guests`) and answers from the RSVP module ([rsvp.md](rsvp.md), `answers_for`). Ages use the Age Group bands on C (`age_groups.first_ceremony_date`; today while no Ceremony is dated).

## Counting rules

| Number | Who |
| :-- | :-- |
| Confirmed | invited and attending |
| Maximum | invited and not answered Not attending (so attending plus not yet answered) |
| Expected | `null` until the rules baseline (#304); `explanation` and `ai` likewise |

- Excluded Guests, removed Guests, and Households that are removed or not accepted never count, so neither do Proposed or erased Households. (Erasure, #213, isn't built: today an erased Household means a removed one.)
- **Diet** not answered counts as Veg (builder decision, 2026-12-20).
- **Food Needs** are counted per need, so a Guest may count in several.
- **Side** is the Guest's Side.
- **Meals** numbers are plates. `plates.adult` is Adults and Teens, `plates.child` Children. Infants get no plate: they are left out of the total and of the Diet, Food Need and Side splits, and counted in `plates.infant`. A Meals Item can't include Infants.
- **Seats, Return gifts, Other** count people and leave Infants out unless *include Infants* is on. `plates` is `null`.

## Data

`headcount_items` (migration `0049`): `ceremony_id`, `kind` (`meals`, `seats`, `return_gifts`, `other`), `name` (1 to 80 characters), `include_infants`, who made it and when, `removed_by`, `removed_at`. No Guest or Household data, so no eraser.

## Endpoints

All need **Manage Headcounts**.

| Method and path | Does |
| :-- | :-- |
| `GET /api/ceremonies/{ceremony_id}/headcount-items` | `{"items": [{id, ceremony_id, name, kind, include_infants}]}`, oldest first |
| `POST /api/ceremonies/{ceremony_id}/headcount-items` | `{name, kind, include_infants?}` → `201` the Item |
| `PATCH /api/headcount-items/{item_id}` | `{name?, include_infants?}` → the Item |
| `DELETE /api/headcount-items/{item_id}` | `204` (marked removed) |
| `GET /api/headcount-items/{item_id}/proposal` | `{item, confirmed, expected, maximum, by_diet, by_food_need, by_side, plates, explanation, ai}`; each split and plate value is `{confirmed, expected, maximum}` |

`401` signed out; the fixed `403` without the Permission; `404 not_found` for an unknown or removed Ceremony or Item; `422 {"error": "invalid_request", "fields": …}` for a wrong name, Kind or switch.

## Access and privacy

- `manage_headcounts` (group Headcounts) is an Admin Role default, grantable by the Super Admin. It is not Household-scoped: the answers are counts over every invited Household, with no names.
- Health Notes are never read: the module doesn't import `health_notes`, and Spec 2.4's exposure guard walks the proposal route ([health-notes.md](health-notes.md)).
- Log lines (`headcount item added`, `edited`, `removed`, `headcount proposed`, `headcount refused`) carry ids, counts and codes, never an Item's name.

## Screens

`web/src/Headcounts.tsx`: `/ceremonies/<id>/headcounts` (Items, add) and `/ceremonies/<id>/headcounts/<item>` (the proposal, rename, remove), reached from **Vendors and Headcounts** on a Ceremony.

## Seed data

`seed_headcounts.py`: a Meals Item on the Muhurtham, and Meals, Seats and Return gifts Items on the Reception, with fixed ids (`item_id(key)`).

## Tests

- `api/tests/test_headcounts.py`: a hand-counted Ceremony against every number and split; Infants; removed and Proposed Households; a Health Note; refusals; log lines.
- `api/tests/test_health_notes_exposure.py`, `web/src/Headcounts.test.tsx`, `web/e2e/headcounts.e2e.ts`.

## Known issues

- None yet.
