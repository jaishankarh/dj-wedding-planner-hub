# Triage Inbox

**What it does:** files the free-text emails relatives send back to the wedding (a **Reply**) and shows them to staff holding **Handle Replies** in the **Triage Inbox**, matched to exactly one accepted Household by the sender's email Contact, or **Unmatched**. Staff read a Reply, record what it says on the Household (Spec 4.3), and mark it Resolved. Spec 5.3 (#30); this page covers the thin slice, ticket #287. ADR-007 (matching, never send a link to the wrong family), ADR-012 (provider interface), ADR-021 (logs), ADR-029 (the Triage Inbox works only with the Wedding domain as the Sending Account).

Still to come in Spec 5.3: receiving on the wedding domain through SES in Mumbai and the `triage-inbound` job (#289), the Auto-Reply (#290), attaching and moving Unmatched Replies and the Household's Replies section (#292), attachments (#293).

## How it works

```mermaid
flowchart LR
  A[Raw email] -->|dev: POST /api/dev/inbound| F[FakeInbound]
  A -.->|"#289: SES receipt rule, S3"| S[SES adapter]
  F --> T["Triage.file()"]
  S -.-> T
  T -->|contact lookup| H[(households, contacts)]
  T --> R[(replies)]
  R --> I["/api/replies (Handle Replies)"]
```

| Module | What |
| :-- | :-- |
| `providers/__init__.py` | `InboundMail.fetch(provider_message_id) -> ReceivedEmail(provider_message_id, raw, verdicts)`; verdicts `spam`, `virus`, `spf`, `dkim`, `dmarc`, each `pass`, `fail` or `gray` |
| `providers/fake.py` | `FakeInbound`: `receive(raw, verdicts=None, message_id=None)` stores `inbound/<hash>.eml` and `.json` under `FAKE_PROVIDER_DIR`; `fetch` reads them back |
| `providers/inbound_not_set_up.py` | `NotSetUpInbound`, built for `INBOUND_PROVIDER=aws` until #289: every `fetch` raises `ProviderError` |
| `triage.py` | The Triage module, the only writer of `replies`: `file`, `list`, `read`, `resolve`, `unresolve`, `summary` |
| `triage_routes.py` | The `/api/replies` routes |
| `dev_routes.py` | `POST /api/dev/inbound` and the **Receive an email** form on the Dev Outbox page |
| `seed_replies.py` | Three seeded Replies (matched Unread, Unmatched Unread, matched Resolved) |
| `web/src/Triage.tsx` | The Triage Inbox (`/triage`) and a Reply (`/triage/<id>`) |

### Filing

`Triage.file(received)`:

1. Idempotent on the provider message id: a message already filed returns `{"reply_id": <the same>, "filed": false}` and changes nothing.
2. A `virus: fail` verdict drops the message (`reply dropped`, a count only); nothing is stored.
3. Parses the MIME with Python's `email` package: From (normalised with `normalise_email`; an address that can't be normalised becomes empty), Subject, Date (`sent_at`), Message-ID, In-Reply-To, and the text part, or the HTML part converted to text (tags, `script` and `style` dropped). Text over 100 KB (`TEXT_MAX_BYTES`, in UTF-8 bytes) is cut and `text_truncated` set; the screen says so.
4. Matches the From address through Spec 2.1's contact lookup (`Households.lookup("email", …)`, accepted Households only): exactly one → `matched` with its `household_id`; several → `unmatched_several`; none (or no address) → `unmatched_none`. A later Contact change never re-files an old Reply.
5. Stores the Reply as `unread`.

### Data

`replies` (migration `0020`, expand): `id`, `provider_message_id` (unique), `received_at`, `sent_at`, `from_address`, `subject`, `text`, `text_truncated`, `message_id`, `in_reply_to`, the four verdicts, `match`, `household_id` (null when Unmatched), `attached_by` and `attached_at` (for #292), `state` (`unread`, `read`, `resolved`, `not_a_reply`), `resolved_by`, `resolved_at`, `auto_reply` and `auto_reply_email_id` (for #290). Sender, subject and text are personal data and may hold health details: read only through Handle Replies, never logged, never sent to any AI or Vendor.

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

`reply filed` (`reply`, `match`, `household`, `count`), `reply refiled` (`reply`, `outcome`), `reply dropped` (`outcome=virus`, `count`), `reply opened` (`reply`, `state`), `reply state changed` (`reply`, `state`, `by`). Never the sender, subject, text or a file name ([logging-and-alarms](logging-and-alarms.md)).

## Tests

- `api/tests/test_triage_inbox.py`: matching (the Known Seed Guest's email → matched; shared by two Households → `unmatched_several`; unknown and a Proposed Household's Contact → `unmatched_none`), refiling, reading marks Read, resolve and unresolve, filters, counts and order, summary, refusals (Inviter without Handle Replies `403`, signed out `401`), a Coordinator and a granted Inviter see the name but no id, 100 KB cut, HTML-only mail, no sender, the seed, and a log-scrub test that the sender, subject and text never reach a log line.
- `web/src/Triage.test.tsx`: the list, filters, refusal, the Reply view with and without Open Household, resolve and Mark Unread, the cut note.
- `web/e2e/triage.e2e.ts`: an Admin opens, resolves and re-opens a seeded Unmatched Reply, and opens a matched Reply's Household.

## Known issues

- Nothing is received in staging or production until #289 (SES receiving, the S3 bucket, the `triage-inbound` job); `INBOUND_PROVIDER=aws` builds `NotSetUpInbound` until then.
