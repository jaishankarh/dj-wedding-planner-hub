# Logging and alarms

Spec 0.2 (issue #6), ticket #148 (the logging module and request IDs). Client error reports (#149) and the Error Alarms with saved Logs Insights queries (#151) build on this page and add their sections here. Decision: [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (one logging module, scrubbed at the source, CloudWatch in Mumbai); related: [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) (logs stay in India or scrubbed).

## What it does

Every log line of the API and the ops function (and later every job) is written by one module, `api/src/wedding_api/logs.py`, as one JSON object on one line. The module scrubs each line **before it exists**: only fields of a known safe kind are written as given, everything else is masked, and a pattern net masks anything shaped like an email, a phone number, a long digit run or a token. A **Request ID** follows one call from the browser to the API and into the ops function, so one failure can be followed across components in CloudWatch Logs Insights.

Nothing here is seen by any Role in the app, so no manual changes; the Tech Deputies' steps are in [RUNBOOK → Something is failing: read the logs](../../RUNBOOK.md#something-is-failing-read-the-logs).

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
- `capture()` (tests): every line written inside the block, parsed back from the exact text written. `watch(sink)`: calls `sink(line)` for every line (the suite-wide check).

### Field kinds (the registry)

`FIELDS` maps each field name to a kind in `KINDS`. A value of the right shape is written as given; the wrong shape, or a **field not in the registry**, is written as `"[masked]"`. Reserved keys (`time`, `level`, `environment`, `component`, `release`, `request_id`, `event`, `exception`) can't be fields.

| Kind | Accepts | Fields today |
| :-- | :-- | :-- |
| `id` | a UUID (lower-cased) or a non-negative integer | `user` (the signed-in User), `by` (who did it), `person` (who it was done to), `id` (the row made or changed), `rsvp_request` |
| `enum` | a lowercase token, `^[a-z0-9][a-z0-9_.:-]{0,63}$` | `role`, `outcome`, `command`, `result` |
| `http_method` | `GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `DELETE`, `OPTIONS` | `method` |
| `route` | a route template (`/api/access/people/{person_id}`) or `unmatched` | `route` |
| `http_status` | an integer 100–599 | `status` |
| `duration` | a non-negative number (milliseconds) | `duration_ms` |
| `count` | a non-negative integer (not a boolean) | `count`, `sessions_ended` |
| `boolean` | `true` or `false` | `role_changed`, `welcome_sent` |
| `permission` | a name in the Permission registry | `permission` |
| `release` | a commit hash (7–40 hex) or a short lowercase word (`local`) | none yet (the line's own `release` uses it) |
| `email_stream` | an Email Stream: `invites`, `rsvp`, `codes`, `updates` | `stream` |
| `logger` | a dotted logger name | `logger` (library lines) |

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
- **API:** `RequestIdMiddleware` (`api/src/wedding_api/request_ids.py`) is the outermost middleware. It keeps `X-Request-ID` when it is a UUID (lower-cased), otherwise makes one up, sets it for every line of the call and returns it on **every** response, the cross-origin `403`, `404`s and errors included. CloudFront forwards the header (the `/api/*` origin request policy sends all viewer headers).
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
| `link refused` | info | `route` (never the token) | `magic_links.link_scope`: a missing, unknown or revoked Magic Link ([magic-links.md](magic-links.md)) |
| `sign-in code sent` / `sign-in code not sent` | info / warning (with exception type) | `user` | `auth.py` |
| `signed in`, `signed out`, `docs pass issued` | info | `user` | `auth.py` |
| `signed out other devices` | info | `user`, `count` | `auth.py` |
| `staging email refused` | warning | `stream` | `providers/staging_guard.py` |
| `permission granted` / `permission revoked` | info | `id`, `permission`, `person`, `by` | `grants_routes.py` |
| `person added` | info | `person`, `role`, `by`, `welcome_sent` | `people.py` |
| `person changed` | info | `person`, `role`, `role_changed`, `by` | `people_manage.py` |
| `person deactivated` / `person reactivated` | info | `person`, `by` | `people_manage.py` |
| `enter rsvps requested` | info | `rsvp_request`, `by` | `rsvp_access.py` |
| `enter rsvps request decided` | info | `outcome` (`approved`, `declined`), `rsvp_request`, `by` | `rsvp_access.py` |
| `enter rsvps rules changed` | info | `by` | `rsvp_access.py` |
| `ops command` | info, warning when refused | `command`, `result` | `ops.run` |
| `library log` | the library's | `logger` (+ exception) | any other logger |

## Access checks

None: the module has no endpoint. The request line never holds a path, so ids in paths and (later) link tokens never reach a log.

## Tests

- `api/tests/test_logging.py` (the module's output): one JSON line with Environment, component, Release and request ID; written to standard error; safe kinds as given; unknown fields masked; every wrong-shaped value masked; emails, phones, digit runs and tokens masked in any field; UUIDs kept; fixed event names; exception messages masked with types and frames kept; library lines scrubbed the same way, including loggers configured before the module; the access log off; request IDs kept only when they are UUIDs; the suite-wide check recognises every seed person's details.
- `api/tests/test_request_ids.py` (HTTP API): a valid ID is echoed and logged; missing and malformed ones replaced; each call its own; the route template only, never the path or query; unmatched paths; refused and cross-origin answers carry it; every line of a call carries it; an unexpected error answers `500` with the ID and a scrubbed line.
- `api/tests/test_ops_lambda.py`: the ops lines carry the payload's request ID (or a fresh one), component `ops`; a refusal is a warning without its reason. `api/tests/test_deploy_runner_api.py`: one request ID per run, in every invocation and the run's output.
- The existing log tests read the module's real output: `test_people.py` (refusals), `test_grants.py`, `test_staff_sign_in.py`, `test_staging_email_guard.py`, `test_devices.py`.
- **Suite-wide:** `api/tests/conftest.py` `no_seed_person_in_any_log_line` (session, autouse) watches every line written during the whole API test run and fails the run at the end if any holds the Known Seed Guest's or any seed staff person's name, email, phone or address (case-insensitive; the failure names the event and logger, never prints the line).
- `web/src/api.test.ts`: a fresh UUID on every call, reads and writes, that the caller can't override, and `lastRequestId()`.

## Known issues

- The backup job (`ops/db-backup/`) still logs in its own format; it moves onto this line format and the shared alarm topic in Spec 0.3.
- `python -m wedding_api.lambda_events` prints one plain `serving <handler> on port <n>` line at start-up (no personal data); it isn't a log event.
- Library lines carry no message at all. If a library failure needs its text to be understood, reproduce it in dev, where the message is visible in the exception you raise locally; never widen the module to write messages.
- A field logged under a name the registry doesn't know is silently masked: check new events in a test with `logs.capture()`.
