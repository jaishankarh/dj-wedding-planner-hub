# Sending Account

**What it does:** the Sending Account is where every email the app sends goes out from: the **Wedding domain** (Amazon SES in Mumbai, one address per Email Stream) or a **Gmail account** (one address for all Streams). The Super Admin chooses at **Settings → Email**; a **Sending Account module** is the only way the app sends email, and it records every email it sends. Spec 4.5 (#26), ticket #183. Decision: [ADR-029](../../adr/029-email-sending-account-domain-or-gmail.md); providers behind interfaces: [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md); logs scrubbed at the source: [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md).

Ticket #183 built the setting, the module, the record and the move of the two existing callers. Ticket #189 adds the **Email Queue** and the **Daily Budget** (below). Later tickets add the Gmail adapter and Connect Gmail (#188), Bulk Runs (#191) and delivery events (#192).

## How it works

Code: `api/src/wedding_api/sending_account.py` (the module), `sending_account_routes.py` (the routes), `providers/registry.py` (the senders), migration `0030_sending_account.py`.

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

Code: `api/src/wedding_api/email_queue.py` (worker, summary, budget, routes), `email_renderers.py` (the renderers of existing kinds), migration `0032_email_queue.py`, `infra/modules/email_queue/` (the schedule).

- **Queueing.** `submit(..., MessageRef(kind, id), "normal", origin)` writes an `emails` row with `status = queued`, `message_kind`, `message_id` (text) and the Sending Account chosen at that moment, and returns `record.status == "queued"`. Nothing is rendered or sent. Priority `code` with a `MessageRef` raises `ValueError`.
- **Renderer contract (for other specs).** `register_renderer(kind, fn)` in `sending_account.py`; `fn(conn, id, context) -> PlainMessage | None`. `id` is the stored text; `context` carries `app_origin`, `engine`, `links` (Magic Links, `None` where this process can't issue them), `public_address` (a public file's address from its key) and `now`; a renderer that lacks what it needs raises `RenderNotReady` and the email stays queued. Read what you need from the database with `conn`; issue any Magic Link **inside** the renderer so the token exists only in the message being handed over. Return `None` when there is nothing to send any more (the row becomes `cancelled`). Raising makes the row `failed` with `render_failed`; a kind nobody registered is `failed` with `no_renderer`. `register_outcome(kind, fn)` is told what became of each email of that kind, inside the transaction that records it (`invitation_bulk` moves its Invitation Dispatch there). `queue_on(conn, ...)` queues inside the caller's transaction. Register in a module that `email_queue.run_once` imports (`email_renderers.py`), because the worker runs in the ops function where the routers are never imported. The first kind is `welcome` (id = the new person's User id); `auto_reply` (id = the Reply, [triage-inbox](triage-inbox.md#auto-reply)) is another.
- **The worker, `email_queue.run_once(sending)`.** Reads the Sending Account. On the **Wedding domain**: hands over waiting emails oldest first (`ORDER BY seq`), pausing `1/10` s between sends (SES's per-second rate; `SES_PER_SECOND`), no budget. On **Gmail**: counts the rolling 24 hours (`sending_account = 'gmail'`, `handed_over_at` within 24 hours, status handed over or later; One-Time Codes included) and hands over at most `daily_budget` minus that. Each email takes the account chosen **when it goes**, so a switch applies to everything not yet handed over. A run stops after 500 emails or 240 s (the ops function's timeout is 300 s); the next run carries on.
- **Held, not lost.** If the Gmail connection's state is `grant_refused`, or Gmail isn't connected or has no sender here, the run hands nothing over and reports `held` (reason `grant_refused` or `gmail_not_ready`). A sender raising `providers.GrantRefused` sets the state `grant_refused` and stops the run, leaving the email queued. Reconnecting (state `connected`) releases the queue on the next run.
- **Idempotent.** One run at a time: a session advisory lock (`LOCK_KEY`) held on its own connection; an overlapping run answers `{"result": "busy"}` and does nothing. Each email is claimed (`FOR UPDATE SKIP LOCKED`) from before it is rendered until its status is written, so a cancel either withdraws it first or waits and finds it handed over. A run that dies after a provider accepted an email but before its status was written could hand that one email over again on the next run (at-least-once); nothing is ever lost. The lock needs a session-mode connection (the Supabase session pooler, as the ops function uses; not the transaction pooler).
- **Where it runs.** `wedding-ops send-queue` (`ops.send_queue`), a command the ops function accepts as `{"command": "send-queue"}`; an EventBridge Scheduler schedule in the stack's schedule group invokes it every 5 minutes (`rate(5 minutes)`, one retry). The scheduler role may invoke only the ops function (`invoke-email-queue`, tested). The ops role gets `ses:SendEmail` like the API's; the stack also writes `email-from-domain` under the ops parameter path. **Staging:** `EMAIL_ALLOW_LIST` must also be entered under `/wedding/staging/ops/` (the worker refuses to start without it, like the API). Nudges: `SendingAccount.nudge()` runs a quick pass from a request (the welcome email uses it, so it still arrives at once), and `POST /api/email-queue/run` runs a bigger one.
- **Budget.** `sending_account_settings.daily_budget` (1–2000, default 400). `PUT /api/settings/email-budget` `{"daily_budget": n}` (`manage_settings`: the Super Admin only); a whole number outside the range, a string, a boolean or a missing value is `422 invalid_daily_budget`; a real change writes a `settings_history` row (`setting = daily_budget`, label "Daily email budget"). `GET /api/settings/sending-account` also returns `daily_budget`.
- **Summary.** `GET /api/email-queue/summary` for holders of `bulk_send`, `manage_settings` or `manage_hot_periods` (the last once Hot Periods exists; the route includes it only when the Permission is registered): `{account, grant_state, daily_budget, used_24h, waiting, oldest_queued_at, going_next_24h, expected_empty_at}`. Counts and times only. `going_next_24h` and `expected_empty_at` come from a simulation of the rolling window (each handed-over email frees its place 24 hours after it went); on the Wedding domain `expected_empty_at` is waiting ÷ 10 per second; while Gmail is held both are empty/zero. The Bulk send preview (which passes `extra=` to count its own emails behind the waiting ones) and Spec 6b.1's Planning Digest read it.
- **Logs.** `email queued`, `email handed over`, `email not handed over` (id, Stream, account, status, code) and one `email queue run` per run with `count` (handed over), `failed_count`, `waiting_count` and the result. Never an address, subject or text; the worker's report (JSON, printed by `wedding-ops`) holds counts only.

### Data

- `sending_account_settings`: one row (`id = 1`) inserted by the migration with its defaults: `chosen_account` (`wedding_domain` or `gmail`; default `wedding_domain`), `daily_budget` (1–2000, default 400; applied by the Email Queue worker), `gmail_address`, `gmail_state` (`not_connected`, `connected`, `grant_refused`), `gmail_connected_at`, `gmail_connected_by`, `updated_at`, `updated_by`. The Gmail refresh token will live in SSM, never here.
- `emails` (the Email record): `seq` (order), `id`, `stream`, `priority`, `recipient`, `contact_id` (when there is one), `origin`, `sending_account`, `provider`, `provider_message_id`, `message_kind` and `message_id` (the message reference of a queued email; empty for a code), `status` (`queued`, `handed_over`, `delivered`, `bounced`, `complained`, `failed`, `cancelled`; `delivered`, `bounced` and `complained` only from SES events), `status_history` (JSON: status and time), `error_code`, `queued_at`, `handed_over_at`. No body, no Magic Link token (a test inspects every stored column after queuing a message whose rendering holds a token). Kept until the Wind-down deletes everything (ADR-016).
- `settings_history` gains `old_text` and `new_text` for a setting that is a choice; a change of Sending Account writes one row, `setting = sending_account`, via `planning_settings.record_text_change`.

### Endpoints

| Route | Permission | What |
| :-- | :-- | :-- |
| `GET /api/settings/sending-account` | `manage_settings` (Super Admin only) | `{account, accounts: [{id, label, ready, state?, address?}]}`: the choice and each account's readiness (Wedding domain ready once a real domain is set, or in dev; Gmail ready only when connected **and** this environment has a Gmail sender) |
| `PUT /api/settings/sending-account` | `manage_settings` | `{"account": "wedding_domain" \| "gmail"}`. `422 gmail_not_connected` (not connected, grant refused, or no Gmail sender here), `422 unknown_sending_account`. Every real change is in the settings history. |
| `POST /api/settings/sending-account/gmail/connect` | `manage_settings` | `{"address"}` (the Gmail address being connected, also Google's `login_hint`) → `{"authorization_url"}`. `409 gmail_not_configured` if this stack has no OAuth client; `422 invalid_request` for a bad address. The browser then goes to Google. |
| `GET /api/settings/sending-account/gmail/callback` | `manage_settings` | Google's return (`code`, `state`, or `error`). Finishes Connect and answers `303` to `/settings/email?gmail=connected\|denied\|refused\|invalid_state`. Takes the session cookie (SameSite Lax lets the return carry it). |
| `DELETE /api/settings/sending-account/gmail` | `manage_settings` | Disconnect: deletes the refresh token, marks `not_connected`, and if Gmail was chosen switches to the Wedding domain (settings history). Returns the overview. |
| `GET /api/dev/google/authorize`, `POST /api/dev/google/revoke` | none (dev only, never mounted elsewhere) | The fake Google: its consent screen (approves at once; an address containing `deny` answers `access_denied`) and "Google revokes the grant" (the next Gmail send is `invalid_grant`). Listed in the route policy's `PUBLIC`. |

Anyone but the Super Admin gets `403` with the fixed body; nobody signed in gets `401`.

### Dev, staging and production

- **Dev:** two fake senders share one outbox: `fake` (the Wedding domain, `<stream>@<domain>`) and `fake-gmail` (all Streams from `wedding.dev@gmail.invalid`). Switch with the dev helper, then the next email shows in `/api/dev/outbox` under "Sent by".
- **Staging and production:** the Gmail adapter (`providers/gmail.py`) once the OAuth client is set up (`google-oauth-client-id` and `google-oauth-client-secret` in SSM, both or neither; the same two again under `ops/` for the queue worker; see [getting-started](../getting-started.md#gmail-oauth-client)). Without them Gmail is simply unavailable (`can_connect: false`, `409 gmail_not_configured`). Half of them refuses startup. Staging's allow-list guard wraps the Gmail sender too ([staging-safety.md](staging-safety.md)).

### Connect Gmail (#188)

- **Flow.** `begin_connect` makes a one-time `state` (stored only as a hash in `gmail_connect_attempts`, ten minutes, used once, only by the person who started it) and a PKCE verifier; the consent address asks for the scope `https://www.googleapis.com/auth/gmail.send` and nothing else, with `access_type=offline` and `prompt=consent`. `finish_connect` deletes the attempt first (a reused or wrong `state` is `invalid_state`), exchanges the code with the verifier, writes the refresh token to the **refresh-token store** and marks the connection `connected`.
- **The address** is the one the Super Admin typed (also the `login_hint`): with only `gmail.send` Google gives no identity, and the app never reads the account's mail. Gmail itself puts the real account in `From`.
- **The refresh token lives in one SSM SecureString**, `/wedding/<env>/gmail/refresh-token` (the stack passes its name as `GMAIL_REFRESH_TOKEN_PARAMETER`; OpenTofu never creates it, so it never reaches state). The API role may put and delete exactly that parameter; the ops function (the queue worker) may read exactly that parameter (`infra/modules/app`, tested in `test_iam_policies.py`). Never the database, a response, a log line or the web app (`test_gmail_connection.py` proves it). In dev a file under the fake directory stands in for it.
- **Grant refused.** `invalid_grant` from Google (on a refresh, or from the stub in tests) is `GrantRefused`. `SendingAccount.mark_grant_refused()` sets `grant_refused` (Gmail can't be chosen, the queue holds) and raises the existing `email send failed` event (`account=gmail`, `error_code=grant_refused`) at most once an hour (`gmail_event_at`). A One-Time Code that meets a refused grant is sent from the Wedding domain instead (recorded as such), so the Super Admin is never locked out of the screen that fixes it. Reconnecting clears the state and the queue goes.
- **Adapter** (`providers/gmail.py`): `GmailSender` refreshes an access token (kept in memory until a minute before it expires) and calls `users.messages.send` over `urllib`; a 400 (bad address) or 429 is a `ProviderError`, recorded `failed` with `provider_error`. `GoogleOAuth` builds the consent address and exchanges the code. No Google SDK is imported.

### Web

`web/src/SendingAccount.tsx` at `/settings/email` (with the **Daily budget** form and the **Email queue** summary under the accounts; screenshot route `settings-email`) (named `settings-email` in `screens.json`; reached from a link on **Settings**): both accounts as cards with their readiness and an **In use** marker; **Use the …** buttons, disabled while an account isn't ready; the refusal's code shown in words. 390 px; screenshot route `settings-email`. The Settings history lists the change as `Sending Account: Wedding domain → Gmail account`.

### Bulk Runs (Spec 4.5, #191)

Code: `api/src/wedding_api/bulk_runs.py` (the module), `bulk_runs_routes.py`, `web/src/BulkSend.tsx` (`/bulk-send`, `/bulk-send/runs`, `/bulk-send/runs/<id>`), `invitation_recipients.py`, `seed_bulk.py`, migrations `0045_bulk_runs.py` and `0062_dispatch_guest.py` (both phase `expand`).

- **Data.** `bulk_runs` (who, when, filters as ids and enums, counts, Sending Account, Hot Period id, cancelled at/by), `bulk_previews` (the email Contacts a preview chose, and in `recipients` each with the Guest it was for), `invitation_dispatches.bulk_run_id`, `.email_id` and `.guest_id`, and the Dispatch status `cancelled`.
- **Who gets which link (#385).** `invitation_recipients` holds the one rule; `guests_written_to(conn, households, household_id)` applies it for preview, Confirm and hand-over: an email whose owner is a live adult Guest invited to a Ceremony is that Guest's (Guest Link); every other email, including one whose owner is now a minor or invited to nothing, gets the Household Link.
- **Who is included.** Accepted, live, in reach, at least one invited Ceremony. A Household with a Bulk email still queued is always left out. Unless `send_again`, a run never makes a link that would replace one already sent (#120): a Household with a counted Household Dispatch on a channel other than email is left out whole; otherwise an address with a counted Dispatch (matched on `contact_id`, any mode) is left out, as is a Guest with a counted Dispatch of their own, and every Household-Link address once any Household Dispatch counts. A Household with nothing left (or already sent and with no email) is left out whole and counted as already sent, unless someone is still [left to reach](invitation-dispatch.md#left-to-reach) (a phone, say): then it is listed with those to send personally (`no_email`). `bulk_runs.unusable_contacts` reads the Contact's `bounce_state` (`bouncing`, `complained` or `unsubscribed`, see [Delivery events](#delivery-events-192)): those addresses are listed and not emailed, and a queued email to one is cancelled at hand-over.
- **Confirm** writes the run, a Dispatch and an Email Queue entry per email Contact in one transaction under an advisory lock, then adds the optional 6-hour Hot Period and nudges the worker. The same `preview_token` again answers the same run (`200`). `409`: `preview_stale` (the list changed or 30 minutes passed), `account_not_ready`, `nothing_to_send`.
- **Message kinds.** `invitation_bulk` (Household Link) and `invitation_bulk_guest` (one Guest's Guest Link); the queue row holds only the Dispatch id. A release without `invitation_bulk_guest` fails such a row (`no_renderer`) rather than send a Guest the Household Link.
- **At hand-over** `bulk_runs.render` builds the email from the Household as it is then, and records the Ceremonies and the cards actually sent ([which cards](invitation-dispatch.md#ceremony-assets-216); a Guest's are those of their own Ceremonies). It returns `None` (Cancelled) if the Household was removed, is invited to nothing, the address was removed or changed, or the rule now gives the address another kind of link or another Guest (a later run picks it up, with `send_again` if it now takes a Household Link already sent). It raises `Withdrawn` (Cancelled with `link_revoked` or `link_replaced` as the email's `error_code` and the Dispatch event's `detail_code`, shown in Dispatch history and on the run) if the Household Link was issued or revoked after Confirm by anything but this run: a Personal send, the Links screen, a removal.
- **The link and retries.** Only a hash of a link is stored, so a token can't be made twice. Each hand-over gets its own random 128-bit token of the run's one Household Link or Guest Link (`sendable_link(once="bulk-run:<id>")`, or one Guest Link per Guest with `guest_id`): the first creates the link (`magic_links.issued_for`), later ones add a token (`magic_link_tokens`). Every address and every retry of one run therefore works, so an at-least-once hand-over never leaves a delivered email with a dead link, and nothing about a token can be worked out from the database or the key. Revoking or replacing the link stops all its tokens ([magic-links](magic-links.md#tokens)).
- **Ops configuration.** The worker needs `link-hash-key` (the stack names the API's parameter in `LINK_HASH_KEY_PARAMETER`, and the ops role may read exactly that one) and `app-origin` (written under the ops path by the stack).

| Route (needs `bulk_send`) | |
| :-- | :-- |
| `GET /api/bulk-runs/options` | Inviters and Ceremonies to filter by, the account and its readiness |
| `POST /api/bulk-runs/preview` | `{side?, inviter_id?, ceremony_id?, has_email?, send_again?}`; counts (`personal_emails`, `household_emails`, `addresses_already_sent`, `links_replaced`, `guest_links_replaced`), lists (each address with its `guest`), today/later, `sample` and `personal_sample`; no link |
| `POST /api/bulk-runs` | `{preview_token, keep_ready?}` |
| `GET /api/bulk-runs` | runs started by the caller or reaching their Households, with counts by status |
| `GET /api/bulk-runs/{id}` | each Household's addresses, the `guest` a personal one was for, status and, if the app cancelled it, the `reason` |
| `POST /api/bulk-runs/{id}/cancel` | withdraws queued emails to Households in reach |

`bulk_send` is **Household-scoped**: the reach is every accepted Household with Reach every Household, otherwise the holder's Circle, and every list and count is inside it. Log fields: `bulk_run`, `count`, `cancelled_count`, ids.

### Unsubscribe and suppression (ADR-029, amended 2026-12-23)

Wedding domain only, and all of it is SES's own: the app has no unsubscribe page and no suppression list.

- **Account suppression list** (`infra/bootstrap/ses.tf`): on for `BOUNCE` and `COMPLAINT`. SES accepts a later send to a listed address but doesn't deliver it (a `Permanent`/`OnAccountSuppressionList` bounce). It covers every email from the account, both environments and sign-in codes too.
- **Contact list** (same file): one, `wedding`, because SES allows an account only one; topic `invitations` (production) and `staging-test` (staging), both opted in by default. The bootstrap writes `ses-contact-list` and `ses-contact-topic` under `/wedding/<env>/` and `/wedding/<env>/ops/`. Both or neither (startup refuses half). Without them mail goes as before, with no unsubscribe.
- **Which mail:** only the Bulk Invitation. `bulk_runs.render` (both kinds) sets `PlainMessage.unsubscribe_line` (the translated `message.invitation.unsubscribe`, holding `{unsubscribe_url}`); `SesEmailSender` then adds it to the text, puts SES's `{{amazonSESUnsubscribeUrl}}` in place of the marker and sends `ListManagementOptions` (list and topic), which makes SES add `List-Unsubscribe` and `List-Unsubscribe-Post`. SES creates the contact on the first send. Other email sets no line; the Gmail and fake senders add nothing (the fake records the line in the outbox).
- **What SES does to a recipient who unsubscribed:** it takes the send and reports a `Permanent` bounce with subtype `UnsubscribedRecipient`, without trying to deliver.
- **Access:** the API and ops roles may `ses:SendEmail` naming the list and nothing else on it; no deploy role may change the list or the suppression settings (`guards.tf`).

### Delivery events (#192)

Wedding domain only. Code: `api/src/wedding_api/email_events.py`, `ops_lambda.py`, migration `0046_contact_bounce_state.py` (phase `expand`), `infra/modules/email_events/`.

- **Publishing.** Every SES send names the stack's configuration set (`ses-configuration-set` in SSM, under the API and `ops/` paths); without it SES publishes nothing. The set has an event destination for Delivery, Bounce, Complaint, Reject, Delivery Delay and Subscription to the account's default EventBridge bus (SES publishes to no other). The rule `wedding-<env>-ses-events` matches `source = aws.ses` and `detail.mail.tags."ses:configuration-set"` = this stack's set (the two environments share the bus) and invokes the ops function, which only that rule may do (`aws_lambda_permission`).
- **The job.** `ops_lambda.handler` takes an event with `"source": "aws.ses"` as the `email-event` command (never on the CLI). The email is found by (`provider`, `provider_message_id`), locked before its Dispatch (as Cancel and the worker do).

| SES event | Email and Dispatch status | Contact |
| :-- | :-- | :-- |
| Delivery | `delivered` | |
| Bounce, `Permanent` | `bounced` (`bounce_permanent`) | `bouncing` |
| Bounce, `Permanent`, `UnsubscribedRecipient` | `bounced` (`unsubscribed`) | `unsubscribed` |
| Subscription: opted out of this environment's topic, or of everything | recorded only (`unsubscribed`) | `unsubscribed` |
| Subscription: opted back in to the topic | recorded only (`subscribed`) | `none`, if it was `unsubscribed` |
| Bounce, `Transient` or `Undetermined` | recorded only | |
| Complaint | `complained` | `complained` |
| Complaint reported as `not-spam` | recorded only | |
| Reject | `failed` (`rejected`), and `email send failed` for the Error Alarm | |
| DeliveryDelay | recorded only (`delayed`) | |

- **Forward only** (`dispatch._RANK`: handed over, failed, delivered, bounced, complained): a late Delivery never overwrites a Bounce or Complaint, and a bounce after a complaint changes nothing. A cancelled Dispatch never moves.
- **Once.** The EventBridge event id is kept in `emails.status_history` and as the Dispatch event's `provider_event_id`, so a retried event is `duplicate`. An unknown message id is `unknown` (logged with `count` 1) and dropped; other event types are `ignored`.
- **Contacts.** `contacts.bounce_state` (`none`, `bouncing`, `complained`, `unsubscribed`; migration `0048`) is set by the address the email went to, so it shows for every Household sharing it, and for codes and welcome emails too. Correcting the address links another Contact, which starts at `none`. A complaint is never downgraded; unsubscribing and subscribing again never change a bounce or a complaint, and of two subscription changes the newer wins (`bounce_state_at`).
- **Where it shows.** `contacts[].bounce_state` on `GET /api/households/{id}` and `/api/circle/{id}`; `bouncing_email` on each row of `GET /api/households` and `/api/circle`; `bounce_state` on each address of `GET /api/bulk-runs/{id}` (while the Household still has it). All inside the caller's reach.
- **Failed sends** raise `email send failed` for either account: the senders' wrapper (`providers/email_failures.py`), a refused Gmail grant, a missing sender (`account_not_ready`), a render failure in the worker and a Reject. The worker and the Reject run in the ops function, so the `email-send-failed` alarm has a metric filter on the ops log group as well as the API's.
- **Gmail** reports nothing: its emails stop at `handed_over` (or `failed` when Google refuses one), and the screens say so.
- **Logs:** `email event` with the email id, account, status, result and count; never an address or SES's diagnostic text.

## Permissions and access checks

`manage_settings` only (never granted, so the Super Admin alone), through the one access check (`require`). Bulk Send holders see which account is in use, and whether it is ready, on the Bulk send screen.

## Tests

- `api/tests/test_sending_account.py` (HTTP API, real PostgreSQL, seed wedding, fake senders): the migration's defaults; the Super Admin sees each account's readiness; Admin, Inviter and Coordinator get the fixed `403` on read and write and change nothing, nobody signed in gets `401`; Gmail refused until connected (and after a refused grant) with `gmail_not_connected`, unknown account refused; a connected Gmail can be chosen and every change is in the history with who, old and new; a sign-in code is recorded with its Stream and account; after the switch the next code is recorded as `gmail`, `fake-gmail` and shows in the Dev Outbox from the one Gmail address; the welcome email goes through `submit` (Stream `updates`); a refused staging recipient and a missing sender are recorded `failed` with their codes and raise nothing; unknown Stream or priority and a non-`PlainMessage` raise; log lines carry the email id, Stream, account, status and code but never the Known Seed Staff's address; **no module outside `providers/`, `app.py`, `dev_routes.py` and `sending_account.py` imports an `EmailSender`, reads `providers.email` or calls `email.send`** (an AST scan: this is the test that fails if domain code sends directly); `bulk_send` says "from the Sending Account".
- `api/tests/test_email_events.py` (the ops handler with SES event JSON, and the HTTP API): each event, out of order, repeated, unknown, the Contact marks and correction, the cross-Household test, logs, the seed's bounce, the configuration set on a send; `infra/modules/email_events/tests` pin the event types, the rule's scope and the invoke permission. Screenshots: `bulk-run-detail`, `household-bouncing`, `circle-bouncing`, `circle-bouncing-household`.
- `api/tests/test_unsubscribe.py`: what SES is asked to send (and only for Bulk Invitations), Subscription and unsubscribed-bounce events, ordering, logs; `infra/bootstrap/tests` and `infra/modules/app/tests` pin the suppression settings, the list, the parameters and who may touch them.
- `api/tests/test_bulk_personal.py`: who gets which link (table-driven), personal message and languages, addresses already sent, the queued kind, retries, revocation, history, the bounce rule, reach and logs.
- `api/tests/test_bulk_runs.py`: preview, confirm, who is included, atomic writes, cancel, the link across retries, the Hot Period, access and reach; `web/src/BulkSend.test.tsx`, `web/e2e/bulk-send.e2e.ts`. Screenshots: `bulk-send`, `bulk-send-preview`, `bulk-send-confirm`, `bulk-runs`, `bulk-run-detail`.
- `api/tests/test_email_queue.py` (HTTP API and the `send-queue` entry point): a queued row holds only the reference and no token; rendering happens at hand-over; oldest first with no budget on the Wedding domain; on Gmail the budget holds emails back, a sign-in code still goes at once, and they go in order as the window frees; a switch applies to everything not yet handed over; a refused grant holds the queue and reconnecting releases it; an advisory-lock holder makes a run `busy` and three concurrent runs hand over each email once; cancelled and `no_renderer` outcomes; the ops handler accepts `send-queue`; logs carry counts only; the budget is Super Admin only, range-checked and in the history; the summary is counts only, `403` for anyone without one of the Permissions; the nudge.
- `infra/modules/email_queue/tests`: the schedule, the invoke grant limited to the ops function, the stack wiring; `infra/modules/app/tests` keep the roles least-privilege.
- `api/tests/test_staging_email_guard.py`: the guard tests run against both senders; `_guarded_email` wraps a Gmail sender in staging.
- `web/src/SendingAccount.test.tsx` and `web/e2e/sending-account.e2e.ts` (390 px): readiness, the disabled Gmail button, choosing and the saved message, the named refusal, `403` shows no settings, Connect (the fake Google), Disconnect, a refused grant and a declined consent; the history line.
- `api/tests/test_gmail_connection.py` (HTTP API against the fake Google): connect, choose, a code recorded as Gmail, disconnect; only `gmail.send` with PKCE; a wrong, reused or someone else's `state`; `403`/`401`; the refresh token only in the store; the refused grant, its hourly event and reconnect. `api/tests/test_gmail_adapter.py`: contract tests against a stub HTTP server (refresh, send, `400`, `invalid_grant`, the code exchange) and the SSM store against moto. `test_provider_startup.py`: half-configured Gmail refuses startup.

## Known issues

- **Fixed before release:** a resubscribe that arrived before an older unsubscribe left no time on the unmarked Contact, so the older one won. Subscribing again now records `bounce_state_at` on an unmarked Contact too.
- **Unsubscribe is unproven on real AWS.** Checked against AWS's documentation (the archived `awsdocs/amazon-ses-developer-guide` and search results of the current pages) and the botocore service model, not against SES. To check on the first staging Bulk send: the footer link and the mail app's unsubscribe button appear; unsubscribing moves the address to **Unsubscribed**; a second send to it is reported as an `UnsubscribedRecipient` bounce; the `Subscription` event reaches EventBridge with the configuration set tag; `SendEmail` with the contact list is allowed by the functions' IAM policy. Also unchecked: whether SES ever applies the contact list to mail sent without `ListManagementOptions` (we rely on it not doing so for codes).
- Unsubscribing on SES's page lists both topics, and "unsubscribe from all" there stops both environments' invitations for that address. Staging mails only allow-listed addresses.
- A preview doesn't show the unsubscribe line, and a Bulk email on Gmail has none.
- An unsubscribed address can't be subscribed again from the app: the person uses the unsubscribe page from an earlier email, or a Tech Deputy changes the contact in SES (the mark then clears only if SES reports the change).
- A Bulk email replaces the Household's earlier link when it is handed over. If the provider then refuses it, the earlier link is already dead and the new one was never delivered: send again.
- Delivery events are unproven on real AWS: the event JSON in the tests follows SES's documented event-publishing shapes, written without access to the AWS docs from the build session. Check on the first staging send that a Dispatch moves to Delivered.
- An event for an email whose record isn't committed yet (SES answering within the instant between hand-over and commit) is counted as `unknown` and dropped: that email stays `handed_over`.
- A bouncing, complained or unsubscribed mark has no manual "clear": correct the address (another Contact). Removing and re-adding the same address keeps the mark.
- Sends through SES now name the configuration set, whose delivery options require TLS: a receiving server without TLS gets nothing and reports a bounce.
- An `invitation_bulk` email queued by the previous release to an address an invited adult owns is **Cancelled** at hand-over: it would now carry their Guest Link. It needs the next Bulk Run.
- An address one Guest owns doesn't become the Household's own when a second Guest gives it: that is #387. Staff can change **Whose is it?** on the Contact by hand.
- A Household that is waiting in one run can't be added to another until it goes or is cancelled.
- Until the Google Cloud OAuth client exists (#194, a human step), Gmail can't be connected on staging or production: the Connect button says so, and a queue on Gmail would be held (`gmail_not_ready`). The adapter is tested against a stub HTTP server only; the first real Connect on staging is the first time it meets Google.
- The address shown is the one typed at Connect: if the person signs in to Google with a different account, mail goes from that account and the screen still shows the typed address.
- The ops function also needs `google-oauth-client-id` and `google-oauth-client-secret` under its own path for the Gmail worker; without them (and with the API having them) a queued email on Gmail is held (`gmail_not_ready`) on the ops side.
- At-least-once: see *Idempotent* above.
- The ops function needs the `email-from-domain` (and, on staging, the allow-list) parameter under its own path; without them the worker refuses to run and emails stay queued.
- The Wedding domain's readiness is "a real domain is set" (`EMAIL_FROM_DOMAIN` not ending `.invalid`); it doesn't check SES's own state (sandbox, production access), see [troubleshooting](../troubleshooting.md#ses-still-in-the-sandbox).
