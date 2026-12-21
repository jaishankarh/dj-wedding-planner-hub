# Staff sign-in

**What it does:** staff (the Super Admin, Admins, Inviters and Coordinators) sign in with an email One-Time Code: type the email, type the 6-digit code that arrives from `codes@`, and the device stays signed in for 30 days. There is no password and no link in the email. The app knows who is calling on every request.

Spec 0.4 (issue #8), ticket #87 (the thin slice). The rest of the spec: devices, sign-out-others and the ops sign-out command (#90), the Super Admin from configuration and startup checks (#91, below), the seed roster and cast (#92, see [seed-data.md](seed-data.md)), the Docs Pass (#93, see [docs-pass.md](docs-pass.md)) and the staging allow-list and TEST banner (#94, see [staging-safety.md](staging-safety.md)). Decisions: [ADR-001](../../adr/001-backend-and-rbac.md) (Roles), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (no personal data in logs), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (codes and tokens stored only as hashes, one code module).

## How it works

### Data (migration `0002`, phase `expand`, no downgrade)

| Table | Holds |
| :-- | :-- |
| `users` | `id`, `name`, `email` (unique on `lower(email)`), `role` (check: `super_admin`, `admin`, `inviter`, `coordinator`), `active`, timestamps. A partial unique index allows at most one `super_admin`. What a Role means is Spec 1.1's. |
| `one_time_codes` | per code: `purpose`, opaque `subject`, `code_hash` (HMAC-SHA256 keyed by `CODE_HASH_KEY`, never the digits), `expires_at`, `tries`, `used_at`, `voided_at`. |
| `code_request_hits` | one row per code request, keyed by a keyed hash of the address and of the client address, for the hourly rate limits. Rows older than an hour are deleted on the next request. |
| `sessions` | per device: `user_id`, `token_hash` (SHA-256 of the 256-bit token), coarse `device_label`, `created_at`, `last_seen_at` (updated at most every 15 minutes), `expires_at` (created + 30 days), `ended_at`, `ended_reason`. |

### Modules (`api/src/wedding_api/`)

- `one_time_codes.py`: `OneTimeCodes.issue(purpose, subject)`, `verify(purpose, subject, code)` and `allow_request(address, client_address)`. Knows nothing about staff, so Spec 5.1 (Card QR) reuses it. Constants: 10-minute life, 5 tries, 5 requests per address and 30 per client address per hour (overridable by `CODE_REQUESTS_PER_ADDRESS` and `CODE_REQUESTS_PER_CLIENT`; `scripts/dev/run.sh` raises them to 1000 for dev and Playwright). Verdicts: `ok`, `wrong`, `expired`, `used`, `replaced` (a newer code exists), `locked` (5 wrong tries). Expired rows are deleted when a new code is written (kept an hour so "expired" can be told from "wrong").
- `staff_sessions.py`: `Sessions.start`, `resolve`, `end`, `list_for_user(user_id, current)` (live sessions, newest first; id, coarse label, signed-in and last-used times, `current` flag; never a token or hash) and `end_all(user_id, keep, reason)` (returns how many ended; `keep` spares one session). Spec 1.1's People screen and deactivation call these. `resolve` joins `users` and refuses inactive Users on every request; nothing about the User is cached in the cookie.
- `auth.py`: the router and the Origin check.
- `seed_data.py` and `seed.py`: the seeded staff roster and `staff_id(key)`, the deterministic id; `KNOWN_SEED_STAFF` is the dev Super Admin (invented, email on the reserved `.invalid` domain). See [seed-data.md](seed-data.md).
- The clock is injected (`create_app(clock=...)`), so tests move time instead of waiting.

### Endpoints

| Endpoint | Does |
| :-- | :-- |
| `POST /api/auth/code` `{email}` | Always `200 {"ok": true}` for any address (known, deactivated or unknown), so nobody can learn who works for the families. Mail goes only to an active User, on the `codes` stream, plain text, no link. `429 {"error": "rate_limited"}` past either limit; the same for every address. |
| `POST /api/auth/verify` `{email, code}` | `200` with the User and the session cookie, or `400 {"error": <verdict>}`. Email is trimmed and case-insensitive. |
| `GET /api/auth/me` | The signed-in User (`id`, `name`, `email`, `role`), or a bare `401`. |
| `GET /api/auth/sessions` | My live devices: `{sessions: [{id, device_label, signed_in_at, last_used_at, current}]}`, newest first. `last_used_at` moves at most every 15 minutes. Bare `401` when signed out. |
| `POST /api/auth/sign-out-others` | Ends every other session of mine (reason `signed-out-others`), keeps this one; `{ended: n}`. Takes effect on the other devices' next request. |
| `POST /api/auth/sign-out` | Ends this device's session (effective on the very next request) and clears the cookie. |
| `GET /api/auth/docs-pass?next=` | Issues a 15-minute Docs Pass for the docs site, or sends the reader to sign in and back. See [Docs Pass](docs-pass.md). |

All `/api/auth/*` responses carry `Cache-Control: no-store`. Validation errors return `422 {"error": "invalid_request"}` and never echo the input.

### Cookie and cross-origin protection

The cookie is `__Host-session`: `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`, no `Domain`, 30 days. A state-changing request (anything but GET, HEAD, OPTIONS) with an `Origin` header is refused (`403`) unless it is the app's own origin: `APP_ORIGIN` when set (set it in staging and production, where the function's Host header isn't the public host), otherwise the request's `Host`. In dev, `web/vite.config.ts` proxies `/api` with `changeOrigin: false` so the Host the browser used reaches the API.

The client address is CloudFront's `CloudFront-Viewer-Address` header, falling back to the socket address; `X-Forwarded-For` is never trusted.

### Web screens (`web/src/`)

`/sign-in` (email, then code, same URL; the email is never in a URL), `/` (signed-in home: name, email, Role, My devices with Sign out other devices, System status link, Sign out), `/status` (the system status page that used to be at `/`). A 401 from any API call goes to `/sign-in?next=<page>`; after sign-in the person returns to `next` (only a path on this app; a path under `/api/`, such as the Docs Pass link, is opened as a full page load so the server answers it). The code field is `inputmode="numeric"` with `autocomplete="one-time-code"`.

### Ops: sign a person out

`wedding-ops sign-out-person --email <address>` (and the ops function with `{"command": "sign-out-person", "email": ...}`; the handler rejects a missing or non-string email as `missing-email`) ends every live session of the person with that email (case-insensitive; deactivated people too; reason `ops-sign-out`). The report is `{"command": "sign-out-person", "result": "signed-out", "sessions_ended": n}`: a count only, the same shape for an unknown address (0), so it never says who works for the families and nothing logs the address. Repeating it reports 0. Runbook: [A staff person lost a device](../../RUNBOOK.md#a-staff-person-lost-a-device).

### The Super Admin from configuration and startup checks (#91)

- `wedding-ops ensure-super-admin` (`ops.ensure_super_admin`; also `{"command": "ensure-super-admin"}` to the ops function, and a Deploy Plan step after the database step, not on a rollback) creates the one `super_admin` User from `SUPER_ADMIN_EMAIL` and `SUPER_ADMIN_NAME`. A second run says `already-exists`. It **refuses** (exit 2, `result: "refused"`) when a Super Admin with a different email exists, when the configured email belongs to another account, or when the settings are missing or not an address. Reports are result words and a fixed reason: no email, name or id. An advisory lock keeps two concurrent runs from racing; the database's one-Super-Admin index is the last line. It never changes an existing account's name.
- `settings.check_sign_in_secrets`, called by `create_app`, makes staging and production refuse to start unless `CODE_HASH_KEY`, `LINK_HASH_KEY` (a different value, [magic-links.md](magic-links.md)) and `DOCS_PASS_KEY` are at least 32 characters, `APP_ORIGIN` is an `https://` origin, `DOCS_ORIGIN` is set (so the Docs Pass endpoint is never silently left unmounted), and `SUPER_ADMIN_EMAIL` and `SUPER_ADMIN_NAME` are set. The error lists every problem by setting name and never a value. Dev passes: `load_settings` gives it fixed fake values (the seed Super Admin, `dev-only-…` keys) and never calls SSM. The parameters are listed in [getting-started](../getting-started.md).

In staging the email sender is wrapped by the allow-list guard ([staging-safety.md](staging-safety.md)): a code for an address off the list is never sent, and the caller sees the same `200` as for an unknown address.

## Permissions and access checks

Spec 1.1 adds the single staff access check: every staff route declares the Permission it needs (`require(...)`), or is listed as public, Magic Link or signed-in-only, and the Super Admin holds every registered Permission. See [people-and-permissions.md](people-and-permissions.md). The Super Admin account is still found by the `super_admin` Role (the database allows one) and created from configuration, never through the API. `docs_area(role)` still chooses the docs area ([docs-pass.md](docs-pass.md)); View Developer Docs extends it later.

## For Spec 1.1 (#10)

Spec 1.1 builds on this contract and **does not add a Role column**: `users.role` (check: `super_admin`, `admin`, `inviter`, `coordinator`) already exists from migration `0002`. It adds Permissions and Circles, the People screen and deactivation, and it **extends the seed** by adding steps to `SEED_STEPS` and people to the end of the roster (never renaming or reordering keys; see [seed-data.md](seed-data.md)). It calls `Sessions.list_for_user`, `end_all` and `end` to sign people out on deactivation or a Role change, and extends `docs_area` for View Developer Docs.

## Tests

- `api/tests/test_staff_sign_in.py` (HTTP API, real PostgreSQL, fake email provider, injectable clock): the whole flow; wrong, expired, reused, replaced and locked codes; email case and spaces; the code email; byte-identical answers for active, deactivated and unknown addresses with mail only to the active one; both rate limits; the 30-day session and its exact end; sign-out on the next request; a deactivated person's live session; bare 401 for tampered tokens; cookie attributes; cross-origin refusal; nothing in clear at rest; no email, code or token in log lines (the logging module's real output, [logging-and-alarms.md](logging-and-alarms.md)) or error bodies; the `sign-in code sent`, `signed in` and `signed out` events carry the user id.
- `api/tests/test_devices.py` (seams 1 and 2): the device list (labels, current marker, newest first, no ended or expired sessions, 401 and no-store), sign-out-others on the very next request, the 15-minute last-used rule, the Origin check, and the ops command (count-only report, repeat safe, case-insensitive, deactivated people, unknown address, Lambda handler, nothing in logs).
- `api/tests/test_migrations.py`: `0002` upgrades from empty and from `0001`, is `expand`, has no `downgrade`; one Super Admin and case-insensitive unique emails in the database.
- `api/tests/test_super_admin_config.py`: ensure creates, is a no-op, matches the email ignoring capitals, refuses a different or taken or missing or malformed email with no personal data in the report, the database rejects a second Super Admin, dev needs no configuration, the ops function handler runs it and fails on a refusal; startup fails for each missing or short setting in staging and production without echoing values, reads from SSM, and passes in dev.
- `api/tests/test_ops.py`: the dev seed creates the known Super Admin once. `api/tests/test_seed.py`: every seeded person signs in through the real flow and the deactivated one is refused.
- `web/src/Sign.test.tsx` and `web/e2e/sign-in.e2e.ts` (390 px): sign in, wrong code, expired code, resend, home, sign out, 401 bounce, return to the wanted page.

## Known issues

- Sending a code takes longer for a real address than an unknown one, so a patient attacker could measure it. The staff list is a few dozen family members; Spec 0.2's review should look at this.
- Fixed (#148): sign-in log lines were plain text from Python's `logging` (`sign-in code sent user=<id>`). They are now events of the central logging module, JSON with the same names (`sign-in code sent`, `sign-in code not sent`, now with the exception type, `signed in`, `signed out`, `signed out other devices` with `count`, `docs pass issued`) and a `user` field, so the runbook's searches still match ([logging-and-alarms.md](logging-and-alarms.md)).
- CloudFront serves only `index.html` at the root: deep links such as `/sign-in` need the web distribution to fall back to `index.html` for non-file paths on the default behaviour (not for `/api/*`). Not yet in `infra/`.

- Since #183 the code email is sent through the Sending Account (`sending.submit("codes", …, priority "code", origin "sign_in_code")`), so it is recorded in `emails` with the account that sent it and goes from Gmail when that is chosen ([sending-account.md](sending-account.md)). A failed send is a recorded `failed` email; the route still answers the same for every address.
