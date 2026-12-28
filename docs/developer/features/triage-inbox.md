# Triage Inbox

**What it does:** files the free-text emails relatives send back to the wedding (a **Reply**) and shows them to staff holding **Handle Replies** in the **Triage Inbox**, matched to exactly one accepted Household by the sender's email Contact, or **Unmatched**. Staff read a Reply, record what it says on the Household (Spec 4.3), and mark it Resolved. Spec 5.3 (#30); this page covers the thin slice (ticket #287) and the Auto-Reply (#290). ADR-007 (matching, never send a link to the wrong family), ADR-012 (provider interface), ADR-021 (logs), ADR-029 (the Triage Inbox works only with the Wedding domain as the Sending Account).

Attachments: ticket #293. Receiving on the wedding domain: ticket #289. The Auto-Reply: ticket #290. Still to come in Spec 5.3: attaching and moving Unmatched Replies and the Household's Replies section (#292).

## How it works

```mermaid
flowchart LR
  A[Raw email] -->|dev: POST /api/dev/inbound| F[FakeInbound]
  A -->|"MX, SES receipt rule (Mumbai)"| B[("inbound bucket")]
  B --> J["ops job triage-inbound"]
  J --> S[SES adapter]
  F --> T["Triage.file()"]
  S --> T
  T -->|contact lookup| H[(households, contacts)]
  T --> R[(replies)]
  T --> D[AutoReplies.answer]
  D -->|"submit: rsvp, message reference"| Q[(emails)]
  R --> I["/api/replies (Handle Replies)"]
```

| Module | What |
| :-- | :-- |
| `providers/__init__.py` | `InboundMail.from_event(event) -> [ReceivedEmail(provider_message_id, raw, verdicts)]` and `discard(id)`; verdicts `spam`, `virus`, `spf`, `dkim`, `dmarc`, each `pass`, `fail` or `gray` |
| `providers/fake.py` | `FakeInbound`: `receive(raw, verdicts=None, message_id=None)` stores `inbound/<hash>.eml` and `.json` under `FAKE_PROVIDER_DIR`; `fetch` reads them back |
| `providers/aws.py` | `SesInbound`: reads the raw object `inbound-mail/<SES message id>` for each SES receipt record, with the receipt's verdicts |
| `providers/staging_guard.py` | `AllowListInbound`: staging only ([staging safety](staging-safety.md)) |
| `triage_inbound.py` | The ops job `triage-inbound`: inbound provider → `Triage.file`, with the Auto-Reply; if the email sender can't be built the mail is still filed and not answered (`auto reply unavailable`) |
| `triage.py` | The Triage module, the only writer of `replies`: `file`, `list`, `read`, `resolve`, `unresolve`, `summary` |
| `auto_reply.py` | The pure decider `decide`, `AutoReplies.answer` and the `auto_reply` renderer |
| `triage_routes.py` | The `/api/replies` routes |
| `dev_routes.py` | `POST /api/dev/inbound` and the **Receive an email** form on the Dev Outbox page |
| `seed_replies.py` | Three seeded Replies (matched Unread, Unmatched Unread, matched Resolved) |
| `web/src/Triage.tsx` | The Triage Inbox (`/triage`) and a Reply (`/triage/<id>`) |

### Receiving on the wedding domain (#289)

SES allows **one active receipt rule set per region per account**, and staging and production share the account, so the pipeline is split:

| Where | What |
| :-- | :-- |
| `infra/bootstrap/inbound.tf` (account-wide) | For both environments: the bucket `wedding-<env>-inbound-mail-<account>` and its KMS key (`alias/wedding-<env>-inbound-mail`). The rule set `wedding-inbound` (active), one rule per deployed environment (`wedding-<env>-inbound`), the MX records |
| `infra/modules/inbound_mail` (each stack) | SES's permission to invoke the ops function; the bucket's name for the app. Nothing that holds mail |
| `infra/modules/app`, `parameters` | The ops role's grants; `ops/inbound-mail-bucket`, `ops/private-bucket`, `reply-to-domain` |

- **Addresses.** Production receives `rsvp@`, `invites@` and `updates@<domain>`; staging the same names `@staging.<domain>`, so a real reply can never reach staging. `codes@` has no rule, so SES refuses it. Each has `MX 10 inbound-smtp.ap-south-1.amazonaws.com`.
- **Rule.** Spam and virus scan on; stores the raw message under `inbound-mail/` (SSE-KMS), then invokes the ops function asynchronously with the receipt (SES message id and verdicts, `PROCESSING_FAILED` counted as `gray`).
- **Bucket.** Public access blocked, TLS only, never versioned, objects expire after 30 days. Only SES, from this account and this environment's rule, may write; only the ops role may read.
- **Job.** `ops_lambda` sends an `aws:ses` event to `triage-inbound`, which files each message (attachments go to the **private** bucket, so they outlive the raw mail). A virus-positive message is dropped and counted by `Triage.file`; a message already filed is skipped, so Lambda's retries are safe. Any failure (say the object is missing, or the Auto-Reply can't be queued) fails the invocation with a fixed message: SES invokes asynchronously, so Lambda retries twice (about 1 and 2 minutes later, its defaults) and the ops Lambda error alarm fires. After the last try the event is dropped (there is no dead-letter queue); the raw mail stays in the bucket for 30 days, and a Reply already filed stays in the Inbox with `auto_reply` null ([RUNBOOK](../../RUNBOOK.md#replies-arent-arriving-in-the-triage-inbox)).
- **Rollback.** Deploying a Release from before receiving removes only what its stack doesn't declare: the Lambda permission, the ops role's grants and the `inbound-mail-bucket`, `reply-to-domain` and marker parameters. All are remade by the next deploy of a newer Release. Bucket, key, stored mail, rule and MX stay, so mail is still stored but not filed ([RUNBOOK](../../RUNBOOK.md#roll-back-to-a-release-from-before-email-receiving)). Not yet tried against AWS.
- **Re-apply order.** The bootstrap makes a rule and MX record only for an environment whose stack has written `/wedding/<env>/inbound-mail/bucket` (SES checks at creation that it can write the bucket and invoke the function). After an environment's first deploy with #289, re-apply the bootstrap ([getting started](../getting-started.md#bootstrap-the-aws-account)).

### Reply-To

A per-Stream setting, `providers.STREAM_REPLY_TO`: on for `invites`, `rsvp` and `updates`, off for `codes`. The Wedding domain's sender (SES; the fake in dev) adds `Reply-To: rsvp@<reply-to-domain>` for those Streams; the Gmail sender never does. The stack writes `reply-to-domain` (production the domain, staging `staging.<domain>`; none without a domain). The Dev Outbox shows the header.

### Filing

`Triage.file(received)`:

1. Idempotent on the provider message id: a message already filed returns `{"reply_id": <the same>, "filed": false}`. The Reply row is committed before the slower steps (6 and 7), so a run that fails or is stopped there leaves the words in the Inbox; the next delivery of the message (Lambda's retry) finishes what is missing. It stores no attachment twice (each has the same id and object key every time, and the rows are written together after every `put`) and answers no Reply twice (`answer` keeps a decision already made).
2. A `virus: fail` verdict drops the message (`reply dropped`, a count only); nothing is stored.
3. Parses the MIME with Python's `email` package: From (normalised with `normalise_email`; an address that can't be normalised becomes empty), Subject, Date (`sent_at`), Message-ID, In-Reply-To, and the text part, or the HTML part converted to text (tags, `script` and `style` dropped). Text over 100 KB (`TEXT_MAX_BYTES`, in UTF-8 bytes) is cut and `text_truncated` set; the screen says so.
4. Matches the From address through Spec 2.1's contact lookup (`Households.lookup("email", …)`, accepted Households only): exactly one → `matched` with its `household_id`; several → `unmatched_several`; none (or no address) → `unmatched_none`. A later Contact change never re-files an old Reply.
5. Stores the Reply as `unread`.
6. Keeps its attachments (#293): images (`image/*`) and PDFs up to 10 MB each (`ATTACHMENT_MAX_BYTES`), at most 10 per Reply (`ATTACHMENTS_KEPT`), are `put` in the **private** bucket at `reply-attachments/<reply id>/<attachment id>` with their content type (the key never holds the file name). Every attachment, kept or not, gets a `reply_attachments` row (file name, content type, size, `object_key` null when not kept).

7. Hands the Reply to the Auto-Reply (below). A failure there is logged (`auto reply failed`), never un-files the Reply and is raised, so the job fails and Lambda's retry answers it (`answer` queues nothing for a Reply already decided). A failure only in handing the queued email over is swallowed (`auto reply hand-over left to the queue`): the worker's next run sends it.

### Auto-Reply

Whoever files mail builds `Triage(engine, clock, storage, AutoReplies(sending, own_domain))`; without it nothing is answered. The dev inbound route does; so does the `triage-inbound` job. `own_domain` is the wedding's mail domain (`EMAIL_FROM_DOMAIN`, `dev.invalid` in dev).

**The decider** (`decide`, pure) answers `none` when any of these holds, else `link_and_help` (matched) or `help_only` (Unmatched):

| Rule | `none` when |
| :-- | :-- |
| Sending Account | not the Wedding domain |
| Verdicts | spam `fail`, or DMARC `fail` (`gray` passes) |
| Automatic | `Auto-Submitted` other than `no`; `Precedence: bulk`, `list` or `junk`; `List-Id`; `Return-Path: <>` |
| Sender | empty; `mailer-daemon`, `postmaster`, `no-reply`, `noreply`, `do-not-reply`, `donotreply`; any address at our own domain (mail loops) |
| Rate | an Auto-Reply to this address in the last 24 hours (`replies.auto_reply`, `received_at`) |
| Wedding-wide limit | 100 Auto-Replies in the last 24 hours (`DAILY_CAP`); for an Unmatched sender, 30 Auto-Replies to Unmatched senders (`UNMATCHED_DAILY_CAP`) |

`answer` also records `none` for an Unmatched sender when no Help Number is set (nothing to say). It decides, writes `replies.auto_reply` and `auto_reply_email_id`, and queues the email (`rsvp` Stream, reference `auto_reply` + Reply id, origin `auto_reply`) in one transaction under one advisory lock for the whole wedding (so Replies filed together can't both pass a limit), then nudges the Email Queue. The recipient is the matched Contact's stored address, else the normalised From address; `Reply-To` and other headers are never read for it.

**At hand-over** the renderer builds the text from the Catalogue (`message.auto_reply.*`); no body or token is stored. It cancels the email if Gmail has been chosen since (`gmail_account`) or the address is now bouncing or complained. The link goes only if the address is still a Contact of exactly that one Household, else the help-only text. It takes the link with `sendable_link(..., keep_live=True)` ([magic-links](magic-links.md#sendable_link-for-sending-specs-44-45)), so no earlier link stops working. Matched: the Household's Preferred Language. Help only: English, plus the help line in Kannada, Tamil and Hindi (an untranslated one is left out).

### Attachments

The Reply view lists `attachments: [{id, file_name, content_type, size, stored, url}]`. A kept one's `url` is `storage.link("private", key, expires_in=300)`: a signed `GET` that works for 5 minutes (`LINK_SECONDS`; S3 presigned in staging and production, `/api/dev/files/...` with the fake). Only holders of Handle Replies get the view, so only they get links. The web app opens each link in a new tab, never as an inline image: the Content Security Policy allows images from the app itself only (`security/headers.json`), and widening it for the bucket would need an ADR. Nothing from an attachment goes to any AI or a Vendor, and file names are never logged.

### Data

`reply_attachments` (same migration): `id`, `reply_id`, `position`, `object_key` (null: listed only), `file_name`, `content_type`, `size`.

`replies` (migration `0025`, expand): `id`, `provider_message_id` (unique), `received_at`, `sent_at`, `from_address`, `subject`, `text`, `text_truncated`, `message_id`, `in_reply_to`, the four verdicts, `match`, `household_id` (null when Unmatched), `attached_by` and `attached_at` (for #292), `state` (`unread`, `read`, `resolved`, `not_a_reply`), `resolved_by`, `resolved_at`, `auto_reply` and `auto_reply_email_id` (for #290). Sender, subject and text are personal data and may hold health details: read only through Handle Replies, never logged, never sent to any AI or Vendor.

### Endpoints

| Route | Needs | Answers |
| :-- | :-- | :-- |
| `GET /api/replies?state=&match=` | Handle Replies | `{"replies": [{id, received_at, from, subject, match, state, household: {name, side, inviter} \| null}], "counts": {all, unread, resolved, matched, unmatched}, "gmail_inbox": address \| null}` (set while Gmail is the Sending Account; the screen then says no Auto-Replies are sent), Unread first then newest; `state` one of the states, `match` `matched` or `unmatched` (else `422`). Not a reply is left out unless asked for by state |
| `GET /api/replies/summary` | Handle Replies | `{unread, unmatched, oldest_unmatched_at}` for the Inbox badge and the Planning Digest (Spec 6b.1) |
| `GET /api/replies/{reply_id}` | Handle Replies | The whole Reply (adds `text`, `truncated`, `sent_at`, `message_id`, `in_reply_to`, `verdicts`, `resolved_by`, `resolved_at`); marks an Unread one Read. `404` for an unknown or malformed id |
| `POST /api/replies/{reply_id}/resolve` | Handle Replies | Resolved, with who and when |
| `POST /api/replies/{reply_id}/unresolve` | Handle Replies | Unread again |
| `POST /api/dev/inbound` | dev only (`PUBLIC`, mounted only when `APP_ENV=dev`) | JSON `{"raw", "message_id"?, "verdicts"?}` → `{"reply_id", "filed"}`; the outbox page's form (from, subject, text) redirects back to the outbox |

### Access

- **Handle Replies** (`handle_replies`, group Households, Admin and Coordinator Role defaults) reads and resolves every Reply. Coordinators read every Reply although they otherwise see only their Posts' Guests (Spec 5.3, assumed default, on #120).
- A Reply names its Household (name, Side, Inviter) to every holder. The Household's **id** is added to the single-Reply view only when the caller reaches that Household for Manage Households (`access.may(user, "manage_households", household=…)`); the list never carries it. So a Coordinator, or an Inviter granted Handle Replies, sees whose it is but can't open it (the Households routes answer `403` or `404`).
- No route here takes `{household_id}`; #292's Household-scoped routes join the staff cross-Household catalogue (`api/tests/cross_household.py`).

### Logs

`reply filed` (`reply`, `match`, `household`, `count`, `stored` and `listed` attachments), `reply refiled` (`reply`, and the `stored` and `listed` attachments this delivery added), `reply dropped` (`outcome=virus`, `count`), `reply opened` (`reply`, `state`), `reply state changed` (`reply`, `state`, `by`), `auto reply` (`reply`, `auto_reply`, `email`), `auto reply failed`, `auto reply hand-over left to the queue`. Never the sender, subject, text or a file name ([logging-and-alarms](logging-and-alarms.md)).

## Tests

- `api/tests/test_triage_inbox.py`: matching (the Known Seed Guest's email → matched; shared by two Households → `unmatched_several`; unknown and a Proposed Household's Contact → `unmatched_none`), refiling, reading marks Read, resolve and unresolve, filters, counts and order, summary, refusals (Inviter without Handle Replies `403`, signed out `401`), a Coordinator and a granted Inviter see the name but no id, 100 KB cut, HTML-only mail, no sender, the seed, and a log-scrub test that the sender, subject and text never reach a log line.
- `api/tests/test_auto_reply_decider.py` (the decider table) and `api/tests/test_auto_reply.py` (through the dev inbound route and Dev Outbox: exact link, no link when Unmatched, `Reply-To` ignored, the 24 hours on the injected clock, the wedding-wide limit, Replies filed at once, Gmail, no body or token stored, nothing sensitive logged).
- `api/tests/test_reply_attachments.py`: a JPEG and a PDF kept and served, an oversize image and a `.docx` listed only, at most 10 kept, links expire after 5 minutes (the fake storage's clock moved on), no link without Handle Replies, refiling stores nothing twice, file names never logged.
- `api/tests/test_inbound_mail.py`: the job and `SesInbound` with a recorded SES receipt event (`tests/fixtures/ses_receipt_event.json`) and moto S3: matched Reply, retry, a retry after attachment storage failed, virus FAIL, attachments, staging allow-list, logs.
- `api/tests/test_reply_to.py`: Reply-To per Stream and account, the Dev Outbox header.
- `infra/modules/inbound_mail/tests/`: bucket, key, permission, role grants, rule set and MX.
- `web/src/Triage.test.tsx`: the list, filters, refusal, the Reply view with and without Open Household, resolve and Mark Unread, the cut note, attachments.
- `web/e2e/triage.e2e.ts`: an Admin opens, resolves and re-opens a seeded Unmatched Reply, opens a matched Reply's Household, and opens a Reply's photo while a `.docx` is named only.

## Known issues

- Nothing limits how many `triage-inbound` runs happen at once, so a burst of mail can use the account's Lambda concurrency, which the API shares. No reservation is possible until the quota is raised ([RUNBOOK](../../RUNBOOK.md#a-burst-of-mail-to-rsvp-can-slow-the-site)).
- A Reply over the wedding-wide limit is filed but never answered later, and the Inbox doesn't say so (`replies.auto_reply` is `none`). The limits are constants in `auto_reply.py`.
- Auto-Replies carry no `Auto-Submitted` header of their own (the `EmailSender` interface has none). Our own addresses and the 24-hour limit guard against loops.
- Forged From addresses that pass DMARC (domains with no policy) could each get one help-only email a day, up to the wedding-wide limit above (30 of the 100 go to Unmatched senders).
- Fixed before release: when storing an attachment failed, the retry reported the message as filed already, so the attachments and the Auto-Reply were lost. A later delivery now finishes the filing (Filing, step 1).
- Erasure (a Deletion Request, #213) and the Wind-down coverage test don't exist yet: when they land, they must remove `replies` and `reply_attachments` rows and the `reply-attachments/` objects of the Household. Unmatched Replies have no Household, so Wind-down (ADR-016) deletes all of them.

- Nothing is received until the bootstrap has been re-applied after the stack's deploy (above). Reply-To is set as soon as the stack is deployed, so a reply sent in between bounces.
- Staging's mail goes From `<stream>@<domain>` (shared with production): a mail app that ignores Reply-To and answers the From address reaches production, where it is filed as an ordinary (Unmatched) Reply.
- Mail that arrives while an environment runs a Release from before receiving is stored for 30 days but never filed: there is no replay.
- Fixed before release: the bucket and key were the stack's, so rolling back would have failed destroying a bucket with mail in it, after removing part of receiving and scheduling the key for deletion. They moved to the bootstrap. A branch from before that move, which still declares them, fails at `apply-infra` (bucket already exists) once the bootstrap has made them; nothing is destroyed.
- A message whose job fails all three tries is not filed or answered later by itself: invoke the ops function with the same event, or ask the sender to send it again (RUNBOOK). The Inbox doesn't mark a Reply whose answering failed.
- Fixed before release: a passing failure while answering was swallowed, so the run succeeded, nothing retried and the Auto-Reply was lost.
