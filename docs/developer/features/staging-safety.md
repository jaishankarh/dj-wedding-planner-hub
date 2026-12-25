# Staging safety

**What it does:** staging can't email a real person and can't be mistaken for production. In staging the email provider is wrapped so it refuses any recipient whose mailbox isn't on an allow-list and marks every subject `[TEST]`; every web page shows a TEST banner (a small DEV marker in dev, nothing in production); staging is served with `noindex`; and the staging seed refuses to run if the family mailbox isn't on the allow-list.

Spec 0.4 (issue #8), ticket #94. Decisions: [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (staging holds seed data only, allow-listed email, TEST banner), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (no addresses in logs).

## How it works

- **The guard** (`api/src/wedding_api/providers/staging_guard.py`): `AllowListEmailSender(inner, allow_list)` implements `EmailSender` around the real sender. `mailbox_of(address)` lower-cases and removes any `+tag` from the local part (`Family+Meera@Example.org` is `family@example.org`); a recipient that isn't exactly one address is refused. Not on the list: `RecipientRefused` (a `ProviderError`), nothing is sent, and the log line says only that a recipient was refused and the stream, never the address; the exception message names no address either. Listed: the inner sender gets the subject prefixed `[TEST] `.
- **Who is wrapped** (`providers/registry.py`, the only place providers are built): `APP_ENV=staging` wraps the email provider with `EMAIL_ALLOW_LIST`, and the Gmail account's sender too whenever this environment has one (`_guarded_email` is applied to both, so whichever Sending Account is chosen, the guard is between the app and the sender; [sending-account.md](sending-account.md)). Staging has no Gmail sender until the Gmail adapter lands, so choosing it is refused there. Production builds no wrapper; dev uses the fake sender unwrapped. Staging **refuses to start** (`ProviderConfigError`, names `EMAIL_ALLOW_LIST`) when the list is empty, so a misconfigured deploy fails loudly instead of silently mailing no one.
- **Personal mode** (Spec 4.4) leaves from the sender's own mail app, past the guard. So outside production the compose endpoint gives a `mailto:` address only if the allow-list allows it (`mailto_address`), and the screen shows a TEST note. A phone number is never put into a WhatsApp or Signal link outside production (`link_number`), so the sender picks a chat ([invitation-dispatch.md](invitation-dispatch.md)).
- **One allow-list.** `EMAIL_ALLOW_LIST` (comma-separated plain mailboxes, from SSM in staging) is the same setting the seed checks: `seed.prepare` refuses to seed or reset staging unless `FAMILY_MAILBOX` is on it, comparing through the same `mailbox_of`/`allowed_mailboxes` ([seed-data.md](seed-data.md)).
- **A refused code request looks like an unknown address.** `POST /api/auth/code` already swallows any send failure (now `SendingAccount.submit` returns a `failed` record instead of raising, and the route logs `sign-in code not sent`) and answers `200 {"ok": true}` ([staff-sign-in.md](staff-sign-in.md)); a refusal is one such failure, so the answer is byte-identical and the caller learns nothing. The only trace is a log line with the user id.
- **TEST banner** (`web/src/EnvBanner.tsx`, rendered by `App.tsx` above every screen): reads `/config.json` (written by the deploy, see [web-shell.md](web-shell.md)) and shows a sticky amber "TEST" bar when `environment` is `staging`, a small grey "DEV" strip when `dev`, and nothing for `production` or when the config can't be read. It has `role="note"` and the name "Environment" (not `status`, which the screens' own messages use). The Environment comes from the config, never the build, so one bundle serves both.
- **noindex:** staging's CloudFront serves `X-Robots-Tag: noindex, nofollow` ([infrastructure.md](infrastructure.md), checked by the smoke check in [deploys.md](deploys.md)); the docs site does the same. Nothing in this ticket changed it.

## Permissions and access checks

None: it is configuration, not a user action. Nobody can switch the guard off from the app; only the Environment (`APP_ENV`) and the SSM list decide.

## Tests

- `api/tests/test_staging_email_guard.py`: `mailbox_of`; a `+tag` of a listed mailbox is sent (case-insensitively) with the `[TEST]` subject; other addresses, look-alike domains, malformed addresses and an empty list are refused with nothing sent; the refusal log and exception hold no address; the same guard tests run against both senders (the Wedding domain's `fake` and the Gmail account's `fake-gmail`) and `_guarded_email` wraps a Gmail sender in staging; a refused send through the Sending Account is recorded as a `failed` Email record with `error_code` `recipient_refused`; the registry wraps staging only (production and dev don't); staging won't start without the list; a refused code request answers exactly like an unknown address.
- `api/tests/test_email_contract.py` runs through the guard too: `provider_harness` in `tests/conftest.py` has `fake+staging-guard` and `aws+staging-guard` variants (the harness knows the `[TEST] ` prefix to expect).
- `web/src/EnvBanner.test.tsx`: TEST for staging (also on `/status`), DEV for dev, nothing for production, nothing and no failure when `/config.json` can't be read. `web/e2e/banner.e2e.ts` (390 px): staging config shows the banner within the viewport, production config shows none, the dev stack shows DEV. Screenshots: `staging-sign-in`, `staging-home`, `production-sign-in` in `web/e2e/routes.ts` (a route's `environment` serves that `/config.json`).

## Known issues

- The banner is drawn by the web app, so a page that fails to load shows none; the `noindex` header and the allow-list don't depend on it.
- Email from staging reaches only the family mailbox, so a staging code arrives in that one inbox with `[TEST]` in the subject.
