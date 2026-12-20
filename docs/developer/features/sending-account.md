# Sending Account

**What it does:** the Sending Account is where every email the app sends goes out from: the **Wedding domain** (Amazon SES in Mumbai, one address per Email Stream) or a **Gmail account** (one address for all Streams). The Super Admin chooses at **Settings → Email**; a **Sending Account module** is the only way the app sends email, and it records every email it sends. Spec 4.5 (#26), ticket #183. Decision: [ADR-029](../../adr/029-email-sending-account-domain-or-gmail.md); providers behind interfaces: [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md); logs scrubbed at the source: [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md).

Ticket #183 built the setting, the module, the record and the move of the two existing callers. Ticket #189 adds the **Email Queue** and the **Daily Budget** (below). Later tickets of the spec add the Gmail adapter and Connect Gmail, Bulk Runs and delivery events.

## How it works

Code: `api/src/wedding_api/sending_account.py` (the module), `sending_account_routes.py` (the routes), `providers/registry.py` (the senders), migration `0017_sending_account.py`.

### The module

```python
record = sending.submit(stream, recipient, message, priority, origin, contact_id=None)
```

- `stream`: one of the four Email Streams; anything else raises `ProviderError` before anything is sent.
- `message`: a `PlainMessage(subject, text, html=None)`, rendered by the caller and sent at once (One-Time Codes), or a `MessageRef(kind, id)`, which is **queued** and rendered when it is handed over (see [The Email Queue](#the-email-queue-and-the-daily-budget)). Anything else raises `TypeError`. A queued message must be `normal` priority.
- `priority`: `"code"` (One-Time Codes: a `PlainMessage`, sent at once, never delayed) or `"normal"`; anything else raises `ValueError`.
- `origin`: a short fixed word for what kind of message it is (`sign_in_code`, `welcome_email`), kept on the Email record.
- It **reads the setting on every call** (`sending_account_settings.chosen_account`), so a switch applies to the very next email. It picks that account's sender from the registry's senders, sends, and writes an **Email record**.
- A send that fails is **a recorded `failed` email, not an exception**. The caller reads `record.sent` / `record.status`. `error_code` is one of a fixed few: `recipient_refused` (staging's guard), `provider_error`, `send_failed`, `account_not_ready` (no sender for the chosen account in this environment). The exception's own text is never stored or logged (it could hold an address).
- If the record itself can't be written, the email has still gone (or failed) and the caller still gets its answer; the module logs `email record not written`.

`create_app` builds the one `SendingAccount` (`app.state.sending_account`) from `providers.email` and `providers.gmail_email` and hands it to the routers that send. **Nothing else holds a sender.**

### How other specs send email

1. Take the `SendingAccount` as a constructor argument of your router (as `auth_router` and `people_router` do); never import an `EmailSender` or read `providers.email`.
2. Register a renderer for your message kind, then `sending.submit("invites", address, MessageRef("your_kind", record_id), "normal", "your_origin")` (see the renderer contract below). Never put a rendered body or a Magic Link token in what you queue: pass the id and render the message in the renderer.
3. Check `record.status` (`handed_over`, `failed`, or `queued` for a message reference). Show or log what your feature needs from it (`record.id`, `record.status`, `record.error_code`), never the address.
4. In tests, drive the HTTP API and read `/api/dev/outbox.json`; each message has `provider` (`fake` or `fake-gmail`) and `from`.

### The Email Queue and the daily budget

Code: `api/src/wedding_api/email_queue.py` (worker, summary, budget, routes), `email_renderers.py` (the renderers of existing kinds), migration `0019_email_queue.py`, `infra/modules/email_queue/` (the schedule).

- **Queueing.** `submit(..., MessageRef(kind, id), "normal", origin)` writes an `emails` row with `status = queued`, `message_kind`, `message_id` (text) and the Sending Account chosen at that moment, and returns `record.status == "queued"`. Nothing is rendered or sent. Priority `code` with a `MessageRef` raises `ValueError`.
- **Renderer contract (for other specs).** `register_renderer(kind, fn)` in `sending_account.py`; `fn(conn, id, context) -> PlainMessage | None`. `id` is the stored text; `context.app_origin` is the app's origin (for links). Read what you need from the database with `conn`; issue any Magic Link **inside** the renderer so the token exists only in the message being handed over. Return `None` when there is nothing to send any more (the row becomes `cancelled`). Raising makes the row `failed` with `render_failed`; a kind nobody registered is `failed` with `no_renderer`. Register in a module that `email_queue.run_once` imports (`email_renderers.py`), because the worker runs in the ops function where the routers are never imported. The first kind is `welcome` (id = the new person's User id).
- **The worker, `email_queue.run_once(sending)`.** Reads the Sending Account. On the **Wedding domain**: hands over waiting emails oldest first (`ORDER BY seq`), pausing `1/10` s between sends (SES's per-second rate; `SES_PER_SECOND`), no budget. On **Gmail**: counts the rolling 24 hours (`sending_account = 'gmail'`, `handed_over_at` within 24 hours, status handed over or later; One-Time Codes included) and hands over at most `daily_budget` minus that. Each email takes the account chosen **when it goes**, so a switch applies to everything not yet handed over. A run stops after 500 emails or 240 s (the ops function's timeout is 300 s); the next run carries on.
- **Held, not lost.** If the Gmail connection's state is `grant_refused`, or Gmail isn't connected or has no sender here, the run hands nothing over and reports `held` (reason `grant_refused` or `gmail_not_ready`). A sender raising `providers.GrantRefused` sets the state `grant_refused` and stops the run, leaving the email queued. Reconnecting (state `connected`) releases the queue on the next run.
- **Idempotent.** One run at a time: a session advisory lock (`LOCK_KEY`) held on its own connection; an overlapping run answers `{"result": "busy"}` and does nothing. Each status write is guarded by `status = 'queued'`. A run that dies after a provider accepted an email but before its status was written could hand that one email over again on the next run (at-least-once); nothing is ever lost. The lock needs a session-mode connection (the Supabase session pooler, as the ops function uses; not the transaction pooler).
- **Where it runs.** `wedding-ops send-queue` (`ops.send_queue`), a command the ops function accepts as `{"command": "send-queue"}`; an EventBridge Scheduler schedule in the stack's schedule group invokes it every 5 minutes (`rate(5 minutes)`, one retry). The scheduler role may invoke only the ops function (`invoke-email-queue`, tested). The ops role gets `ses:SendEmail` like the API's; the stack also writes `email-from-domain` under the ops parameter path. **Staging:** `EMAIL_ALLOW_LIST` must also be entered under `/wedding/staging/ops/` (the worker refuses to start without it, like the API). Nudges: `SendingAccount.nudge()` runs a quick pass from a request (the welcome email uses it, so it still arrives at once), and `POST /api/email-queue/run` runs a bigger one.
- **Budget.** `sending_account_settings.daily_budget` (1–2000, default 400). `PUT /api/settings/email-budget` `{"daily_budget": n}` (`manage_settings`: the Super Admin only); a whole number outside the range, a string, a boolean or a missing value is `422 invalid_daily_budget`; a real change writes a `settings_history` row (`setting = daily_budget`, label "Daily email budget"). `GET /api/settings/sending-account` also returns `daily_budget`.
- **Summary.** `GET /api/email-queue/summary` for holders of `bulk_send`, `manage_settings` or `manage_hot_periods` (the last once Hot Periods exists; the route includes it only when the Permission is registered): `{account, grant_state, daily_budget, used_24h, waiting, oldest_queued_at, going_next_24h, expected_empty_at}`. Counts and times only. `going_next_24h` and `expected_empty_at` come from a simulation of the rolling window (each handed-over email frees its place 24 hours after it went); on the Wedding domain `expected_empty_at` is waiting ÷ 10 per second; while Gmail is held both are empty/zero. The Bulk send screen and Spec 6b.1's Planning Digest read it.
- **Logs.** `email queued`, `email handed over`, `email not handed over` (id, Stream, account, status, code) and one `email queue run` per run with `count` (handed over), `failed_count`, `waiting_count` and the result. Never an address, subject or text; the worker's report (JSON, printed by `wedding-ops`) holds counts only.

### Data

- `sending_account_settings`: one row (`id = 1`) inserted by the migration with its defaults: `chosen_account` (`wedding_domain` or `gmail`; default `wedding_domain`), `daily_budget` (1–2000, default 400; applied by the Email Queue worker), `gmail_address`, `gmail_state` (`not_connected`, `connected`, `grant_refused`), `gmail_connected_at`, `gmail_connected_by`, `updated_at`, `updated_by`. The Gmail refresh token will live in SSM, never here.
- `emails` (the Email record): `seq` (order), `id`, `stream`, `priority`, `recipient`, `contact_id` (when there is one), `origin`, `sending_account`, `provider`, `provider_message_id`, `message_kind` and `message_id` (the message reference of a queued email; empty for a code), `status` (`queued`, `handed_over`, `delivered`, `bounced`, `complained`, `failed`, `cancelled`; written so far: `queued`, `handed_over`, `failed`, `cancelled`), `status_history` (JSON: status and time), `error_code`, `queued_at`, `handed_over_at`. No body, no Magic Link token (a test inspects every stored column after queuing a message whose rendering holds a token). Kept until the Wind-down deletes everything (ADR-016).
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

`web/src/SendingAccount.tsx` at `/settings/email` (with the **Daily budget** form and the **Email queue** summary under the accounts; screenshot route `settings-email`) (named `settings-email` in `screens.json`; reached from a link on **Settings**): both accounts as cards with their readiness and an **In use** marker; **Use the …** buttons, disabled while an account isn't ready; the refusal's code shown in words. 390 px; screenshot route `settings-email`. The Settings history lists the change as `Sending Account: Wedding domain → Gmail account`.

## Permissions and access checks

`manage_settings` only (never granted, so the Super Admin alone), through the one access check (`require`). Reading who can see the Sending Account in use (Admins and Bulk Send holders) arrives with the Bulk send screen.

## Tests

- `api/tests/test_sending_account.py` (HTTP API, real PostgreSQL, seed wedding, fake senders): the migration's defaults; the Super Admin sees each account's readiness; Admin, Inviter and Coordinator get the fixed `403` on read and write and change nothing, nobody signed in gets `401`; Gmail refused until connected (and after a refused grant) with `gmail_not_connected`, unknown account refused; a connected Gmail can be chosen and every change is in the history with who, old and new; a sign-in code is recorded with its Stream and account; after the switch the next code is recorded as `gmail`, `fake-gmail` and shows in the Dev Outbox from the one Gmail address; the welcome email goes through `submit` (Stream `updates`); a refused staging recipient and a missing sender are recorded `failed` with their codes and raise nothing; unknown Stream or priority and a non-`PlainMessage` raise; log lines carry the email id, Stream, account, status and code but never the Known Seed Staff's address; **no module outside `providers/`, `app.py`, `dev_routes.py` and `sending_account.py` imports an `EmailSender`, reads `providers.email` or calls `email.send`** (an AST scan: this is the test that fails if domain code sends directly); `bulk_send` says "from the Sending Account".
- `api/tests/test_email_queue.py` (HTTP API and the `send-queue` entry point): a queued row holds only the reference and no token; rendering happens at hand-over; oldest first with no budget on the Wedding domain; on Gmail the budget holds emails back, a sign-in code still goes at once, and they go in order as the window frees; a switch applies to everything not yet handed over; a refused grant holds the queue and reconnecting releases it; an advisory-lock holder makes a run `busy` and three concurrent runs hand over each email once; cancelled and `no_renderer` outcomes; the ops handler accepts `send-queue`; logs carry counts only; the budget is Super Admin only, range-checked and in the history; the summary is counts only, `403` for anyone without one of the Permissions; the nudge.
- `infra/modules/email_queue/tests`: the schedule, the invoke grant limited to the ops function, the stack wiring; `infra/modules/app/tests` keep the roles least-privilege.
- `api/tests/test_staging_email_guard.py`: the guard tests run against both senders; `_guarded_email` wraps a Gmail sender in staging.
- `web/src/SendingAccount.test.tsx` and `web/e2e/sending-account.e2e.ts` (390 px): readiness, the disabled Gmail button, choosing and the saved message, the named refusal, `403` shows no settings; end to end with the dev helper and the history line.

## Known issues

- Connect Gmail and the Gmail adapter are later tickets of Spec 4.5; until then Gmail exists only as the dev fake, and outside dev the Gmail account has no sender, so a queue on Gmail is held (`gmail_not_ready`).
- At-least-once: see *Idempotent* above.
- The ops function needs the `email-from-domain` (and, on staging, the allow-list) parameter under its own path; without them the worker refuses to run and emails stay queued.
- The Wedding domain's readiness is "a real domain is set" (`EMAIL_FROM_DOMAIN` not ending `.invalid`); it doesn't check SES's own state (sandbox, production access), see [troubleshooting](../troubleshooting.md#ses-still-in-the-sandbox).
