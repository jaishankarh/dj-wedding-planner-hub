# Magic Links: the one link check and the cross-Household catalogue

Spec 0.2 (issue #6), ticket #155. Decisions: [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (one access check, 128-bit tokens stored only as hashes), [ADR-030](../../adr/030-magic-links-are-hash-links.md) (hash links: `/h#<token>`, `/g#<token>`, the token sent only in `X-Link-Token`). Related: [people and permissions](people-and-permissions.md) (the route policy and inventory), [logging and alarms](logging-and-alarms.md).

## What it does

Every Guest-facing request is scoped by its **Magic Link** in one place. A request's **Link Scope** is what its link lets it reach: one Household (a Household Link), or one Guest in it (a Guest Link). The pages a link opens are in [rsvp.md](rsvp.md) (Spec 4.3).

## Data

`magic_links` (migration `0014`, expand):

| Column | Meaning |
| :-- | :-- |
| `id` | the link's id (uuid) |
| `kind` | `household` or `guest` |
| `household_id` | the Household (plain uuid until Spec 2.1 adds the foreign key) |
| `guest_id` | the Guest, for a Guest Link only (a check enforces: set exactly when `kind = 'guest'`) |
| `token_hash` | HMAC-SHA-256 of the token under `LINK_HASH_KEY`, hex; unique. Never the token |
| `issued_at`, `issued_by` | when, and which User (null when the system or `issue-link` issued it) |
| `revoked_at`, `revoked_by` | when it stopped working, and who did it (null by: reissued by the system) |
| `issued_for` | the send the link was made for (`bulk-run:<id>:<household>:`), else null (migration `0047`, phase `expand`) |

`magic_link_tokens` (migration `0047`): `token_hash` (primary key), `link_id`, `created_at`. Further tokens of one link, one per further Bulk email carrying it. `resolve` accepts a hash from either table, and only while the link row is live.

Partial unique indexes `magic_links_one_live_household` and `magic_links_one_live_guest` allow at most one live (unrevoked) link per Household and per Guest, whatever races. One link can have several tokens. A Guest Link is separate from its Household's Household Link.

## Tokens

- 16 random bytes from `secrets` (128 bits), base64url without padding: **22 characters** (`[A-Za-z0-9_-]`; the last one is always `A`, `Q`, `g` or `w`).
- Only `HMAC-SHA-256(LINK_HASH_KEY, token)` is stored. A database leak alone gives no working link. The key is its own, never the code hash key (start-up refuses the same value).
- The token is returned once, by `issue`/`reissue`. It never goes into a log line (the request line logs the route template, and the logging module's pattern net masks token-shaped strings anyway), never into an API address and never into the database.
- Bulk Runs send Guest Links too (#385): a Guest's own email carries their Guest Link, through the same `sendable_link(household, guest_id, once=...)`.
- Every token is random, Bulk email's included. A retried hand-over or a second address gets another token of the same link (`add_token_on`), so nothing delivered stops working ([Bulk Runs](sending-account.md#bulk-runs-spec-45-191)). The ops function reads the same key.
- **Changing `LINK_HASH_KEY` breaks every link already sent.** Set it once per environment and never rotate it after invitations go out, except as a breach response ([RUNBOOK](../../RUNBOOK.md#suspected-data-breach)).

## The module: `api/src/wedding_api/magic_links.py`

```python
links = MagicLinks(engine, settings.link_hash_key, clock)   # app.state.links in the API
token = links.issue(household=hid)               # LookupError if a live one exists
token = links.issue(household=hid, guest=gid)    # a Guest Link
token = links.reissue(household=hid, guest=None, issued_by=user_id)  # revokes the live one, issues anew
scope = links.resolve(token)                     # LinkScope(link_id, kind, household_id, guest_id) or None
links.revoke(scope.link_id, revoked_by=user_id)  # False if already revoked
```

Every call reads the database: a revocation applies on the very next request; a reissued link works at once. `resolve` refuses anything that isn't 22 base64url characters before hashing.

## The dependency: `link_scope`

Every Magic Link route takes it: `def handler(scope: LinkScope = Depends(link_scope))`. It reads the token from the `X-Link-Token` header only (a token in the path, query string or a cookie is ignored), resolves it once, and gives the handler the Link Scope. A missing, malformed, unknown or revoked token gets the identical `404 {"error": "link_not_found"}` (so the API reveals nothing about which links exist, or that one was replaced), and a `link refused` log line with the route template only. Link answers carry `Cache-Control: no-store`. There is no rate limit on link lookups: 128-bit tokens can't be guessed.

The handler must then reach only data inside `scope.household_id` (and, for a Guest Link, what ADR-024 lets `scope.guest_id` see). Ids in a path or body are checked against the scope, never trusted.

**The privacy gate** (Spec 4.1, #207). Handlers take `gated_scope` (reads) or `answer_scope` (writes), not `link_scope`: the same check, then `409 {"error": "privacy_notice_required", "version": n}` until the link's Household (or, for a Guest Link, Guest) has accepted the current Privacy Notice. Only `route_policy.PRE_ACCEPTANCE` (the link's kind, the notice, accepting it) takes plain `link_scope`; the inventory fails a route on neither. `route_policy.answer_routes(app)` lists the writes. See [privacy-and-consent.md](privacy-and-consent.md).

## Endpoints

| Route | Policy | Answer |
| :-- | :-- | :-- |
| `GET /api/link` | `MAGIC_LINK` | `{"kind": "household" \| "guest"}`; a Household Link with an open Deletion Request adds `deletion_requested_at` |
| `GET /api/link/home` | `MAGIC_LINK` | the Household home or Guest home ([rsvp.md](rsvp.md)) |
| `GET /api/link/rsvp` | `MAGIC_LINK` | the Household's attendance answers ([rsvp.md](rsvp.md)) |
| `PUT /api/link/rsvp/attendance` | `MAGIC_LINK`, answer route | answer who is coming |
| `POST` / `DELETE /api/link/deletion-request` | `MAGIC_LINK`, answer route, Household Link only | Delete our details ([privacy-and-consent.md](privacy-and-consent.md)) |
| `GET /api/link/privacy-notice`, `POST …/accept` | `MAGIC_LINK`, `PRE_ACCEPTANCE` | the Privacy Notice ([privacy-and-consent.md](privacy-and-consent.md)) |
| `GET /api/link/consent-wording/{kind}` | `MAGIC_LINK` | the consent step's wording (#210) ([privacy-and-consent.md](privacy-and-consent.md)) |
| `GET /api/link/consents` | `MAGIC_LINK` | Your consents (#210) |
| `POST /api/link/consents/{consent_id}/withdraw` | `MAGIC_LINK`, answer route | take an optional Consent back (#210) |
| `POST /api/link/guests/{guest_id}/guardian-consent` | `MAGIC_LINK`, answer route | guardian consent for a minor (#211) |
| `PUT` / `DELETE /api/link/guests/{guest_id}/health-note` | `MAGIC_LINK`, answer route | add, replace or withdraw a Health Note, write-only (#210) ([health-notes.md](health-notes.md)) |
| `PUT /api/link/rsvp/guests/{guest_id}/stay` | `MAGIC_LINK`, answer route | Stay Window and Stay Need |
| `PUT /api/link/rsvp/guests/{guest_id}/travel` | `MAGIC_LINK`, answer route | Travel Need per Travel Leg |
| `PUT /api/link/rsvp/guests/{guest_id}/transfers` | `MAGIC_LINK`, answer route | Transfer Needs |

## Staff link management (Spec 4.3, #205)

`api/src/wedding_api/link_management.py`, over `MagicLinks`. All four need `manage_households`, take `require_household` (outside reach is `404 not_found`) and are in the staff cross-Household catalogue. Every answer is `Cache-Control: no-store`. `{household_id}` is under `/api/households/{household_id}/links`; without `guest_id` a request is about the Household Link.

| Route | Body | Answer |
| :-- | :-- | :-- |
| `GET …/links` | | `{"household": {"live", "issued_at", "issued_by": {"id", "name"} or null}, "guests": [{"guest_id", "name", "minor", "live", "issued_at", "issued_by"}]}`; never a token |
| `POST …/links` | `{"guest_id"?}` | `201 {"link"}`; `409 link_exists` if one is live (also when two requests race: the Household row lock, then the one-live-link index) |
| `POST …/links/reissue` | `{"guest_id"?}` | `200 {"link"}`; the old one stops at once (issues one if none was live) |
| `POST …/links/revoke` | `{"guest_id"?}` | `200 {}`; `409 no_live_link` |

- `link` is `<origin>/h#<token>` or `/g#<token>` (`magic_links.link_address`: `APP_ORIGIN`, else the dev web app; `issue-link` uses it too).
- **Shown once** (ADR-030): only the hash is stored, so the address is in the answer that issues it and nowhere else. No route reads a link back. If the builder chooses a keyed derivation later (#120), adding it is purely additive: a new way to make and re-read tokens for new links, with no change to what is stored for these.
- **Minors** (Age Group other than Adult) get `409 minor_no_guest_link` on issue and reissue, and on revoke when there is nothing to stop. A Guest not live in the Household is `404`, as is a removed or not accepted Household. A bad body is `422 invalid_request` with a code per field (unknown fields are refused, so a mistyped `guest_id` never acts on the Household Link).
- **Automatic revocation**, in `Households`, in the change's own transaction: a birth date or age that makes a Guest a minor (Bulk Import too), removing a Guest, removing a Household (all its links).
- Each change writes a Household history entry (`link_issued`, `link_reissued`, `link_revoked`; `guest_id` set for a Guest Link; `changes.link` is `household` or `guest`) and a `link issued` / `link reissued` / `link revoked` log line (`household`, `guest`, `by`, `kind`).
- **Web:** the **Links** section of the Household screen, `web/src/HouseholdLinks.tsx`. The issued link is held only until the next action.

### `sendable_link`, for sending (Specs 4.4, 4.5)

```python
managing = LinkManagement(engine, links, clock, settings.app_origin)
sent = managing.sendable_link(household_id, guest_id=None, actor_id=user.id)   # SendableLink(address, replaced)
managing.sendable_link(household_id, actor_id=user.id, once="bulk-run:<id>", since=confirmed_at)
```

With `keep_live=True` (the [Auto-Reply](triage-inbox.md#auto-reply): anyone can provoke one by writing in, so it must never break a link already sent) nothing is replaced: a live link gets another token, and one is issued only where none is live; `actor_id` is `None` (the history entry names nobody).

With `once`, the first call makes the link and later calls add a token to it; `LinkWithdrawn` (`link_revoked` or `link_replaced`) if it has since stopped, or if another link was issued or revoked after `since`.

The only way a message gets a link. It **issues** where none is live and otherwise **reissues**, and `replaced=True` then means the link in earlier messages has just stopped working, which the sender must warn about. Call it once per message actually being made to send, never for a preview. It checks no access (the caller has), writes the history and log lines, and raises `households.NotFound`, `MinorNoGuestLink` or `LinkExists` (a race: try again). Never store or log the address.

## Route policy and inventory

`route_policy.MAGIC_LINK` lists every Magic Link route; `GET /api/link` is its first entry. `undeclared_routes(app)` (the inventory test, [people-and-permissions](people-and-permissions.md)) now also fails for:

- a route in `MAGIC_LINK` that doesn't take `link_scope` (`GET /x: a Magic Link route must take link_scope`);
- a route that takes `link_scope` but isn't in `MAGIC_LINK` (`GET /x: takes link_scope but isn't in MAGIC_LINK`);
- a Magic Link write route (not `GET`) that takes plain `link_scope` and isn't in `NOT_ANSWERS` (`PUT /x: a Magic Link write route must take answer_scope`).

## The cross-Household test catalogue

`api/tests/cross_household.py` holds `CATALOGUE`: one `Entry` per Magic Link route, keyed by method and path template:

```python
Entry(
    "GET", "/api/households/{household_id}/guests",            # an example from a later spec
    aim=lambda t: Probe(path_params={"household_id": t.household.id}),
    ids_refusal=(404, {"error": "not_found"}),                 # the caller's link, another Household's ids
)
```

- `aim(target)` says how to point the request at a Household's data: path parameters and a JSON body built from a seed Household and one of its Guests.
- `ok_status` is what the caller's own link aimed at its own data answers (default 200).
- `ids_refusal` is what the route answers when the caller's link is aimed at another Household's ids; `None` for a route that takes no ids.

`api/tests/test_cross_household.py` runs every entry, with Household Links and with Guest Links:

1. the caller's own link aimed at its own Household must answer `ok_status` (the probe is live, so the refusals below mean something);
2. another Household's link aimed at this Household: `ids_refusal` if the route takes ids, and none of this Household's ids, names, emails or phones in the body;
3. the caller's link with another Household's ids: the same, for the other Household;
4. a revoked link: `404 {"error": "link_not_found"}` and no data;
5. no link, and the token in the query string instead: the same 404.

It also fails when a Magic Link route (listed or taking the dependency) has no entry (`uncovered_routes(app)`), and when an entry names a route that's no longer listed.

**Adding a Magic Link route (Spec 2.1 and later):** add `(METHOD, path)` to `MAGIC_LINK`, give the handler `Depends(gated_scope)` (a write: `answer_scope`), and add its `Entry` to `CATALOGUE` in the same change. Staff routes that reach Household data join the catalogue when Specs 2.1 and 2.2 add a staff side to the runner (Circles).

## Web: the link pages

`web/src/guest/LinkPage.tsx` at `/h` and `/g`: reads the token from `window.location.hash` (`linkToken` in `web/src/api.ts`) and calls `GET /api/link/home` (and, on `409`, shows the Privacy Notice) through `linkFetch(path, token)`, which sends it only in `X-Link-Token`. A missing or malformed token, or a 404, shows "This link doesn't work". What the pages show is in [rsvp.md](rsvp.md). CloudFront's app-routes function already serves the app shell for `/h` and `/g`; the fragment never reaches it. A `link` route in `web/e2e/routes.ts` issues a fresh link with `issue-link` first.

## Trying a link in dev: `wedding-ops issue-link`

```bash
uv run --project api wedding-ops issue-link --household household-001
uv run --project api wedding-ops issue-link --household household-002 --guest guest-002-1
# {"command": "issue-link", "result": "issued", "kind": "guest", "link": "http://127.0.0.1:5173/g#..."}
```

Seed keys come from the Seed Cast ([seed data](seed-data.md)): `household-001` … and `guest-<nnn>-<n>` (the Known Seed Guest is `guest-known` in `household-001`). It reissues, so running it again replaces the link. The link uses `APP_ORIGIN` when set, else the dev web app. It refuses (exit 2) unless `APP_ENV` and the Environment Marker both say `dev`, so no token is ever printed in staging or production, and the ops function doesn't offer it at all. Only standard output carries the token; the `ops command` log line has the command and result.

## Settings

`LINK_HASH_KEY` (SSM `/wedding/<env>/link-hash-key`, SecureString, at least 32 characters, not the code hash key). Staging and production refuse to start without it (`check_sign_in_secrets`); dev has an obviously fake fixed value. See [getting-started](../getting-started.md).

## Tests

- `api/tests/test_magic_links.py`: the module (token shape and randomness, only hashes stored and keyed, resolve, revoke, reissue, one live link per Household and Guest, the database's own refusal).
- `api/tests/test_link_route.py`: `GET /api/link` (kinds, the identical 404s, no-store, a token in query, path or cookie ignored, no token in any log line).
- `api/tests/test_link_management.py` (staff routes, minors, automatic revocation, the race, `sendable_link`), `web/src/HouseholdLinks.test.tsx`, `web/e2e/household-links.e2e.ts`; screenshots `household-links`, `household-link-replace`, `household-link-shown`.
- `api/tests/test_cross_household.py` with the catalogue `api/tests/cross_household.py`.
- `api/tests/test_ops.py` (`issue-link`), `test_migrations.py` (`0014` from `0013` and from empty), `test_super_admin_config.py` (the start-up refusal).
- `web/src/guest/LinkPage.test.tsx`, `web/e2e/link.e2e.ts`.
- The release-compat smoke calls Magic Link routes with a dev Household Link it issues in-process.

## Known issues

- **Fixed (#191):** Bulk tokens were an HMAC of the run and Household under the link hash key, so a key holder could rebuild live links, against ADR-030's random tokens. They are now random, one per email, all of one link.
- A release from before migration `0047` opens only a link's first token: after rolling back, the second and later emails of a Bulk Run show "This link doesn't work" until the newer release is back.
- An issued link can be seen only when it is issued: showing or sending it again means reissuing it, which breaks the earlier copy. Deriving the token from the link's id with a second key (so the app can show the same link again) is still open on #120; #205 built "shown once", and derivation can be added later without changing what exists.
- A Guest who becomes a minor without being edited (the first Ceremony's date moves, or the Age Group bands change) keeps a live row for their Guest Link until someone stops it under **Links**, but it opens nothing: `Households.link_guest_ids`, asked by every route that shows or writes anything, refuses a minor's own link.
- In dev, React's StrictMode runs the page's effect twice, so `GET /api/link/home` is called twice; production builds call it once.
