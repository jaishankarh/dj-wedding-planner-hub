# Staff sign-in

**What it does:** staff (the Super Admin, Admins, Inviters and Coordinators) sign in with an email One-Time Code: type the email, type the 6-digit code that arrives from `codes@`, and the device stays signed in for 30 days. There is no password and no link in the email. The app knows who is calling on every request.

Spec 0.4 (issue #8), ticket #87 (the thin slice). Ticket #90 added devices, sign-out-others and the ops sign-out command (below). Later tickets add the Super Admin from configuration and startup checks (#90), the full seed roster (#91) and the staging allow-list and TEST banner (#92). Decisions: [ADR-001](../../adr/001-backend-and-rbac.md) (Roles), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (no personal data in logs), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (codes and tokens stored only as hashes, one code module).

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
- `seed_data.py`: `KNOWN_SEED_STAFF`, the dev Super Admin (invented, email on the reserved `.invalid` domain), and `staff_id(key)`, the deterministic id.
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

## Permissions and access checks

None yet beyond "signed in": Spec 0.2 adds the single staff access check and Spec 1.1 the Permissions. The Super Admin is found by the `super_admin` Role (the database allows one); nothing else in this feature reads the Role.

## Tests

- `api/tests/test_staff_sign_in.py` (HTTP API, real PostgreSQL, fake email provider, injectable clock): the whole flow; wrong, expired, reused, replaced and locked codes; email case and spaces; the code email; byte-identical answers for active, deactivated and unknown addresses with mail only to the active one; both rate limits; the 30-day session and its exact end; sign-out on the next request; a deactivated person's live session; bare 401 for tampered tokens; cookie attributes; cross-origin refusal; nothing in clear at rest; no email, code or token in logs or error bodies.
- `api/tests/test_devices.py` (seams 1 and 2): the device list (labels, current marker, newest first, no ended or expired sessions, 401 and no-store), sign-out-others on the very next request, the 15-minute last-used rule, the Origin check, and the ops command (count-only report, repeat safe, case-insensitive, deactivated people, unknown address, Lambda handler, nothing in logs).
- `api/tests/test_migrations.py`: `0002` upgrades from empty and from `0001`, is `expand`, has no `downgrade`; one Super Admin and case-insensitive unique emails in the database.
- `api/tests/test_ops.py`: the dev seed creates the known Super Admin once.
- `web/src/Sign.test.tsx` and `web/e2e/sign-in.e2e.ts` (390 px): sign in, devices and sign-out-others (the e2e signs other sessions out of the shared dev database first), wrong code, expired code, resend, home, sign out, 401 bounce, return to the wanted page.

## Known issues

- Sending a code takes longer for a real address than an unknown one, so a patient attacker could measure it. The staff list is a few dozen family members; Spec 0.2's review should look at this.
- The startup checks for `CODE_HASH_KEY` and `APP_ORIGIN` in staging and production arrive with #90. Until then, without `CODE_HASH_KEY` the sign-in routes are not mounted.
- CloudFront serves only `index.html` at the root: deep links such as `/sign-in` need the web distribution to fall back to `index.html` for non-file paths on the default behaviour (not for `/api/*`). Not yet in `infra/`.
