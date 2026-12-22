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
                 "assets": [{"id": "…", "kind": "card", "label": "…", "url": "…", "content_type": "image/png"}],
                 "external_links": {"photo_album": "https://…", "live_stream": "https://…"}}]}
```

- **Who is in it:** `Households.for_link(conn, household_id)`: name, Preferred Language, live Guests and their Age Groups; nothing staff wrote. A Household that is removed or not accepted gives nothing, and neither does a Guest Link whose Guest was removed: both answer `404 link_not_found`, exactly like an unknown link.
- **Which Ceremonies:** only `invitations.invited_in_household(conn, household_id)`, the resolver's form for a whole Household. An Excluded Guest simply doesn't have that Ceremony's id.
- **How they read:** `ceremonies.for_guest`, once per Ceremony, in programme order.
- **Assets and links (#206):** for those same Ceremonies only, `ceremony_assets.ready_assets` (ready, not retired or deleted, ordered for the page's language) with each file's label from `ceremony_assets.labels`, and `external_links.links_by_ceremony` (only the kinds set; `{}` when none). Every ready asset is shown, other languages' too. `url` is the public address; no storage key, uploader, size or retired flag is sent. No per-Household asset choice is recorded anywhere yet (Spec 4.4 may add one), so none is applied.
- Nothing about cost, Contacts or Staff Notes is in the answer (a test pins the exact keys).

## Answer routes and the gate slot: the two hooks for Spec 4.1

- **API:** a Magic Link route that writes takes `Depends(answer_scope)` instead of `link_scope`. It is the same check, flagged as an answer route; the Privacy Notice gate (#207) goes inside `magic_links.answer_scope` and so covers every one. `route_policy.answer_routes(app)` lists them, and the inventory fails for a Magic Link write route without the flag unless it is in `route_policy.NOT_ANSWERS` (for writes that must work before acceptance, like #168's language).
- **Web:** `useAnswerGate()` in `web/src/guest/answerGate.ts` gives `{open, notice}`. `LinkHome` renders `notice` in the gate slot before the Ceremonies; answer controls show only when `open`. Today it is always open with no notice.

## Web

`web/src/guest/`: `LinkPage.tsx` (reads the token, fetches, picks the language; checking, broken and failed states), `LinkHome.tsx` (the two homes), `CeremonyMedia.tsx` (a Ceremony card's images, which load lazily; videos, inline and fetched only on play; PDFs and External Links, in a new tab; a file that fails to load becomes a link), `LanguagePicker.tsx`, `HelpLine.tsx`. The language is `?lang=` when picked, else the Household's Preferred Language, else (no Household to go by) the browser's. Picking one rewrites `?lang=` and keeps the fragment; saving it as the Preferred Language is #168. A `404` is "This link doesn't work"; any other failure says to try again, so a server hiccup never tells a family its link is dead.

## Tests

- `api/tests/test_link_home.py`: both homes, Exclusion and Individual Invitation, Date and Venue to be announced, languages, removed Household or Guest, exact keys, logs, the answer-route inventory.
- `api/tests/cross_household.py`: the catalogue entry (another Household's link, revoked, none).
- `web/src/guest/LinkPage.test.tsx`, `CeremonyMedia.test.tsx`, `web/e2e/link.e2e.ts`, `link-assets.e2e.ts` (under the production CSP); screenshots `link-household`, `link-household-kn`, `link-guest`, `link-assets`, `link-broken`.

## Known issues

- The language picked on the page isn't saved for the Household yet (#168).
- A Ceremony Asset's label is staff-written and isn't translated.
- Playwright's Chromium may not decode MP4, so the e2e test checks only that the clip is fetched; playing it is checked by hand on a phone.
