# Sending Account

**What it does:** the Sending Account is where every email the app sends goes out from: the **Wedding domain** (Amazon SES in Mumbai, one address per Email Stream) or a **Gmail account** (one address for all Streams). The Super Admin chooses at **Settings → Email**; a **Sending Account module** is the only way the app sends email, and it records every email it sends. Spec 4.5 (#26), ticket #183. Decision: [ADR-029](../../adr/029-email-sending-account-domain-or-gmail.md); providers behind interfaces: [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md); logs scrubbed at the source: [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md).

This ticket builds the setting, the module, the record and the move of the two existing callers. Later tickets of the spec add the Gmail adapter and Connect Gmail, the daily budget and the Email Queue (#189), Bulk Runs and delivery events.

## How it works

Code: `api/src/wedding_api/sending_account.py` (the module), `sending_account_routes.py` (the routes), `providers/registry.py` (the senders), migration `0017_sending_account.py`.

### The module

```python
record = sending.submit(stream, recipient, message, priority, origin, contact_id=None)
```

- `stream`: one of the four Email Streams; anything else raises `ProviderError` before anything is sent.
- `message`: a `PlainMessage(subject, text, html=None)`, rendered by the caller and sent at once. The parameter is the seam for the Email Queue (#189): a *message reference* (what to send and to whom, rendered when it is handed over) will be accepted here without changing the signature. Anything else raises `TypeError` today.
- `priority`: `"code"` (One-Time Codes, never delayed) or `"normal"`; anything else raises `ValueError`.
- `origin`: a short fixed word for what kind of message it is (`sign_in_code`, `welcome_email`), kept on the Email record.
- It **reads the setting on every call** (`sending_account_settings.chosen_account`), so a switch applies to the very next email. It picks that account's sender from the registry's senders, sends, and writes an **Email record**.
- A send that fails is **a recorded `failed` email, not an exception**. The caller reads `record.sent` / `record.status`. `error_code` is one of a fixed few: `recipient_refused` (staging's guard), `provider_error`, `send_failed`, `account_not_ready` (no sender for the chosen account in this environment). The exception's own text is never stored or logged (it could hold an address).
- If the record itself can't be written, the email has still gone (or failed) and the caller still gets its answer; the module logs `email record not written`.

`create_app` builds the one `SendingAccount` (`app.state.sending_account`) from `providers.email` and `providers.gmail_email` and hands it to the routers that send. **Nothing else holds a sender.**

### How other specs send email

1. Take the `SendingAccount` as a constructor argument of your router (as `auth_router` and `people_router` do); never import an `EmailSender` or read `providers.email`.
2. Render the message, then `sending.submit("invites", address, PlainMessage(subject, text), "normal", "your_origin")`.
3. Check `record.sent`. Show or log what your feature needs from it (`record.id`, `record.status`, `record.error_code`), never the address.
4. In tests, drive the HTTP API and read `/api/dev/outbox.json`; each message has `provider` (`fake` or `fake-gmail`) and `from`.

### Data

- `sending_account_settings`: one row (`id = 1`) inserted by the migration with its defaults: `chosen_account` (`wedding_domain` or `gmail`; default `wedding_domain`), `daily_budget` (1–2000, default 400; applied by the Email Queue ticket, not here), `gmail_address`, `gmail_state` (`not_connected`, `connected`, `grant_refused`), `gmail_connected_at`, `gmail_connected_by`, `updated_at`, `updated_by`. The Gmail refresh token will live in SSM, never here.
- `emails` (the Email record): `seq` (order), `id`, `stream`, `priority`, `recipient`, `contact_id` (when there is one), `origin`, `sending_account`, `provider`, `provider_message_id`, `status` (`queued`, `handed_over`, `delivered`, `bounced`, `complained`, `failed`, `cancelled`; this ticket writes `handed_over` and `failed`), `status_history` (JSON: status and time), `error_code`, `queued_at`, `handed_over_at`. No body, no Magic Link token. Kept until the Wind-down deletes everything (ADR-016).
- `settings_history` gains `old_text` and `new_text` for a setting that is a choice; a change of Sending Account writes one row, `setting = sending_account`, via `planning_settings.record_text_change`.

### Endpoints

| Route | Permission | What |
| :-- | :-- | :-- |
| `GET /api/settings/sending-account` | `manage_settings` (Super Admin only) | `{account, accounts: [{id, label, ready, state?, address?}]}`: the choice and each account's readiness (Wedding domain ready once a real domain is set, or in dev; Gmail ready only when connected **and** this environment has a Gmail sender) |
| `PUT /api/settings/sending-account` | `manage_settings` | `{"account": "wedding_domain" \| "gmail"}`. `422 gmail_not_connected` (not connected, grant refused, or no Gmail sender here), `422 unknown_sending_account`. Every real change is in the settings history. |
| `POST /api/dev/gmail-connection` | none (dev only, never mounted elsewhere) | `{"state": "connected" \| "not_connected" \| "grant_refused", "address"?}`: stands in for Connect Gmail until Google can be connected, so choosing Gmail can be tried. Listed in the route policy's `PUBLIC`. |

Anyone but the Super Admin gets `403` with the fixed body; nobody signed in gets `401`.

### Dev, staging and production

- **Dev:** two fake senders share one outbox: `fake` (the Wedding domain, `<stream>@<domain>`) and `fake-gmail` (all Streams from `wedding.dev@gmail.invalid`). Switch with the dev helper, then the next email shows in `/api/dev/outbox` under "Sent by".
- **Staging:** the allow-list guard wraps every sender that exists ([staging-safety.md](staging-safety.md)). There is no Gmail sender yet, so Gmail can't be chosen.
- **Production:** SES only for now.

### Web

`web/src/SendingAccount.tsx` at `/settings/email` (named `settings-email` in `screens.json`; reached from a link on **Settings**): both accounts as cards with their readiness and an **In use** marker; **Use the …** buttons, disabled while an account isn't ready; the refusal's code shown in words. 390 px; screenshot route `settings-email`. The Settings history lists the change as `Sending Account: Wedding domain → Gmail account`.

## Permissions and access checks

`manage_settings` only (never granted, so the Super Admin alone), through the one access check (`require`). Reading who can see the Sending Account in use (Admins and Bulk Send holders) arrives with the Bulk send screen.

## Tests

- `api/tests/test_sending_account.py` (HTTP API, real PostgreSQL, seed wedding, fake senders): the migration's defaults; the Super Admin sees each account's readiness; Admin, Inviter and Coordinator get the fixed `403` on read and write and change nothing, nobody signed in gets `401`; Gmail refused until connected (and after a refused grant) with `gmail_not_connected`, unknown account refused; a connected Gmail can be chosen and every change is in the history with who, old and new; a sign-in code is recorded with its Stream and account; after the switch the next code is recorded as `gmail`, `fake-gmail` and shows in the Dev Outbox from the one Gmail address; the welcome email goes through `submit` (Stream `updates`); a refused staging recipient and a missing sender are recorded `failed` with their codes and raise nothing; unknown Stream or priority and a non-`PlainMessage` raise; log lines carry the email id, Stream, account, status and code but never the Known Seed Staff's address; **no module outside `providers/`, `app.py`, `dev_routes.py` and `sending_account.py` imports an `EmailSender`, reads `providers.email` or calls `email.send`** (an AST scan: this is the test that fails if domain code sends directly); `bulk_send` says "from the Sending Account".
- `api/tests/test_staging_email_guard.py`: the guard tests run against both senders; `_guarded_email` wraps a Gmail sender in staging.
- `web/src/SendingAccount.test.tsx` and `web/e2e/sending-account.e2e.ts` (390 px): readiness, the disabled Gmail button, choosing and the saved message, the named refusal, `403` shows no settings; end to end with the dev helper and the history line.

## Known issues

- Connect Gmail, the Gmail adapter, the daily budget and the Email Queue are later tickets of Spec 4.5; until then Gmail exists only as the dev fake and `daily_budget` is stored but unused.
- A message reference for `submit` (#189) is not accepted yet.
- The Wedding domain's readiness is "a real domain is set" (`EMAIL_FROM_DOMAIN` not ending `.invalid`); it doesn't check SES's own state (sandbox, production access), see [troubleshooting](../troubleshooting.md#ses-still-in-the-sandbox).
