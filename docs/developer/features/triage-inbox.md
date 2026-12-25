# Triage Inbox

**What it does:** files the free-text emails relatives send back to the wedding (a **Reply**) and shows them to staff holding **Handle Replies** in the **Triage Inbox**, matched to exactly one accepted Household by the sender's email Contact, or **Unmatched**. Staff read a Reply, record what it says on the Household (Spec 4.3), and mark it Resolved. Spec 5.3 (#30); this page covers the thin slice, ticket #287. ADR-007 (matching, never send a link to the wrong family), ADR-012 (provider interface), ADR-021 (logs), ADR-029 (the Triage Inbox works only with the Wedding domain as the Sending Account).

Attachments: ticket #293. Receiving on the wedding domain: ticket #289. Still to come in Spec 5.3: the Auto-Reply (#290), attaching and moving Unmatched Replies and the Household's Replies section (#292).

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
  R --> I["/api/replies (Handle Replies)"]
```

| Module | What |
| :-- | :-- |
| `providers/__init__.py` | `InboundMail.from_event(event) -> [ReceivedEmail(provider_message_id, raw, verdicts)]` and `discard(id)`; verdicts `spam`, `virus`, `spf`, `dkim`, `dmarc`, each `pass`, `fail` or `gray` |
| `providers/fake.py` | `FakeInbound`: `receive(raw, verdicts=None, message_id=None)` stores `inbound/<hash>.eml` and `.json` under `FAKE_PROVIDER_DIR`; `fetch` reads them back |
| `providers/aws.py` | `SesInbound`: reads the raw object `inbound-mail/<SES message id>` for each SES receipt record, with the receipt's verdicts |
| `providers/staging_guard.py` | `AllowListInbound`: staging only ([staging safety](staging-safety.md)) |
| `triage_inbound.py` | The ops job `triage-inbound`: inbound provider → `Triage.file` |
| `triage.py` | The Triage module, the only writer of `replies`: `file`, `list`, `read`, `resolve`, `unresolve`, `summary` |
| `triage_routes.py` | The `/api/replies` routes |
| `dev_routes.py` | `POST /api/dev/inbound` and the **Receive an email** form on the Dev Outbox page |
| `seed_replies.py` | Three seeded Replies (matched Unread, Unmatched Unread, matched Resolved) |
| `web/src/Triage.tsx` | The Triage Inbox (`/triage`) and a Reply (`/triage/<id>`) |

### Receiving on the wedding domain (#289)

SES allows **one active receipt rule set per region per account**, and staging and production share the account, so the pipeline is split:

| Where | What |
| :-- | :-- |
| `infra/bootstrap/inbound.tf` (account-wide) | The rule set `wedding-inbound` (active), one rule per environment (`wedding-<env>-inbound`), the MX records |
| `infra/modules/inbound_mail` (each stack) | The bucket `wedding-<env>-inbound-mail-<account>`, its KMS key, SES's permission to invoke the ops function |
| `infra/modules/app`, `parameters` | The ops role's grants; `ops/inbound-mail-bucket`, `ops/private-bucket`, `reply-to-domain` |

- **Addresses.** Production receives `rsvp@`, `invites@` and `updates@<domain>`; staging the same names `@staging.<domain>`, so a real reply can never reach staging. `codes@` has no rule, so SES refuses it. Each has `MX 10 inbound-smtp.ap-south-1.amazonaws.com`.
- **Rule.** Spam and virus scan on; stores the raw message under `inbound-mail/` (SSE-KMS), then invokes the ops function asynchronously with the receipt (SES message id and verdicts, `PROCESSING_FAILED` counted as `gray`).
- **Bucket.** Public access blocked, TLS only, never versioned, objects expire after 30 days. Only SES, from this account and this environment's rule, may write; only the ops role may read.
- **Job.** `ops_lambda` sends an `aws:ses` event to `triage-inbound`, which files each message (attachments go to the **private** bucket, so they outlive the raw mail). A virus-positive message is dropped and counted by `Triage.file`; a message already filed is skipped, so Lambda's retries are safe. Any failure (say the object is missing) fails the invocation with a fixed message: Lambda retries twice and the ops Lambda error alarm fires; the raw mail stays in the bucket for 30 days.
- **Re-apply order.** The bootstrap makes a rule and MX record only for an environment whose stack has written `/wedding/<env>/inbound-mail/bucket` (SES checks at creation that it can write the bucket and invoke the function). After an environment's first deploy with #289, re-apply the bootstrap ([getting started](../getting-started.md#bootstrap-the-aws-account)).

### Reply-To

A per-Stream setting, `providers.STREAM_REPLY_TO`: on for `invites`, `rsvp` and `updates`, off for `codes`. The Wedding domain's sender (SES; the fake in dev) adds `Reply-To: rsvp@<reply-to-domain>` for those Streams; the Gmail sender never does. The stack writes `reply-to-domain` (production the domain, staging `staging.<domain>`; none without a domain). The Dev Outbox shows the header.

### Filing

`Triage.file(received)`:

1. Idempotent on the provider message id: a message already filed returns `{"reply_id": <the same>, "filed": false}` and changes nothing.
2. A `virus: fail` verdict drops the message (`reply dropped`, a count only); nothing is stored.
3. Parses the MIME with Python's `email` package: From (normalised with `normalise_email`; an address that can't be normalised becomes empty), Subject, Date (`sent_at`), Message-ID, In-Reply-To, and the text part, or the HTML part converted to text (tags, `script` and `style` dropped). Text over 100 KB (`TEXT_MAX_BYTES`, in UTF-8 bytes) is cut and `text_truncated` set; the screen says so.
4. Matches the From address through Spec 2.1's contact lookup (`Households.lookup("email", …)`, accepted Households only): exactly one → `matched` with its `household_id`; several → `unmatched_several`; none (or no address) → `unmatched_none`. A later Contact change never re-files an old Reply.
5. Stores the Reply as `unread`.
6. Keeps its attachments (#293): images (`image/*`) and PDFs up to 10 MB each (`ATTACHMENT_MAX_BYTES`), at most 10 per Reply (`ATTACHMENTS_KEPT`), are `put` in the **private** bucket at `reply-attachments/<reply id>/<attachment id>` with their content type (the key never holds the file name). Every attachment, kept or not, gets a `reply_attachments` row (file name, content type, size, `object_key` null when not kept).

### Attachments

The Reply view lists `attachments: [{id, file_name, content_type, size, stored, url}]`. A kept one's `url` is `storage.link("private", key, expires_in=300)`: a signed `GET` that works for 5 minutes (`LINK_SECONDS`; S3 presigned in staging and production, `/api/dev/files/...` with the fake). Only holders of Handle Replies get the view, so only they get links. The web app opens each link in a new tab, never as an inline image: the Content Security Policy allows images from the app itself only (`security/headers.json`), and widening it for the bucket would need an ADR. Nothing from an attachment goes to any AI or a Vendor, and file names are never logged.

### Data

`reply_attachments` (same migration): `id`, `reply_id`, `position`, `object_key` (null: listed only), `file_name`, `content_type`, `size`.

`replies` (migration `0025`, expand): `id`, `provider_message_id` (unique), `received_at`, `sent_at`, `from_address`, `subject`, `text`, `text_truncated`, `message_id`, `in_reply_to`, the four verdicts, `match`, `household_id` (null when Unmatched), `attached_by` and `attached_at` (for #292), `state` (`unread`, `read`, `resolved`, `not_a_reply`), `resolved_by`, `resolved_at`, `auto_reply` and `auto_reply_email_id` (for #290). Sender, subject and text are personal data and may hold health details: read only through Handle Replies, never logged, never sent to any AI or Vendor.

### Endpoints

| Route | Needs | Answers |
| :-- | :-- | :-- |
| `GET /api/replies?state=&match=` | Handle Replies | `{"replies": [{id, received_at, from, subject, match, state, household: {name, side, inviter} \| null}], "counts": {all, unread, resolved, matched, unmatched}}`, Unread first then newest; `state` one of the states, `match` `matched` or `unmatched` (else `422`). Not a reply is left out unless asked for by state |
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

`reply filed` (`reply`, `match`, `household`, `count`, `stored` and `listed` attachments), `reply refiled` (`reply`, `outcome`), `reply dropped` (`outcome=virus`, `count`), `reply opened` (`reply`, `state`), `reply state changed` (`reply`, `state`, `by`). Never the sender, subject, text or a file name ([logging-and-alarms](logging-and-alarms.md)).

## Tests

- `api/tests/test_triage_inbox.py`: matching (the Known Seed Guest's email → matched; shared by two Households → `unmatched_several`; unknown and a Proposed Household's Contact → `unmatched_none`), refiling, reading marks Read, resolve and unresolve, filters, counts and order, summary, refusals (Inviter without Handle Replies `403`, signed out `401`), a Coordinator and a granted Inviter see the name but no id, 100 KB cut, HTML-only mail, no sender, the seed, and a log-scrub test that the sender, subject and text never reach a log line.
- `api/tests/test_reply_attachments.py`: a JPEG and a PDF kept and served, an oversize image and a `.docx` listed only, at most 10 kept, links expire after 5 minutes (the fake storage's clock moved on), no link without Handle Replies, refiling stores nothing twice, file names never logged.
- `api/tests/test_inbound_mail.py`: the job and `SesInbound` with a recorded SES receipt event (`tests/fixtures/ses_receipt_event.json`) and moto S3: matched Reply, retry, virus FAIL, attachments, staging allow-list, logs.
- `api/tests/test_reply_to.py`: Reply-To per Stream and account, the Dev Outbox header.
- `infra/modules/inbound_mail/tests/`: bucket, key, permission, role grants, rule set and MX.
- `web/src/Triage.test.tsx`: the list, filters, refusal, the Reply view with and without Open Household, resolve and Mark Unread, the cut note, attachments.
- `web/e2e/triage.e2e.ts`: an Admin opens, resolves and re-opens a seeded Unmatched Reply, opens a matched Reply's Household, and opens a Reply's photo while a `.docx` is named only.

## Known issues

- Erasure (a Deletion Request, #213) and the Wind-down coverage test don't exist yet: when they land, they must remove `replies` and `reply_attachments` rows and the `reply-attachments/` objects of the Household. Unmatched Replies have no Household, so Wind-down (ADR-016) deletes all of them.

- Nothing is received until the bootstrap has been re-applied after the stack's deploy (above). Reply-To is set as soon as the stack is deployed, so a reply sent in between bounces.
- Staging's mail goes From `<stream>@<domain>` (shared with production): a mail app that ignores Reply-To and answers the From address reaches production, where it is filed as an ordinary (Unmatched) Reply.
- A message whose job fails all three tries is not filed later by itself: invoke the ops function with the same event, or ask the sender to send it again (RUNBOOK).
