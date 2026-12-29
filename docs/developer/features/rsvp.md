# RSVP and the link pages

Spec 4.3 (issue #24). Decisions: [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (one link check, consent first), [ADR-030](../../adr/030-magic-links-are-hash-links.md) (hash links), [ADR-019](../../adr/019-invitations-before-ceremony-dates.md) (Date to be announced), [ADR-022](../../adr/022-assistance-requests-approval-and-super-admin-override.md) (a Guest Link answers for its whole Household). Related: [Magic Links](magic-links.md), [invitations](invitations.md), [ceremonies](ceremonies.md), [translations](translations.md).

## What it does

A Household Link (`/h#<token>`) opens the **Household home**; a Guest Link (`/g#<token>`) opens the **Guest home**. Both show one Household: its name, its Guests with their Age Group, and per Guest the Ceremonies they are invited to. A Guest Link opens on its own Guest and lists the others after, because it may answer for all of them.

## `GET /api/link/home` (#195)

`api/src/wedding_api/link_home.py`, Magic Link, read only. `?lang=en|kn|ta|hi` picks the language of the Ceremonies' text; without it, or for any other value, it is the Household's Preferred Language.

```json
{"kind": "guest", "language": "kn", "opens_on": "<guest id or null>",
 "household": {"name": "…"},
 "guests": [{"id": "…", "name": "…", "age_group": "adult", "ceremonies": ["<ceremony id>"]}],
 "ceremonies": [{"id": "…", "name": "…", "kind": "marriage", "city": "…", "date": "…", "date_tba": false,
                 "start_time": "…", "venue": "…", "venue_tba": false,
                 "assets": [{"id": "…", "kind": "card", "language": null, "url": "…", "content_type": "image/png"}],
                 "external_links": {"photo_album": "https://…", "live_stream": "https://…"}}]}
```

- **Who is in it:** `Households.for_link(conn, household_id)`: name, Preferred Language, live Guests and their Age Groups; nothing staff wrote. A Household that is removed or not accepted gives nothing, and neither does a Guest Link whose Guest was removed: both answer `404 link_not_found`, exactly like an unknown link.
- **Which Ceremonies:** only `invitations.invited_in_household(conn, household_id)`, the resolver's form for a whole Household. An Excluded Guest simply doesn't have that Ceremony's id.
- **How they read:** `ceremonies.for_guest`, once per Ceremony, in programme order.
- **Assets and links (#206):** for those same Ceremonies only, `ceremony_assets.ready_assets` (ready, not retired or deleted, ordered for the page's language) and `external_links.links_by_ceremony` (only the kinds set; `{}` when none). Every ready asset is shown, other languages' too. The page names each one from the Catalogue by its kind (*Invitation card*, *Picture*, *Video*) and its language's own name; the staff-written label is never sent. `url` is the public address; no storage key, uploader, size or retired flag is sent. No per-Household asset choice is recorded anywhere yet (Spec 4.4 may add one), so none is applied.
- Nothing about cost, Contacts or Staff Notes is in the answer (a test pins the exact keys).

## Attendance and the RSVP module (#196)

`api/src/wedding_api/rsvp.py` is the **only writer of RSVP answers** (seed steps aside). `read(conn, scope, now)` gives what a link may see; `answer_attendance(conn, actor, household_id, answers, now=None)` writes in the caller's transaction and returns how many answers changed. An `Actor` is `household_link`, `guest_link` or `staff`, with the link's or User's id, `how` (`app`, `phone`, `in_person`, `message`), a Guest Link's own Guest, and a staff User's Role (for the override lock). Staff recording calls the same function, after its own Permission and reach checks ([below](#staff-routes-199)).

**Data** (migration `0043`, expand): `attendance` (`guest_id`, `ceremony_id` as the key; `answer` `attending` or `not_attending`; `actor_kind`, `link_id` or `user_id`, `how`, `on_behalf` (true for staff), `at`). No row means not yet answered. The same migration adds `household_history.link_id`. Migration `0055` (expand) lets `how` also be `message`, here and on `household_history`, and sets the Enter RSVPs default Roles to Admin and Inviter unless the Super Admin had ever saved the Enter RSVPs rules (below).

| Route | Notes |
| :-- | :-- |
| `GET /api/link/rsvp` | `{answers: [{guest_id, ceremony_id, answer, by: {kind, name?}, at, on_behalf, overridden}]}`: only pairs the resolver still gives, live Guests. `name` is the Guest of a Guest Link, or the staff person. |
| `PUT /api/link/rsvp/attendance` | Answer route. `{answers: [{guest_id, ceremony_id, answer}]}` (1 to 500), answers as above. All or nothing. |

- **Who may answer what:** a Household Link and a Guest Link answer for any Guest of their own Household (ADR-022, 2026-12-20).
- **Refusals:** a Guest or Ceremony outside the link's Household, unknown, or not given by the resolver; a removed or Proposed Household; a Guest Link whose Guest is removed or now a minor; a link revoked while its answer was on the way (`magic_links.is_live_on`, asked again under the lock): all `404 link_not_found`, nothing written. The Household check is `Households.link_guest_ids` (locks the row for a write), shared with `link_home`. A wrong body is `422` `invalid_body`, `unknown_answer` or `duplicate_answer`, never echoing what was sent.
- **Only changes write:** an unchanged answer keeps who and when. Each change appends an `attendance_answered` Household history entry (Guest, Ceremony, old and new), with `link_id` for a link; the history read names it "Household Link" or "<name>'s Guest Link".
- **Super Admin Override:** kind `attendance`, target `<guest id>:<ceremony id>`, value `{"answer": …}` ([super-admin-override.md](super-admin-override.md)). A batch that changes an overridden answer is `409 overridden`; sending it unchanged is fine.
- A Date to be announced Ceremony takes answers, and there is no deadline check. Answers for a Ceremony a Guest is no longer invited to are kept, not shown.
- Logs: `attendance answered` with `household`, `actor_kind`, `count`.

## Stay Window, Stay Need and Assistance Requests (#200)

`rsvp.answer_stay(conn, actor, household_id, guest_id, body, now)` behind `PUT /api/link/rsvp/guests/{guest_id}/stay` (answer route). Either link sets both for any Guest of its Household.

Body: `{"window"?: {"arrival", "departure"}, "need"?: "host_arranged" | "self_arranged" | "not_needed"}`, at least one. ISO dates; equal dates mean "same day". The answer is the `GET /api/link/rsvp` body.

| Refusal | When |
| :-- | :-- |
| `404 link_not_found` | A Guest outside the Household, unknown or not an id; a dead link, as for attendance. |
| `409 stay_not_open` | The Guest attends no Ceremony with a date (ADR-019). |
| `422 stay_window_misses_ceremony` | The window leaves out a dated Ceremony the Guest attends. |
| `422 invalid_dates` | Not dates, departure before arrival, or more than 60 days (a mistyped year). |
| `422 invalid_body`, `unknown_need` | A wrong body. Nothing sent is echoed. |

- `GET /api/link/rsvp` (and both writes) add `stays`: one entry per attending Guest, `{guest_id, open, first_date, last_date, window: {arrival, departure, by, at, on_behalf} | null, need: {value, by, at, on_behalf} | null, request: "requested" | "withdrawn" | null, misses_ceremony}`. `open` is false while every Ceremony they attend is Date to be announced.
- **A window that no longer covers:** a stored window is not re-checked when attendance, an Invitation or a Ceremony date changes, and never blocks another save. `misses_ceremony` is true while it leaves out a dated Ceremony the Guest attends; the link page then shows the Catalogue's `stay.covers` text under the dates, and the staff panel says "Doesn't cover every day they are attending".
- **Data** (migration `0056`, expand): `stay_windows` and `stay_needs`, one row a Guest (no row means not yet answered), with the same provenance as `attendance`. Each change appends a `stay_answered` history entry; an unchanged answer writes nothing.
- **Assistance Requests** (`assistance.py`, the only writer): `assistance_requests(id, kind, guest_id, source, state, actor_kind, link_id, user_id, how, requested_at, updated_at)`. `kind` is `stay`, `leg` (#201) or `transfer` (#202); `source` names the answer within the kind (empty for stay; the leg's or transfer's identity for the others). At most one `requested` row per Guest, kind and source (a partial unique index). `sync(conn, kind, guest_id, wanted, requested_by, now, source)` creates or withdraws; a withdrawn row is kept and asking again makes a new one. `requested_by` is the source answer's provenance. Spec 6.2 adds Approved and Declined to the state check; the unconfirmed flag comes with #204.
- A stay request is wanted while the Stay Need is Host-arranged **and** the Guest attends a dated Ceremony. It is re-checked on every stay write, and on every attendance save for **every Guest named in the batch**, changed or not, so "Not attending" withdraws it and coming back asks again. Removing a Guest or a Household withdraws all their Requested requests of every kind, in the same transaction (`assistance.withdraw_all`).
- **The gap:** nothing else re-checks. A lost Invitation, a cleared or moved date, a changed home city or Gateway leaves a request as it was until the next save naming that Guest (and a Guest with no Invitation left can't be named), so Spec 6.2's queue must re-check each request before showing it.
- **Staff:** the panel and its attendance write carry `stays` (with `how`, and including Guests no longer attending who have an answer or request) only for holders of Request Assistance or Enter RSVPs; the panel also opens to Request Assistance alone.
- **Web:** `web/src/guest/Stay.tsx` (inside `Attendance`, which holds the responses), one form and Save button per Guest; `RsvpPanel.tsx` shows them read only.
- **Tests:** `api/tests/test_rsvp_stay.py`, `test_seed.py`, `cross_household.py`, `web/src/guest/Stay.test.tsx`, `web/e2e/link.e2e.ts`; screenshots `link-household-answered`, `link-stay-kn`, `household-rsvp`.
- **Seed:** in the 13th Household one Guest asks for a stay and one arranges their own.

## Travel Need per Travel Leg (#201)

`rsvp.answer_travel(conn, actor, household_id, guest_id, body, now)` behind `PUT /api/link/rsvp/guests/{guest_id}/travel` (answer route). Either link answers for any Guest of its Household (ADR-022).

Body: `{"legs": [{"direction", "from", "to", "need"}]}` (1 to 50), `need` as the Stay Need's. All or nothing; only changed answers are written. The answer is the `GET /api/link/rsvp` body.

| Refusal | When |
| :-- | :-- |
| `404 link_not_found` | A Guest outside the Household, unknown or not an id; a dead link. |
| `409 travel_not_open` | The Guest attends no Ceremony with a date. |
| `409 travel_leg_changed` | A named leg isn't one of the Guest's now (something moved while the page was open). The page reloads the legs. |
| `422 invalid_body`, `unknown_need`, `duplicate_answer` | A wrong body. Nothing sent is echoed. |

**Derivation** (`travel_legs.derive(home_city, cities, gateways)`, pure, table-tested; derived on every read, never stored). `cities` are those of the dated Ceremonies the Guest attends and is still invited to, in programme order; visits in a row to one city count once, and cities are compared ignoring case and spacing.

- `outbound` (home to the first city), `between` (consecutive cities that differ), `return` (last city to home). No leg whose two ends are the same place.
- No home city (`households.home_city`): no `outbound` or `return` leg; `home_known` is false and the page says so.
- **Gateways:** `travel_legs.gateways_for(conn, city)` is the "Gateways for a city" provider. It returns none until Spec 6.1 (#33) calls `set_gateway_provider`. The first Gateway of the destination city splits a leg; the `return` leg is split at the Gateway of the city it leaves, so it goes back the same way. A Gateway that is one end of the leg splits nothing.

**Leg identity** is (direction, from, to), per Guest, matched by casefolded names (`Leg.key`). `travel_needs` (migration `0057`, expand) is keyed by it, with the names as shown and the same provenance as `stay_needs`. City names are never translated.

- **Stale answers:** a row whose key is neither a derived leg nor the whole of a split one. Kept, not sent to links; the staff panel lists them under `stale`. Its request is Withdrawn on the next save of that Guest's attendance, stay or travel. If the leg is derived again, the answer (and, on the next save, the request) comes back.
- **Split legs:** nothing is copied in the database. A part with no row of its own takes the whole leg's row on read, and carries `split_from: {from, to}`; that is what the check banner (#204) lists. Until the next save the whole leg's request state shows on both parts; the save withdraws it and opens one per Host-arranged part.
- **Assistance Requests:** kind `leg`, `source` is the leg key as JSON. wanted while the leg is derived and its answer is Host-arranged, re-checked on every attendance, stay, travel and transfer save (the gap [above](#stay-window-stay-need-and-assistance-requests-200) applies).
- **Read shape:** `GET /api/link/rsvp` adds `travel: [{guest_id, open, home_known, legs: [{direction, from, to, need: {value, by, at, on_behalf} | null, request, split_from}]}]`, one entry per attending Guest. The staff panel (holders of Request Assistance or Enter RSVPs) adds `how`, `stale`, and Guests no longer attending who have an answer.
- Each change appends a `travel_answered` history entry (`travel_leg` "A to B", `travel_need`). Logs: `travel answered` with `household`, `actor_kind`, `count`.
- **Web:** `web/src/guest/Travel.tsx` (a "Journey for" card per Guest under their stay card, one Save button); `RsvpPanel.tsx` shows **Travel Legs** read only.
- **Tests:** `api/tests/test_travel_legs.py`, `test_rsvp_travel.py`, `test_seed.py`, `cross_household.py`, `web/src/guest/Travel.test.tsx`, `web/src/Rsvp.test.tsx`, `web/e2e/link.e2e.ts`; screenshots `link-household-answered`, `link-stay-kn`, `household-rsvp`.

## Transfer Needs (#202)

`rsvp.answer_transfers(conn, actor, household_id, guest_id, body, now)` behind `PUT /api/link/rsvp/guests/{guest_id}/transfers` (answer route). Either link answers for any Guest of its Household (ADR-022).

Body: `{"transfers": [{"ceremony_id", "kind", "need", "place"?, "city"?, "time"?}]}` (1 to 200). `kind` is `arrival`, `to_ceremony`, `from_ceremony` or `departure`; `need` is `needed` or `not_needed`. A needed ride gives `place` (up to 200 characters), `city` (up to 120) and `time` (`HH:MM`); a not needed one gives none. All or nothing; only changed answers are written. The answer is the `GET /api/link/rsvp` body.

| Refusal | When |
| :-- | :-- |
| `404 link_not_found` | A Guest outside the Household, unknown or not an id; a dead link. |
| `409 transfer_not_open` | A named Ceremony isn't one with a date that the Guest attends and is invited to. |
| `422 place_required`, `city_required`, `time_required` | A needed ride missing (or blank in) one of them. |
| `422 invalid_time`, `place_too_long`, `city_too_long`, `unknown_need`, `unknown_kind`, `duplicate_answer`, `invalid_body` | A wrong body. Nothing sent is echoed. |

- **Asked:** the four kinds for each dated Ceremony the Guest attends, in programme order; arrival and departure are per Ceremony too, not per city.
- **Data** (migration `0058`, expand): `transfer_needs`, keyed by (`guest_id`, `ceremony_id`, `kind`), with `need`, `place`, `city`, `pickup_time` and the same provenance as `stay_needs`; no row means not yet answered. A check constraint keeps the three details present exactly when needed, so **Not needed** erases them. The date of an arrival or departure isn't stored (see the Stay Window). Spec 6.1 turns the typed place into a pinned Place.
- **Assistance Requests:** kind `transfer`, `source` is `<ceremony id>:<kind>`. wanted while the ride is needed and the Guest attends that dated Ceremony, re-checked on every attendance, stay, travel and transfer save (the same gap). A changed place or time keeps the same request.
- **Personal data:** typed places are never logged, never in a URL, and not copied into history. Each change appends a `transfer_answered` entry (Guest, Ceremony, ride, and either old and new need or "Place or time changed"). Logs: `transfer answered` with `household`, `actor_kind`, `count`.
- **Read shape:** `GET /api/link/rsvp` adds `transfers: [{guest_id, open, rides: [{ceremony_id, kind, city, need: {value, place, city, time, by, at, on_behalf} | null, request}]}]`, one entry per attending Guest (`city` outside `need` is the Ceremony's). The staff panel (holders of Request Assistance or Enter RSVPs) adds `how`, each ride's `ceremony` name, `stale` (answers for Ceremonies no longer attended) and Guests no longer attending who have one.
- **Web:** `web/src/guest/Transfers.tsx` (a "Local rides for" card per Guest under their journey card, one Save button); `RsvpPanel.tsx` shows **Transfer Needs** read only.
- **Tests:** `api/tests/test_rsvp_transfers.py`, `test_seed.py`, `test_migrations.py`, `cross_household.py`, `web/src/guest/Transfers.test.tsx`, `web/src/Rsvp.test.tsx`, `web/e2e/link.e2e.ts`; screenshots `link-household-answered`, `link-stay-kn`, `household-rsvp`.
- **Seed:** in the 13th Household one Guest asks for a ride from a made-up station and needs none back.

## Staff routes (#199)

`api/src/wedding_api/rsvp_staff.py`. The write and the summary need **Record Attendance** or **Enter RSVPs**; the panel's `GET` also opens to **Request Assistance** alone (`require_household` and `require_any`). Without one of these (Coordinators, by default) the answer is `403`, signed out `401`, and a Household outside the caller's reach `404`. A holder of only Request Assistance gets no `answers` key: seeing attendance needs Record Attendance or Enter RSVPs (the `stays`, `travel` and `transfers` it does get still show who is attending something).

| Route | Notes |
| :-- | :-- |
| `GET /api/households/{household_id}/rsvp` | `{household: {id, name}, guests: [{id, name, age_group, ceremonies}], ceremonies: [{id, name, date, date_tba, …}], answers}`. Answers are the link's shape (`rsvp.answers_of`) plus `how` and `override` (`{since}` or `null`), which links are not given. |
| `PUT /api/households/{household_id}/rsvp/attendance` | `{how: "phone" \| "in_person" \| "message", answers: [{guest_id, ceremony_id, answer}]}`. Returns the same body as the read. `422` `invalid_request` with `fields.how` (`required` or `invalid_how`) or `unknown_answer` for the answers; `404` for a pair not invited or outside the Household; `409` for an overridden answer. Writes through `answer_attendance` with a `staff` Actor: provenance, history and the override lock are the same as for links. |
| `GET /api/rsvp/summary` | `{ceremonies: [{id, name, date, date_tba, attending, not_attending, unanswered}], households: [{id, name, invited, answered, status}]}` over `access.household_reach`, sorted by name, not paged. `status` is `not_invited`, `not_answered`, `partly` or `answered`. Counts are of invited Guest and Ceremony pairs (`invitations.invited_pairs_sql`), not Headcounts. |

Stay answers, Travel Legs, Transfer Needs and request states are added for some Permissions ([above](#stay-window-stay-need-and-assistance-requests-200)); the routes never return bookings or costs.

**Web**: `web/src/RsvpPanel.tsx` on the Household screen and the Circle Household view (renders nothing without either Permission), with the Super Admin's Override and Lift. On `409 overridden` from a save (an override made while recording) it reloads, drops the choices for overridden answers, sends the rest (again while another is refused; each try has fewer) and names those not saved whose value differs from the override's; `web/src/RsvpSummary.tsx` at `/rsvp`, linked from Home. Staff screens are English only.

## Answer routes and the privacy gate

A Magic Link route that writes takes `Depends(answer_scope)`, one that reads `Depends(gated_scope)`: both refuse with `409 privacy_notice_required` until the link has accepted the Privacy Notice, and the notice is then the whole link page ([privacy-and-consent.md](privacy-and-consent.md)). `route_policy.answer_routes(app)` lists the answer routes, and the inventory fails for a Magic Link write route without the flag unless it is in `route_policy.NOT_ANSWERS`.

## Web

`web/src/guest/`: `LinkPage.tsx` (reads the token, fetches, picks the language; checking, broken and failed states), `LinkHome.tsx` (the two homes), `CeremonyMedia.tsx` (a Ceremony card's images, which load lazily; videos, inline and fetched only on play; PDFs and External Links, in a new tab; a file that fails to load becomes a link), `LanguagePicker.tsx`, `HelpLine.tsx`. The language is `?lang=` when picked, else the Household's Preferred Language, else (no Household to go by) the browser's. Picking one rewrites `?lang=` and keeps the fragment; saving it as the Preferred Language is #168. A `404` is "This link doesn't work"; any other failure says to try again, so a server hiccup never tells a family its link is dead.

`Attendance.tsx` holds the answers for the page. Each Ceremony card has a row per invited Guest (two `aria-pressed` buttons; nothing pressed and "Not answered yet" when unanswered; who last changed it and when). **Everyone is coming to everything** fills every row not overridden. Choices stay on the page until the one **Save answers** button (sticky at the bottom); a failed save keeps them, and a `409` reloads the answers and keeps the rest, and a `404` asks for the page again: a stopped link then shows "This link doesn't work", a changed invitation shows its current rows with the choices kept. A choice made while a save is on its way stays to be saved. Until the answers load, a card shows "Invited: names".

## Tests

- `api/tests/test_link_home.py`: both homes, Exclusion and Individual Invitation, Date and Venue to be announced, languages, removed Household or Guest, exact keys, logs, the answer-route inventory.
- `api/tests/cross_household.py`: the catalogue entry (another Household's link, revoked, none).
- `web/src/guest/LinkPage.test.tsx`, `CeremonyMedia.test.tsx`, `web/e2e/link.e2e.ts`, `link-assets.e2e.ts` (under the production CSP); screenshots `link-household`, `link-household-kn`, `link-guest`, `link-assets`, `link-broken`.

- `api/tests/test_rsvp.py`: answering through both links, what's refused, provenance and history, override, logs; `cross_household.py` has both routes; `test_seed.py` and `test_migrations.py` cover the seed and `0043`.
- `web/src/guest/Attendance.test.tsx`, `web/src/HouseholdHistory.test.tsx`, `web/e2e/link.e2e.ts`; screenshot `link-household-answered`.

- `api/tests/test_rsvp_staff.py` (the staff routes, Permission defaults, summary agreeing with the panels, logs); `cross_household.py` `STAFF_CATALOGUE`; `test_migrations.py` covers `0055`.
- `web/src/Rsvp.test.tsx`, `web/e2e/rsvp-staff.e2e.ts`; screenshots `household-rsvp`, `household-rsvp-record`, `household-rsvp-override`, `circle-rsvp`, `circle-rsvp-record`, `rsvp-summary`, `rsvp-summary-inviter`.

**Seed** (`seed_rsvps.py`): four Households answered by `admin-1` by phone or in person (the 11th all attending, the 10th partly, the 13th mixed, the 5th not attending); the rest, the Known Seed Guest's included, unanswered.

## Known issues

- **Fixed before release:** an override made while staff were recording made **Save attendance** answer `409` every time, with the overridden choice greyed out and no way to drop it but Cancel, losing the rest.
- Erasure (#213) must register an eraser for `attendance`, `stay_windows`, `stay_needs`, `travel_needs`, `transfer_needs` and `assistance_requests` (the history entries hold Guest names too).
- Requests are re-checked only on a save naming the Guest ([the gap](#stay-window-stay-need-and-assistance-requests-200)): after a Schedule Change, a changed home city, Invitation, date or Gateway a `requested` record can point at a leg, ride or stay that no longer applies. Spec 6.2's queue must derive the legs, check the Guest still attends a dated Ceremony, and skip the rest.
- If a Gateway is removed after a split part was answered, the parts' answers go stale and the whole leg's older answer (if any) shows again.
- Stay answers have no Super Admin Override kind yet.
- The RSVP summary is not paged; it is one query per reach, fine for one wedding's Households.
- The language picked on the page isn't saved for the Household yet (#168).
- Playwright's Chromium may not decode MP4, so the e2e test checks only that the clip is fetched; playing it is checked by hand on a phone.
- Fixed before release: the Enter RSVPs description, My access, the glossary and the manuals promised "a whole RSVP" on a Household's behalf; staff can't enter travel, stay or transfer answers yet (#203). The wording now names what holders can record and what they only see.
- Fixed before release: the Request Assistance description (and the Admin manual's Triage Inbox steps) promised that staff could enter travel, stay and transfer answers, which no screen or route does yet (#203). The wording now says it shows them. The registry holds the wording, so there is no stored copy to update.
- Fixed before release: migration `0055` turned Enter RSVPs back on for Admins and Inviters where the Super Admin had deliberately left the default empty. It now leaves any rules they ever saved. Where they had only changed who may ask, the default stays empty too: tick the Roles under **Holds it by default** (Super Admin manual).
- Fixed before release: after `stay_window_misses_ceremony` the stay card named the days it had loaded with, so a Ceremony moved meanwhile gave a refusal that didn't say what would be accepted. The page now reloads the answers and names the current days, keeping what was typed. Only the link pages can send a Stay Window.
- Fixed before release: a change made on a travel, stay or ride card while its save was on the way was overwritten by the response, and it re-enabled Save mid-save. The cards now do as the Attendance rows do: one save at a time, what the server took is taken over, and whatever was changed since stays on the page as **Changes not saved yet**. On the stay card the dates and "same day" stay together; a ride touched meanwhile keeps its typed place, city and time even where the save just made (Not needed) erased them.
- Fixed before release: a travel, stay or ride save made after the Privacy Notice had changed showed only that saving failed, until the page was reloaded. The page now shows the new notice, as an attendance save does.
