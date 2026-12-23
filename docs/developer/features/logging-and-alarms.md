# Logging and alarms

Spec 0.2 (issue #6), ticket #148 (the logging module and request IDs). Client error reports (#149) and the Error Alarms with saved Logs Insights queries (#151) build on this page and have their own sections below. Decision: [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (one logging module, scrubbed at the source, CloudWatch in Mumbai); related: [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) (logs stay in India or scrubbed).

## What it does

Every log line of the API and the ops function (and later every job) is written by one module, `api/src/wedding_api/logs.py`, as one JSON object on one line. The module scrubs each line **before it exists**: only fields of a known safe kind are written as given, everything else is masked, and a pattern net masks anything shaped like an email, a phone number, a long digit run or a token. A **Request ID** follows one call from the browser to the API and into the ops function, so one failure can be followed across components in CloudWatch Logs Insights.

The logs themselves are seen by no Role in the app; the Tech Deputies' steps are in [RUNBOOK → Something is failing: read the logs](../../RUNBOOK.md#something-is-failing-read-the-logs). The one thing people see is the **Something went wrong** screen of [client error reports](#client-error-reports), explained in every manual (`docs/manuals/*.md`, section "Something went wrong").

## A log line

```json
{"time":"2026-12-20T10:00:00.123Z","level":"warning","environment":"staging","component":"api",
 "release":"9f4148b…","request_id":"3f2b8f0e-6c1d-4d7a-9c3e-1a2b3c4d5e6f",
 "event":"permission refused","user":"d2a513e3-…","permission":"manage_people","route":"/api/people"}
```

- `time` (UTC, milliseconds), `level` (`debug`, `info`, `warning`, `error`, `critical`, lower case), `environment` (`dev`, `staging`, `production`), `component` (`api`, `ops`; later `web` for client errors and each job's name), `release` (the commit), `request_id` (a UUID, or `null` outside any request), `event` (a fixed name): always present, always top-level. The alarms' metric filters (#151) match `$.level` and `$.event`.
- Then the event's fields, top-level, by name.
- For an exception, `exception: {"type": "IntegrityError", "frames": [{"file": "wedding_api/people.py", "line": 88, "function": "add_person"}, …]}` (the last 20 frames; paths cut to the package, never a home directory). **Never the message**: a database error echoes values (`Key (email)=(…)`).
- Lines go to **standard error** (in Lambda, CloudWatch captures it exactly like standard output). Standard output stays free for command output: `wedding-ops` prints its one JSON report there.

## How it works

### The interface

```python
from . import logs

logs.event("permission granted", id=grant_id, permission=name, person=person_id, by=user.id)
logs.event("sign-in code not sent", level="warning", exc=failure, user=user.id)
```

- `event(name, /, *, level="info", exc=None, **fields)`. `name` is a fixed lowercase phrase (letters, spaces, hyphens; nothing interpolated into it): anything else raises `ValueError`, so a bad name fails in tests, not in production. `level` is a standard level name. `exc` adds the exception's type and frames.
- `configure(component, environment, release)`: once at start-up (`create_app` with `api`, `ops.run` with `ops`). It installs the one `JsonLineHandler` on the root logger, removes any other handler from the root and from every existing logger (so uvicorn's or a library's own handlers can't bypass it), sets the root level to `INFO` and turns off `uvicorn.access`. Calling it again only updates the context.
- `request_context(request_id)`: a context manager; every line written inside it carries that request ID (`request_id_from` makes it safe first). `current_request_id()` reads it.
- `reported_context(component=..., release=...)`: lines written inside it are another component's, reported to the API (a browser's client error): they carry that `component` and `release` (each checked by shape, else `[masked]`) instead of the API's. Combine with `request_context` for the reporter's request ID.
- `ReportedError(type, frames)`: pass as `exc=` for an error another component reported. Written as `exception: {"type", "frames": [{"file", "line", "column", "function"}]}`: the type only if it looks like an identifier or a CSP directive, a frame's file as a `reported_path` (query and fragment cut, the net), its function as a `reported_label`, line and column only as non-negative integers, at most 50 frames; everything else `[masked]`.
- `capture()` (tests): every line written inside the block, parsed back from the exact text written. `watch(sink)`: calls `sink(line)` for every line (the suite-wide check).

### Field kinds (the registry)

`FIELDS` maps each field name to a kind in `KINDS`. A value of the right shape is written as given; the wrong shape, or a **field not in the registry**, is written as `"[masked]"`. Reserved keys (`time`, `level`, `environment`, `component`, `release`, `request_id`, `event`, `exception`) can't be fields.

| Kind | Accepts | Fields today |
| :-- | :-- | :-- |
| `id` | a UUID, two UUIDs joined by `:` (an Override target such as `<guest>:<ceremony>`), both lower-cased, or a non-negative integer | `user` (the signed-in User), `by` (who did it), `person` (who it was done to), `id` (the row made or changed), `rsvp_request`, `household` (the Household a refusal or planning event is about, Spec 2.2), `guest` (the Guest a Health Note event or refusal is about, Spec 2.4; never their name), `target` (the person an Override is about), `reply` (a Reply in the Triage Inbox, Spec 5.3) |
| `enum` | a lowercase token, `^[a-z0-9][a-z0-9_.:-]{0,63}$` | `role`, `outcome`, `command`, `result`, `match` and `state` (a Reply's match and state, Spec 5.3) |
| `http_method` | `GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `DELETE`, `OPTIONS` | `method` |
| `route` | a route template (`/api/access/people/{person_id}`) or `unmatched` | `route` |
| `http_status` | an integer 100–599 | `status` |
| `duration` | a non-negative number (milliseconds) | `duration_ms` |
| `count` | a non-negative integer (not a boolean) | `count`, `sessions_ended` |
| `boolean` | `true` or `false` | `role_changed`, `welcome_sent` |
| `permission` | a name in the Permission registry | `permission` |
| `release` | a commit hash (7–40 hex) or a short lowercase word (`local`) | none yet (the line's own `release` uses it) |
| `enum` (registered by `client_errors.py`, `ceremonies.py`, `schedule_changes.py`) | as `enum` | `kind`, `app`, `screen`, `code` (a refusal's code) |
| `id` (registered by `ceremonies.py`, `schedule_changes.py`) | as `id` | `ceremony`, `change` |
| `count` (registered by `schedule_changes.py`) | as `count` | `reach` (Households a confirmed change reached) |
| `id` / `count` (registered by `imports_routes.py`) | as `id` / `count` | `batch` (an Import Batch), `households`, `guests`, `errors` (counts) |
| `enum`, `id`, `count` (registered by `translations.py`) | as their kind | `key`, `language`, `owner_kind` (enum); `owner_id` (id: the Ceremony or other owner of staff-written text); `texts`, `translated`, `keys`, `unchanged`, `pending`, `failed`, `retired`, `unretired`, `flagged`, `owner_texts`, `owner_translated`, `owner_pending`, `owner_failed` (count) |
| `reported_message` | any string: the net, then the first 1,000 characters. **Client error reports only** (free text; ADR-021 amendment 2026-12-20) | `message` |
| `reported_path` | any string: cut at the first `?` or `#`, the net, then 300 characters. Client error reports only | `path` |
| `reported_label` | any string: the net, then 100 characters. Client error reports only | `browser`, `os` |
| `email_stream` | an Email Stream: `invites`, `rsvp`, `codes`, `updates` | `stream` |
| `id` / `enum` (registered by `sending_account.py`) | as `id` / `enum` | `email` (an Email record's id), `account`, `email_status`, `error_code` |
| `enum` (registered by `dispatch_routes.py`) | as `enum` | `channel`, `mode`, `dispatch_status` |
| `enum` (registered by `rsvp.py`) | as `enum` | `actor_kind` (`household_link`, `guest_link`, `staff`) |
| `logger` | a dotted logger name | `logger` (library lines) |
| `enum`, `count` (Bill Reading, #256) | as `enum`, `count` | `provider`, `error_kind`; `files`, `pages`, `input_tokens`, `output_tokens` |

**Logging a new event:** pick a fixed name in the words of the glossary, use existing field names where they fit, and add any new field to `FIELDS` (or `logs.register_field(name, kind)` from a later module) **and to the table above** in the same change. Never add a free-text kind: names, notes, reasons and addresses can't be recognised by pattern, so they are never written. Log ids and look the rest up in the app.

### The pattern net

After the kind check, every string value (except a validated Release) is searched, and any match replaced by `[masked]`:

- an email (`something@something`);
- a phone number or long digit run: an optional `+`, digits with spaces, dots, hyphens or brackets, 8 or more digits in all (Indian and international numbers, Aadhaar-shaped 12-digit runs);
- a token: 20 or more base64url characters that include a digit or a capital (link tokens, Session tokens, Docs Passes, hashes).

UUIDs are set aside first and pass untouched, so ids stay readable.

### Standard library and third-party lines

Every logger propagates to the root, so uvicorn, SQLAlchemy, botocore and Python's own lines reach the same handler. They are written as event `library log` with their `logger` name and level, **without their message or arguments** (free text that could hold anything), plus the exception's type and frames when there is one. The web server's own access log is off (`--no-access-log` in `api/docker-entrypoint.sh` and `scripts/dev/api.sh`, and `uvicorn.access` disabled by `configure`), because a raw path can hold ids or a link token.

### Request IDs

- **Browser:** `web/src/api.ts` sends a fresh `X-Request-ID` (a UUID from `crypto.randomUUID()`) with every call, overriding any the caller passed, and remembers the last one: `lastRequestId()` (for error reports, #149).
- **Warm pings are the one call without a `request` line** (`request_ids.QUIET_ROUTES`, `POST /events`): the ping writes its own single `warm ping` line (field `result` only), so a Hot Period costs one log line every 5 minutes ([hot-periods.md](hot-periods.md)).
- **API:** `RequestIdMiddleware` (`api/src/wedding_api/request_ids.py`) is the outermost middleware. It keeps `X-Request-ID` when it is a UUID (lower-cased), otherwise makes one up, sets it for every line of the call and returns it on **every** response, the cross-origin `403`, `404`s and errors included. The same middleware stamps every response with `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` ([security-baseline.md](security-baseline.md#api-headers)). CloudFront forwards the header (the `/api/*` origin request policy sends all viewer headers).
- **Request line:** one `request` event per call: `method`, `route` (the matched route's template, or `unmatched`), `status`, `duration_ms`. Never the raw path or query string.
- **Unhandled errors:** an exception nothing else handled is logged as `unhandled error` at `error` level (type and frames only), and answered `500 {"error": "internal"}` with the request ID.
- **Ops function:** the invocation payload may carry `"request_id"`; `ops_lambda.handler` runs the command inside `request_context` (a fresh ID when missing or malformed). `ops.run` writes one `ops command` line (`command`, `result`; a refusal at `warning`, never its reason). The `wedding-ops` CLI makes a fresh ID per run.
- **Deploy runner:** `wedding-deploy-run` makes one request ID per run, prints `request ID <uuid> (the ops function's log lines carry it)` near the top, and passes it in every ops invocation, so a failed `migrate` step can be found from the deploy log.
- **Later jobs** (each spec that adds one): take the request ID from the job's input and run inside `request_context`.

### The events written today

| Event | Level | Fields | Where |
| :-- | :-- | :-- | :-- |
| `request` | info | `method`, `route`, `status`, `duration_ms` | every API call |
| `unhandled error` | error | exception | API |
| `permission refused` | warning | `user`, `permission`, `route` | `route_policy.refuse` |
| `household refused` | warning | `user`, `permission`, `route`, `household` (a Household outside the person's reach: answered 404, Spec 2.2) | `route_policy.require_household` |
| `quota refused` | info | `by`, `quota`, `used` (an `over_quota` refusal of a proposal, an Acceptance or a direct create; counts only, Spec 2.2 #128) | `proposals_routes.py`, `households_routes.py`, `circles_routes.py` |
| `household proposed` / `proposal edited` / `proposal withdrawn` / `household accepted` / `household rejected` | info | `household`, `by` (and `person`: the Proposer chosen at Acceptance); never a name, Contact, Guest or note (the note is a database value, Spec 2.2 #127) | `proposals_routes.py` |
| `circle entry added`, `circle entry removed`, `own household marked` | info | `person` (the Inviter), `household`, `by`; ids only (Spec 2.2 #131) | `circles_routes.py` |
| `proposer changed` | info | `household`, `to` (the new Proposer), `by`; ids only (Spec 2.2 #131) | `circles_routes.py` |
| `reply filed` / `reply refiled` / `reply dropped` / `reply opened` / `reply state changed` | info | `reply`, `match`, `state`, `household`, `outcome`, `count`, `by`; never the sender, subject, text or a file name (Spec 5.3 #287) | `triage.py` |
| `contact corrected` | info | `household`, `id` (the Contact), `outcome` (`fixed`, `added`, `removed`), `by`; never a value, name or the old/new value (those are in `contact_corrections`, Spec 2.2 #130) | `circle_routes.py` |
| `household merged` / `household split` / `household joined` | info | `household`, `by` (and `new_household` on a split, `joined_to` on a join); never a name, Contact or note (Spec 2.2 #129) | `proposals_routes.py` |
| `invitation added` | info | `household`, `ceremony`, `outcome` (`created`, `already_invited`), `by`; never a Guest, Household or Ceremony name (Spec 3.3 #169) | `invitations_routes.py` |
| `invitation ended` | info | `household`, `ceremony`, `outcome` (`ended`), `by` (Spec 3.3 #169) | `invitations_routes.py` |
| `exclusion added` | info | `household`, `ceremony`, `id` (the Guest), `outcome` (`created`, `already_excluded`), `by` (Spec 3.3 #171) | `invitations_routes.py` |
| `exclusion ended` | info | `household`, `ceremony`, `id` (the Guest), `outcome` (`ended`), `by` (#171) | `invitations_routes.py` |
| `individual invitation added` | info | `household`, `ceremony`, `id` (the Guest), `outcome` (`created`, `already_individually_invited`), `by` (Spec 3.3 #172) | `invitations_routes.py` |
| `individual invitation ended` | info | `household`, `ceremony`, `id` (the Guest), `outcome` (`ended`), `by` (#172) | `invitations_routes.py` |
| `bulk invitations previewed` / `bulk invitations applied` | info | `ceremony`, `outcome` (`invite`, `end`), `count` (Households), `by` (Spec 3.3 #173) | `invitations_routes.py` |
| `bulk invitations refused` | info | `ceremony`, `outcome` (`refused`), `by` (#173) | `invitations_routes.py` |
| `default invitation set` | info | `ceremony`, `outcome` (`on`, `off`), `by` (#174) | `invitations_routes.py` |
| `invitation reviewed` | info | `household`, `ceremony`, `id` (the Guest), `outcome` (`reviewed`), `by` (#171) | `invitations_routes.py` |
| `link issued` / `link reissued` / `link revoked` | info | `household`, `guest` (Guest Links only), `by`, `kind` (`household`, `guest`); never the token (Spec 4.3 #205) | `magic_links.log_change` |
| `link refused` | info | `route` (never the token) | `magic_links.link_scope`: a missing, unknown or revoked Magic Link ([magic-links.md](magic-links.md)) |
| `sign-in code sent` / `sign-in code not sent` | info / warning | `user` (the failure itself is the `email not handed over` line, with its `error_code`) | `auth.py` |
| `signed in`, `signed out`, `docs pass issued` | info | `user` | `auth.py` |
| `signed out other devices` | info | `user`, `count` | `auth.py` |
| `staging email refused` | warning | `stream` | `providers/staging_guard.py` |
| `email handed over` / `email not handed over` | info / warning | `email` (the Email record id), `stream`, `account` (`wedding_domain` or `gmail`), `email_status`, and `error_code` when not handed over; never the address, subject or text | `sending_account.py` ([sending-account.md](sending-account.md)) |
| `email record not written` | warning | `stream` + `exception` (type, frames) | `sending_account.py`: the email went (or failed) but its row couldn't be written |
| `sending account chosen` | info | `account`, `by` | `sending_account_routes.py` |
| `dev gmail connection set` | info | `outcome` (the state) | `dev_routes.py`, dev only |
| `permission granted` / `permission revoked` | info | `id`, `permission`, `person`, `by` | `grants_routes.py` |
| `person added` | info | `person`, `role`, `by`, `welcome_sent` | `people.py` |
| `person changed` | info | `person`, `role`, `role_changed`, `by` | `people_manage.py` |
| `person deactivated` / `person reactivated` | info | `person`, `by` | `people_manage.py` |
| `enter rsvps requested` | info | `rsvp_request`, `by` | `rsvp_access.py` |
| `enter rsvps request decided` | info | `outcome` (`approved`, `declined`), `rsvp_request`, `by` | `rsvp_access.py` |
| `enter rsvps rules changed` | info | `by` | `rsvp_access.py` |
| `settings changed` | info | `count` (how many settings), `by` | `planning_settings.py` |
| `quota set` / `quota cleared` | info | `person`, `by` | `planning_settings.py` |
| `override set` / `override changed` / `override lifted` | info | `kind`, `target`, `by` | `overrides.py` |
| `override refused` | info | `kind`, `target`, `by` | `override_lock.py` |
| `import previewed` | info | `batch`, `by`, `kind` (`csv` or `xlsx`), `households`, `guests`, `errors` (counts only: never the file name, headings or any cell) | `imports_routes.py` |
| `import applied` | info | `batch`, `by`, `households`, `guests` | `imports_routes.py` |
| `import cancelled` | info | `batch`, `by` | `imports_routes.py` |
| `ceremony added` / `ceremony edited` | info | `ceremony`, `by` (+ `count` of fields changed, on edit) | `ceremonies.py` |
| `ceremony refused` / `ceremony kind refused` | info | `code`, `by` | `ceremonies.py` |
| `ceremony kind city changed` | info | `kind`, `by` (never the city) | `ceremonies.py` |
| `schedule change proposed` / `superseded` | info | `change`, `by` (+ `ceremony` on proposed) | `schedule_changes.py` |
| `schedule change confirmed` | info | `change`, `ceremony`, `reach`, `by` | `schedule_changes.py` |
| `schedule change refused` | info | `code`, `by` | `schedule_changes.py` |
| `schedule change reaction failed` | error | `change`, `by` + `exception` (type, frames) | `schedule_changes.py` |
| `email send failed` | warning | `stream` + `exception` (type, frames); never the address, subject or text | `providers/email_failures.py`: the real sender (SES, later Gmail) wrapped by the registry; the error is raised again, so callers (`sign-in code not sent`, `welcome_sent: false`) behave as before. Staging's allow-list refusal is not one: it logs `staging email refused` Also written, with `error_code`, for a refused Gmail grant, a missing sender, a render failure in the queue worker and an SES Reject (`email_events.py`). |
| `bill reading` | info, warning unless read | `provider`, `outcome` (`read`, `unavailable`, `unreadable`), `error_kind`, `files`, `pages`, `input_tokens`, `output_tokens`, `duration_ms`; never anything read from the bill | `providers/bill_reader_log.py` ([bill-reading.md](bill-reading.md#logging)) |
| `ops command` | info, warning when refused | `command`, `result` | `ops.run` |
| `client error` | error | `kind`, `app`, `screen`, `path`, `message`, `browser`, `os` + `exception` (type, frames); component `web`, the report's `release` and `request_id` | `client_errors.py` |
| `library log` | the library's | `logger` (+ exception) | any other logger |

## Client error reports

Ticket #149, with the details the builder asked for on 2026-12-20 ([ADR-021 amendment](../../adr/021-central-logging-in-cloudwatch-mumbai.md#amendment-2026-12-20-client-error-reports-carry-full-details)). A screen that breaks on a phone leaves a trace detailed enough to fix it: the web app reports it to the API, which writes it to the logs as the `web` component. Code: `api/src/wedding_api/client_errors.py`, `web/src/clientErrors.ts`, `web/src/SomethingWentWrong.tsx`.

### `POST /api/client-errors`

Public (in `route_policy.PUBLIC`): Guests and signed-out screens report too. Mounted whenever the API has a database and the code hashing key.

```json
{"kind": "error", "app": "web", "screen": "people", "path": "/people", "release": "9f4148b",
 "request_id": "3f2b8f0e-…", "error_type": "TypeError",
 "message": "Cannot read properties of undefined (reading 'household')",
 "browser": "Chrome 126", "os": "Android 14",
 "frames": [{"file": "assets/index-B3kZ9aQx.js", "line": 1, "column": 2345, "function": "RsvpForm"},
            {"file": "https://cdn.example/lib.js", "line": 9, "column": 40}]}
```

| Field | Accepted | Logged as |
| :-- | :-- | :-- |
| `kind` | `error`, `unhandled_rejection`, `csp_violation` (`sync_failure` arrives with Spec 8.2); else `422` | `kind` |
| `app` | `web` (`coordinator` arrives with the Coordinator app); else `422` | `app` |
| `screen` | a name from the route table `web/src/screens.json`, mirrored in `client_errors.SCREENS` (a test keeps them equal); over 64 characters `422` | `screen`, `unknown` if not in the table |
| `path` | the address's path (the web app sends `location.pathname`) | `path`: kind `reported_path`, everything from the first `?` or `#` cut, then the net, at most 300 characters |
| `release` | the Release shape (7–40 hex, or a short lowercase word such as `dev-1a2b3c4`); else `422` | the line's `release` |
| `request_id` | optional; a UUID, else `422` | the line's `request_id` (missing: the report's own call's ID) |
| `error_type` | a string of at most 64 characters | `exception.type`, `[masked]` unless identifier-shaped (`TypeError`, `script-src-elem`) |
| `message` | a string | `message`: kind `reported_message`, the net first, then cut to 1,000 characters |
| `browser`, `os` | strings of at most 100 characters | kind `reported_label`: the net, at most 100 characters |
| `frames` | at most 50 of `{file, line, column, function?}`, integers ≥ 0; more or wrong types `422` | `exception.frames`: `file` as a reported path, `function` as a reported label |

Any other field is dropped unread, so form values and page text have nowhere to go. Answers:

- `204` with no body, for everyone (signed in or not, with or without a link): a report never reads anything back and sets no cookie.
- `429 {"error": "rate_limited"}` past **30 a minute per client address** (`CLIENT_ERRORS_PER_MINUTE`). Each call is one row in `client_error_hits` (migration `0015`, expand): an HMAC-SHA-256 of the address (CloudFront's viewer address, as for code requests) keyed by `CODE_HASH_KEY`, never the address itself; rows past the minute are deleted on each call. Counted before the body is read.
- `413 {"error": "too_large"}` over **16 KB**: refused from the `Content-Length` header before the body is read, and again from the bytes actually read when the header is missing or understated. Nothing of the body is logged; it is not counted as a client error (an oversize report is not one). A legitimate report is far smaller (the fields are capped), so this only stops abuse.
- `422 {"error": "invalid_request"}` when malformed, never echoing the input.

An accepted report is one line at `error` level, written inside `reported_context(component="web", release=<report's>)` and `request_context(<report's request_id>)`:

```json
{"level":"error","environment":"production","component":"web","release":"9f4148b","request_id":"3f2b8f0e-…",
 "event":"client error","kind":"error","app":"web","screen":"people","path":"/people",
 "message":"Cannot read properties of undefined (reading 'household')","browser":"Chrome 126","os":"Android 14",
 "exception":{"type":"TypeError","frames":[{"file":"assets/index-B3kZ9aQx.js","line":1,"column":2345,"function":"RsvpForm"}]}}
```

So `filter request_id like /^<reference>/` finds the report beside the API calls of that request ID. The call's own `request` line stays `component` `api`.

**What can still reach a line:** the net masks emails, phone numbers, long digit runs and token-shaped strings in the message, path, browser, OS and frames, but it can't recognise a **name** or a postal address in a message. The builder accepted that for client error reports only (ADR-021 amendment); the `reported_*` kinds are used by nothing else. Don't register a `reported_*` field for any other event.

### The web app

- `src/main.tsx` calls `installErrorListeners(window)` before rendering: `error` (uncaught errors; an event without an error object, such as a cross-origin "Script error." or a ResizeObserver notice, is ignored), `unhandledrejection` (an Error's message and stack; any other reason: its text if it is a string, type `NonError`), and `securitypolicyviolation` on the document (CSP violations: `error_type` is the effective directive, `message` is `blocked <origin>` or `blocked inline`/`eval` (never the full blocked address), the one frame is the source file; reported only, nothing shown). #152's CSP relies on this listener.
- `src/App.tsx` wraps every screen (not the environment banner) in `ErrorBoundary` (`src/SomethingWentWrong.tsx`): a render error, or a failure from the listeners, replaces the screen with **Something went wrong**, the **Reference** and a **Reload** button. Staff and Guest screens alike; English for now (Spec 4.2 translates it for Guests).
- The reference is the first 8 characters of the request ID the report names: `lastRequestId()` from `src/api.ts`, or a fresh one when no API call was made yet.
- The report goes through `postReport` in `src/api.ts` (hashed for CloudFront like every write, `keepalive`, never throws) under that same request ID as `X-Request-ID`, and doesn't change `lastRequestId()`. The Release comes from `/config.json` (`unknown` if it can't be read). `path` is `location.pathname` (never `search` or `hash`); browser and OS are short labels from the user agent (`browserAndOs`); frames are parsed from Chrome, Firefox and Safari stacks, this origin's files as paths (`assets/…`), other files as full addresses, query strings and fragments cut, at most 50; the message is cut to 2,000 characters before sending.
- A page sends at most 10 reports and each error object once, so an error in a loop can't flood the logs.

## Error Alarms

Ticket #151. Code: the OpenTofu module `infra/modules/alarms/` (called by `infra/modules/stack`, so both Environments get it), `infra/modules/alarms/filters.json`, `api/src/wedding_api/providers/email_failures.py`. Decision: [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md). Operating steps: [RUNBOOK → Error Alarms](../../RUNBOOK.md#error-alarms); who receives them: [Super Admin manual](../../manuals/super-admin.md#error-alarms).

### The alarms

Every alarm publishes to the Environment's **one alerts topic** (`wedding-<env>-alerts`, the `alerts` module from Spec 0.3, passed to the `alarms` module as `alerts_topic_arn`; the backup alarms publish to it too, so there is no second topic). Every alarm sums per 5 minutes, one period, missing data is "not breaching", and the alarm action is that topic. Each alarm's description names the saved query to open.

| Alarm (`wedding-<env>-…`) | Source | Fires at | Saved query |
| :-- | :-- | :-- | :-- |
| `api-error-lines` | metric filter `api_errors`: `{ $.level = "error" && $.component = "api" }` on the API log group | 5 | errors in the last hour by route |
| `email-send-failed` | filter `email_send_failed`: `{ $.event = "email send failed" }`, one on the API log group and one on the ops log group (queue worker, SES Rejects), feeding one metric | 1 | one request ID across components (a failed send's line carries its request ID) |
| `client-errors` | filter `client_errors`: `{ $.event = "client error" && $.component = "web" }` | 10 | client errors by screen and Release |
| `<function>-lambda-errors` (`api-`, `ops-`) | `AWS/Lambda` `Errors` of every entry of the stack's function map | 1 | errors in the last hour by route |
| `<function>-lambda-throttles` (`api-`, `ops-`) | `AWS/Lambda` `Throttles` of every entry of the map | 1 | errors in the last hour by route |

- The two Lambda alarms are generated with `for_each` from the `function_names` map the stack passes, not written per function: a function added to the map gets both alarms with no other change (the module test adds one and checks).
- Client error reports are written by the API function, so the API-errors and client-errors filters read **the API's log group** only; failed email sends are also written by the ops function, so `email-send-failed` has a filter on each group. A client error is an `error`-level line, which is why the API-errors filter also requires `component = "api"` (a browser's errors count under `client-errors` only; an `ops` line counts under neither, its failures raise `ops-lambda-errors`).
- A failed send is logged at **warning**, so one failure isn't also an API error.
- Metrics land in the namespace `Wedding/<environment>` (`ApiErrors`, `EmailSendFailed`, `ClientErrors`).
- Level names in the lines are lower case; the patterns are case-sensitive.

### Saved Logs Insights queries

Query definitions named `wedding-<env>-…` (CloudWatch → Logs Insights → Queries): **errors in the last hour by route** (`request` lines with status ≥ 500 by route and status; set the time range to 1 hour, a saved query can't store it), **one request ID across components** (both log groups, `request_id like /^REQUEST-ID-OR-REFERENCE/`: replace the placeholder with a full request ID or the 8-character reference), **refused Permission checks** (`permission refused` by permission and route) and **client errors by screen and Release**.

### Recipients

There is no list of its own: the alarms use the alerts topic, whose email subscriptions come from the `ALERT_EMAILS` repository variable (the builder and every Tech Deputy; passed by the deploy workflows as `TF_VAR_alert_emails`, and by the pull-request `tofu-plan` job so its plan doesn't show the subscriptions as removed). It is one variable for both Environments, so **staging's alarms and backup alerts reach the same people as production's**; staging holds seed data only, so the emails carry nothing private. Setting it and confirming the subscription emails: [getting-started](../getting-started.md#alert-recipients) and [backups](backups.md#the-alerts-topic-inframodulesalerts).

### Tests

- `api/tests/test_alarm_filters.py`: each pattern in `filters.json` (run by a small evaluator for the one form used) **matches a line the module really writes**: an unhandled API error (`api_errors` only), a client error report (`client_errors` only; not an API error although it is `error`-level), a failed send through `FailureLoggingEmailSender` (`email_send_failed` only, no address or text in the line); and matches nothing for ordinary lines (requests, info and warning events, a refused Permission, `sign-in code not sent`, `staging email refused`, an `ops` error line).
- `infra/modules/alarms/tests/test_alarms_module.py` (run by `infra/check.sh`): no topic, subscription, recipients variable or topic output of its own; every alarm publishes to `var.alerts_topic_arn`; **no email address anywhere in `infra/`**; each filter's pattern comes from `filters.json` and reads the right log group (failed sends on the API's and the ops function's); thresholds and period; errors and throttles alarms generated for every function in the map (a new function gets both); unique alarm names; every description names an existing saved query; the four queries; the stack passes the alerts topic and both functions; no `alarm_recipients` / `ALARM_RECIPIENTS` anywhere in the stacks or workflows; `tofu-plan` passes `TF_VAR_alert_emails`.
- `tofu-validate` formats and validates both roots with the module.

## Access checks

The logging module has no endpoint. `POST /api/client-errors` is public and returns nothing for any caller; it can't read any Household's data because it reads no data at all. The request line never holds a path, so ids in paths and (later) link tokens never reach a log.

## Tests

- `api/tests/test_logging.py` (the module's output): one JSON line with Environment, component, Release and request ID; written to standard error; safe kinds as given; unknown fields masked; every wrong-shaped value masked; emails, phones, digit runs and tokens masked in any field; UUIDs kept; fixed event names; exception messages masked with types and frames kept; library lines scrubbed the same way, including loggers configured before the module; the access log off; request IDs kept only when they are UUIDs; the suite-wide check recognises every seed person's details.
- `api/tests/test_request_ids.py` (HTTP API): a valid ID is echoed and logged; missing and malformed ones replaced; each call its own; the route template only, never the path or query; unmatched paths; refused and cross-origin answers carry it; every line of a call carries it; an unexpected error answers `500` with the ID and a scrubbed line.
- `api/tests/test_ops_lambda.py`: the ops lines carry the payload's request ID (or a fresh one), component `ops`; a refusal is a warning without its reason. `api/tests/test_deploy_runner_api.py`: one request ID per run, in every invocation and the run's output.
- The existing log tests read the module's real output: `test_people.py` (refusals), `test_grants.py`, `test_staff_sign_in.py`, `test_staging_email_guard.py`, `test_devices.py`.
- **Suite-wide:** `api/tests/conftest.py` `no_seed_person_in_any_log_line` (session, autouse) watches every line written during the whole API test run and fails the run at the end if any holds the Known Seed Guest's or any seed staff person's name, email, phone or address (case-insensitive; the failure names the event and logger, never prints the line).
- `api/tests/test_client_errors.py` (HTTP API): a report without sign-in is one `client error` line (component `web`, the report's Release and request ID, path, message, browser, OS, type and frames) and the call's own request line stays the API's; each kind; unknown fields (an address, page text, form values, a query) dropped; **the path logged without its query or `#` fragment**; **a seed Guest's email or phone, a fake link token or a JWT-shaped string in the message, path, frames, browser or OS never reaches the line**; the message cut to 1,000 characters after the scrub; up to 50 frames, third-party ones kept; unknown screens logged as `unknown`; **the Known Seed Guest's name, email, phone and address planted in every structured field never reach a line** (free-text fields get only what the net can catch, by design); malformed bodies `422` without echo; over 16 KB `413`; 30 a minute per client address then `429`, per address, a minute later allowed again; the address never stored; `204` with no body or cookie for every caller (signed out, Super Admin, Admin, a link token); the route is public; the API's screen list equals `web/src/screens.json`. Fake tokens are made at run time (`secrets.token_urlsafe`), never committed (the secret scan). `api/tests/test_logging.py`: `reported_context`, `ReportedError` and the `reported_*` kinds (the net before the cap, query and fragment cut). `api/tests/test_migrations.py`: `0015` upgrades from `0014` and from empty.
- `web/src/clientErrors.test.tsx`: screen names; every stack frame (own and third-party, with function names, no query or fragment) in Chrome, Firefox and Safari formats, at most 50; browser and OS labels; an uncaught error reported with its message, path (never the query), browser, OS and stack, and the reference screen shown with the last request ID; a fresh reference before any call; a render error caught by the boundary; error events without an error object ignored; rejections (an Error, a string reason); a CSP violation reported with its directive and the blocked origin only, nothing shown; Reload; at most 10 reports. `web/e2e/errors.e2e.ts` (Playwright, 390 px): an uncaught error and an unhandled rejection in the real app reach `/api/client-errors` (`204`) with message and path but no query, fragment or typed text, and show the reference screen, which fits the phone and reloads.
- `web/src/api.test.ts`: a fresh UUID on every call, reads and writes, that the caller can't override, and `lastRequestId()`.

## Known issues

- **Fixed (#192):** the failed-send filter read only the API log group, so queue worker failures and SES Rejects never alarmed. The ops log group now has the same filter.
- **Alarms are not yet run against AWS.** The metric filters assume Lambda writes the function's standard error lines to the log group unchanged (log format `Text`, as set in `infra/modules/app`). After the first deploy to staging, run the test in [RUNBOOK → Error Alarms](../../RUNBOOK.md#error-alarms) and confirm a `client-errors` email arrives; if a filter never matches, set the functions' `logging_config.log_format` to `JSON` and re-test.
- The email alarm counts failures of the real sender only; a send that never reaches the sender (a code `422`) isn't a send failure.

- The backup job (`ops/db-backup/`) still logs in its own format; it moves onto this line format in Spec 0.3 (its alarms already publish to the shared alerts topic).
- `python -m wedding_api.lambda_events` prints one plain `serving <handler> on port <n>` line at start-up (no personal data); it isn't a log event.
- Library lines carry no message at all. If a library failure needs its text to be understood, reproduce it in dev, where the message is visible in the exception you raise locally; never widen the module to write messages.
- A field logged under a name the registry doesn't know is silently masked: check new events in a test with `logs.capture()`.
- A client error's message can hold a name or a postal address (the net can't recognise them); accepted by the builder for client error reports (ADR-021 amendment). A crafted report can also write any text into these fields, scrubbed the same way.
- Frames point into the minified bundle: no source maps are published or applied yet, so "source-mapped where possible" (#149) is not done. To read a frame, build the same Release with `npm --prefix web run build -- --sourcemap` and look the line and column up in `dist/assets/*.js.map`.
- In dev, Vite's own client also prints uncaught errors with their message to the dev server's console; that is the dev server, not the logging module, and never runs in staging or production.
