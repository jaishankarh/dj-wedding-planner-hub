# Invitation Dispatch

**What it does:** records every sending of a Household's Invitation (the Dispatch log), works out each Household's Invitation status, and lets staff send one personally from their own mail app, WhatsApp, Signal or Telegram.

Spec 4.4 (issue #25), tickets #214 (the log and Email), #215 (WhatsApp, Signal, Telegram), #216 (Ceremony Assets), #217 (Send Runs), #218 (Sending progress) and #219 (wording). Decisions: [ADR-011](../../adr/011-channel-agnostic-dispatch-email-first.md), [ADR-029](../../adr/029-email-sending-account-domain-or-gmail.md), [ADR-030](../../adr/030-magic-links-are-hash-links.md). Links come from [magic-links.md](magic-links.md), wording from [translations.md](translations.md), Ceremonies from [invitations.md](invitations.md).

## How it works

### Data (migration `0044`, phase `expand`, no downgrade)

- `invitation_dispatches`: Household, `guest_id` (migration `0062`: the Guest whose Guest Link it carried; null for a Household Link), `channel`, `mode` (`personal`, `bulk`), sender, Contact id, `language`, `message_version`, `send_run_id`, `client_id` (unique), `sending_account`, `email_stream`, `provider`, `provider_message_id`, `status`, `status_at`, `created_at`, `seq`.
- `dispatch_ceremonies` (Ceremony id and listed `position`) and `dispatch_assets` (asset id, `attached` or `linked`).
- `dispatch_status_events`: `status`, `at`, `source` (`tap`, `sender`, `provider`), `provider_event_id` (unique), `detail_code`.

It **never** holds message text, the Household Link or its token, or a Contact value.

### Statuses

| | Dispatch statuses |
| :-- | :-- |
| Personal | `opened` (logged on tap), `not_sent` |
| Bulk | `queued`, `handed_over`, `failed`, `delivered`, `bounced`, `complained` (forward-only in that order); `cancelled` (only from `queued`, final) |

**Invitation status** is derived, never stored: the latest Dispatch that isn't `not_sent`, `failed` or `cancelled`: `queued` is Queued, `opened` and `handed_over` Sent, `delivered` Delivered, `bounced` and `complained` Bounced (shown as **Bounced or complained · send personally**); none is Not sent. **Some sent** (`some_sent`) replaces any of these but Bounced while someone is left to reach ([Left to reach](#left-to-reach)) and something has left: while every counted Dispatch is still `queued` it stays **Queued** (the row is still `unreached`, so Send Runs and `to_send` keep it). A Household is Bounced when its newest bounce or complaint stands: no counted Dispatch after it avoided one, and no other address the Household still has had its latest Dispatch avoid one. So one Guest's bounce doesn't hide another's Invitation, while an earlier Dispatch with no Contact (Hand Delivery, Post/Courier, a share with no number), or to an address since removed or replaced, never hides a bounce. Otherwise the newest Dispatch that stands gives the status (a Bulk Dispatch is as old as its run). Bulk statuses after `handed_over` come from SES events ([sending account](sending-account.md#delivery-events-192)).

### Left to reach

The builder's decision (2026-12-26): nobody is sent a second Invitation unless a person chooses to send again. `dispatch.left_to_reach(conn, households, household_id)` answers, only for a Household whose counted Dispatches all carry a `guest_id` (Guest Links alone), one `Target` for each message still to go: each invited adult not yet sent theirs who has a usable Contact of their own, then the usable unowned Contacts (the Household Link). Usable is an email that isn't bouncing, complained or unsubscribed, or a phone with a messaging app. What a Contact carries, and what a bounce state is, are defined once, in `contact_rules.py` (Python and SQL forms), which the send sheet, Send Runs, Dispatch checks, Bulk Runs, the Auto-Reply and the Household warnings use; Personal sends don't ask the bounce state. A Contact any counted Dispatch used is never offered again. Any counted Household Link Dispatch (`guest_id` null) means none are left. Minors, uninvited and removed Guests are not counted. Bulk Runs ask the same function which addresses to write to after Guest Links alone, with `bouncing=True` so a bouncing one is listed rather than dropped ([Bulk Runs](sending-account.md#bulk-runs-spec-45-191)). `left_to_reach_many` is the rule itself, for any number of Households in the same number of queries (`left_to_reach` is it for one; Bulk Runs load all their Households at once), and `part_sent` answers it for every live Household; `status_query` takes that list, so status, filters, counts and runs agree. The query's `unreached` column is true for them, also when the status shows Bounced, and the list filter `to_send` (My Circle) is `not_sent` or `unreached`.

Compose, without `guest_id` or `again`, answers such a Household with one target: `guest`, only the unreached Contacts and `remaining`; `target` picks another (`409 already_reached`), and `after` (the sheet's own taps, their `client_id`s comma-separated) keeps a sheet that has sent, once or more, able to change language or card; a send it didn't make still counts. People come before the family address, because a Household Link does the whole Household. `again: true` is the deliberate send to all of them (the sheet's **Send again to the whole Household instead**, and every run that resends).

### The Dispatch module (`dispatch.py`)

The only writer and reader of these tables. Spec 4.5 writes through it.

```python
log = Dispatches(engine, clock)
log.record(**dispatch) -> Recorded(id, created)
log.record_on(conn, *, household_id, channel, mode, sender_id, language, message_version, client_id,
              contact_id=None, ceremonies=(), assets=(), send_run_id=None, sending_account=None,
              email_stream=None, provider=None, provider_message_id=None, status=None,
              bulk_run_id=None, email_id=None, guest_id=None) -> Recorded
log.record_status(dispatch_id, status, *, at, source="provider", provider_event_id=None,
                  detail_code=None, provider=None, provider_message_id=None, moves=True) -> bool
log.record_status_on(conn, ...)        # the same, in the caller's transaction
log.mark_not_sent(dispatch_id, *, by, manages=False)
log.household_of(dispatch_id)
log.history(household_id)              # newest first, with status events
log.invitation_status(household_id)    # {"status", "mode"}
Dispatches.status_query(reach)         # (sql, params): household_id, status, mode
```

- `guest_id` must be a live Guest of the Household (`Refused("invalid_guest")`); `history` answers it as `guest: {id, name}` while the Guest is still that Household's, and `null` once they have moved (a split).
- `record` takes only a live, accepted Household (`households.NotFound`), a Contact of that Household fitting the Channel and Ceremonies it is invited to. A Signal or Telegram send may name no Contact (the sender picks the chat), but only if the Household has a phone ticked for that app (`Refused("invalid_channel")`). Ceremonies it isn't invited to are `Refused("invalid_ceremonies")` (a Personal record for a Household invited to none is `no_invitations`). A Personal record with `guest_id` also needs an adult, that Guest's own Contact (always named, on every Channel) and only their Ceremonies. It is idempotent on `client_id`; the same id for another Household or sender is `Refused("client_id_used")`. `record_on` joins the caller's transaction, so a Bulk Run can write the Dispatch and the queued email together.
- Bulk needs `channel="email"`, a Contact, a `sending_account` (`wedding_domain`, `gmail`) and starts `queued` or `handed_over`.
- `record_status` is for Bulk only. It returns `False` for a repeated `provider_event_id`. An older status is kept as history and doesn't move the current one. Pass `moves=False` for an event that only records (a transient bounce, a delay). `detail_code` is a short code, never provider free text.
- Importing the module registers Spec 3.1's reach provider: Households with a counted Dispatch listing the Ceremony.
- No method logs; the route layer logs ids and codes.

### The message (`invitation_message.py`)

`compose_message(conn, household_id, language, sender_name, link, cards=(), guest_id=None)` builds the Invitation Message from the `message.invitation.*` Catalogue keys: greeting with the Household name, one line per Ceremony the Invitation resolver gives the Household (*Date to be announced* when there is none), the link and the sender's name, plus a link to each card ([Ceremony Assets](#ceremony-assets-216)), for Personal sends and [Bulk Runs](sending-account.md#bulk-runs-spec-45-191) alike. No Guest names, needs or answers. `message_version` is the version of the wording (below). With `guest_id` it writes the **personal** message: that Guest's name, only their Ceremonies, their Guest Link and no other Guest.

### Wording and versions (`invitation_wording.py`, #219; migration `0059`, expand)

Staff with Manage Invitations edit five lines: `subject` (no placeholders), `greeting` (`{household_name}`), `intro` (`{ceremonies}`), `link` (`{link}`) and `signoff` (`{sender_name}`). Each must hold exactly its placeholder and has a length limit (100, 150, 300, 300, 150). The Ceremony lines and the card line stay in the Catalogue. One Guest's own message uses the staff wording for `subject`, `intro` and `signoff`, and the Catalogue's `greeting_guest` and `link_guest`, which staff don't edit.

- A line left at its default is read from the Catalogue (`message.invitation.<line>`, with its translations and corrections). A changed one is [staff-written text](translations.md#translatable-text-fixed-text-staff-write-170) `invitation_message.<fixed id>.<line>`, translated after the save commits; put back to the default it is retired again.
- `invitation_wording_versions` (`number`, `version`, `wording` = the changed lines' English, `saved_by`, `saved_at`): one row per change; saving the same wording adds none. `version` is a hash of the number and the wording. Before the first change the version is a hash of the Catalogue's wording (`default_version()`).
- A Guest's message records its own `version`: a hash of every English line it uses (`invitation_wording.version(conn, personal=True)`), so it changes with a saved change to a shared line or a Catalogue change to any of its lines. It has no row in `invitation_wording_versions`.
- The composer reads the version and the line keys once (`invitation_wording.in_use`), holding a shared advisory lock to the end of its transaction, so a save waits and `message_version` always names the text used.
- A Personal Dispatch records the version its message was composed with. A Bulk Run's queued email is composed when it is sent, so the Dispatch's version is updated then.
- A Translation Correction made before the English changed is still served (Spec 4.2); the preview names those lines.

| Route (`invitation_wording_routes.py`) | Needs | |
| :-- | :-- | :-- |
| `GET /api/invitation-message` | Manage Invitations | version, lines, Households in reach invited to a Ceremony |
| `PUT /api/invitation-message` `{wording}` | Manage Invitations | all five lines; `422` codes `empty`, `too_long`, `one_line`, `stray_brace`, `missing_placeholder`, `unknown_placeholder` |
| `GET /api/households/{id}/invitation-message/preview?language=` | Manage Invitations (Household-scoped) | `404` outside reach, `409 no_invitations`; the text holds `{household_link}`, no link is made; card lines as a real send (`invitation_cards`) |

The screen is `/invitation-message` (`web/src/invitation-message/`). Logs: `invitation wording saved` and `invitation previewed` carry `message_version` and ids only.

**Length.** The limits keep the longest message, translations half as long again, under 4096 characters (Telegram's limit, the smallest of the Channels), with a card link for every Ceremony, and its encoded `mailto:`, `wa.me` and `t.me` links under 32,000 (`test_invitation_wording.py`). A Translation Correction has no length limit of its own.

### Endpoints (`dispatch_routes.py`)

| Route | Needs | |
| :-- | :-- | :-- |
| `GET /api/households/{id}/invitation/compose?language=&guest_id=` | Send to Circle | preview; no link is made, the text holds `{household_link}` |
| `POST /api/households/{id}/invitation/compose` | Send to Circle | the message with a link (`sendable_link`), contacts, `preferred`, `link_replaced`, `last_dispatch`, `test_mode`, `guest`, `remaining`; body `language?`, `guest_id?`, `target?`, `again?`, `after?` ([Left to reach](#left-to-reach)) |
| `POST /api/households/{id}/dispatches` | Send to Circle | record a Personal send: `201`, or `200` for a repeated `client_id` |
| `PUT /api/households/{id}/invitation/cards` | Send to Circle | the "each Ceremony's card separately" switch ([Ceremony Assets](#ceremony-assets-216)) |
| `GET /api/households/{id}/dispatches` | Send to Circle | Invitation status and history |
| `POST /api/dispatches/{id}/not-sent` | Send to Circle or Manage Invitations | the sender, or a Manage Invitations holder |

The wording, Sending progress and Send Run routes are in their own sections.

`409`: `no_invitations`, `not_reachable` (no email Contact and no phone ticked for WhatsApp, Signal or Telegram), `minor_no_guest_link`, `client_id_used`, `link_exists`. `422` names fields by code.

### Sending one Guest their Guest Link (spec #383, #386)

Both compose routes and the record route take an optional `guest_id` (a query parameter on the GET, a body field on the POSTs).

- The message is the personal variant, the link that Guest's (`sendable_link(household, guest_id)`), and `link_live` is about their link alone; `last_dispatch` is the latest counted Dispatch of their own link or of the Household Link (#25 story 20), never another Guest's. A preview still makes no link.
- `contacts` holds only the Contacts that Guest owns (email addresses, and phones with a messaging app), in the same shape as the Household's; `preferred` is worked out over them.
- Wording and cards follow the Household's rules ([message](#the-message-invitation_messagepy), [Ceremony Assets](#ceremony-assets-216)), cut to the Guest's Ceremonies.
- A Guest not of the Household is `404`; a minor `409 minor_no_guest_link`; not invited `409 no_invitations`; no Contact of their own `409 not_reachable`.
- `record_on` with `guest_id` and `mode="personal"` also requires an adult, that Guest's own Contact (`422 contact_id`, also for Telegram and Signal, so the history can name it) and only that Guest's Ceremonies. Idempotency on `client_id` comes first, so a retry answers the same Dispatch.
- `GET /api/households/{id}/dispatches` also answers `guests`: the adults who can be sent their own link (invited, with a Contact of their own). The screen draws its buttons from it.

`GET /api/households` and `GET /api/circle` add `invitation_status` to each row for a holder of Send to Circle and take `invitation_status=` (`not_sent`, `queued`, `sent`, `delivered`, `bounced`). Without the Permission the filter is `403`.

**Channels.** Both composes give `contacts` (emails, then phones ticked for an app: `id`, `kind`, `value`, `apps`, `mailto_address`, `link_number`) and `preferred` (`channel`, `contact_id`): the Household's Preferred Channel with its first Contact, else the first of Email, WhatsApp, Signal, Telegram that can be used. `mailto_address` and `link_number` are what may go into a link; `link_number` is `null` outside production.

**The link.** Only a link's hash is stored, so each message needs a new one and it replaces the link in earlier messages. That is why the preview never issues one, and why the screen asks before writing when a link is already live. Whether a re-send should keep the old link working is an open question to the builder (#120); there is no way to recover an old token.

### Sending progress (`sending_progress.py`, #218)

| Route | Needs | |
| :-- | :-- | :-- |
| `GET /api/sending-progress` | Manage Invitations | `{total, proposers: [{proposer, …}]}`: a count per Invitation status plus `households`; `proposer` is `null` for Households with none |
| `GET /api/sending-progress/households?status=&proposer_id=&limit=&offset=` | Manage Invitations | `{households, total}`: id, name, Proposer and Invitation status, by name. `proposer_id` is a User id or `none`; `limit` 1 to 200 (default 50); a bad value is `422` |

Both take the reach of **Manage Invitations** and join `Dispatches.status_query` (the counts in one grouped query), so a count equals the list it opens and Bulk statuses count with no extra code. The list is its own, not the Households list, so it needs neither Manage Households nor Send to Circle and can never disagree with the count. Nothing is logged beyond the request line.

### Screens (`web/src/dispatch/`)

`web/src/SendingProgress.tsx` has `/sending-progress` (the counts) and `/sending-progress/households` (the Households behind one; the filters are in the address; with **Start a Send Run for these** for holders of Send to Circle). The Households list filters by any Invitation status. `InvitationSending` (status, **Send Invitation** sheet `SendSheet`, a **Send to** button per adult Guest opening the same sheet with `guest`, Dispatch history) is on the Circle Household view and the Admin Household screen. `mailto.ts` is the pure `mailtoLink(address, subject, body)` (RFC 6068, UTF-8, CRLF). `outbox.ts` writes the tap to `localStorage` (ids and codes only, tagged with the signed-in person) before the request, sends it with `keepalive`, and retries on the next screen load or `online` with the same `client_id`; "I didn't send it" queues behind an unrecorded tap. If a flush has already recorded and dropped the tap, it is queued again: the API answers the same Dispatch for the same `client_id` (even if the Invitation has since ended), and that one is marked. A refusal ends the entry (`refused`), and `onDelivered` tells an open sheet how each tap ended. Switching language previews again and keeps the same link.

`SendVia` is the reusable part of the sheet (Channel, Contact, message preview, cards, one tap into the app), used for the Household and for one Guest; Send Runs use it through `SendSheet`. `ownContact` (one Guest) always shows and records the chosen Contact, also on Telegram and the Signal share sheet. Its props are the composed `contacts`, `preferred`, `subject`, `text`, `bareText` (without card links), `cards`, `missingCards`, `link`, `language` and `testMode`, plus `children` (shown above the message) and `onSend(channel, contactId, assets)`, called on the tap before the app or share sheet opens. `assets` is `[{id, how}]`. `onSend` may return a function that takes the record back (used when a share fails). Key it by Household.

`SendSheet` keeps the send it recorded while the language, card switch, Channel or number change. A tap that would send the same thing (Channel, Contact, language, wording version, Ceremonies, assets) records nothing more; a tap with changed content is a new Dispatch.

### Send Runs (`send_runs.py`, #217)

Table `send_runs` (migration `0060`, expand): `owner_id`, `source` (`invitation`), `filter` (`channel`, `include_sent`, `status`, `proposer_id`), `items` (ordered Household ids, snapshotted at start), `skipped`, `position` (index of the current item, written on each change), `started_at`, `paused_at`, `finished_at`. A partial unique index allows one open run per sender. Ids and codes only.

| Route (all Send to Circle) | |
| :-- | :-- |
| `GET /api/send-runs/current` | the open run's state, or `{"run": null}` |
| `POST /api/send-runs` | `{channel?, include_sent?, status?, proposer_id?}`; `201`, `409 run_open` / `nothing_to_send`, `422` by field |
| `POST /api/send-runs/{id}/skip` | `{household_id}`: naming it makes a double tap skip one (only a skip that skipped something is logged) |
| `POST /api/send-runs/{id}/pause`, `resume`, `finish` | `409 run_finished` afterwards |

The state is `run` (`number`, `total`, `sent`, `skipped`, `paused`, `finished`, `filter`), `item` (the next Household, its suggested `channel`, the `target` to open for and a `key` that changes when who is left does), and the `skipped`, `unreachable` (`not_reachable` or `no_invitations`) and `just_sent` (`by`, `at`) lists. It is worked out on every read, joined to the caller's reach at that moment:

- out of reach or removed: gone from the run;
- in a run that doesn't resend (`include_sent` false), a Household with someone [left to reach](#left-to-reach) is still to send, whatever this run or anyone else has sent; one done otherwise than by a send since it started (a Contact removed) leaves the run;
- a counted Dispatch carrying this run: `sent`;
- a counted Dispatch by anyone since `started_at`: `just_sent`, not counted in `total`;
- otherwise `item` is the first in snapshot order that can be messaged and isn't skipped.

`status` runs over exactly one Invitation status (`include_sent` follows from it: false for `not_sent` and `some_sent`). The default run takes `to_send`. A `channel` run takes Households preferring it, and those whose preference can't be used but who can be reached on it; unreachable ones stay, for the end list. A Dispatch names its run with `send_run_id`, accepted only for the sender's own run listing that Household (`422` otherwise), also after it is finished, so an offline tap still lands. Starting over a run with nothing left finishes it.

**Item source (for Spec 5.4's Notice Run).** `SendRuns` takes an `ItemSource`: `kind` (stored in `source`), `snapshot(conn, reach, filter)` giving ids, `read(conn, reach, run)` giving an `Item` (`pending`, `sent`, `sent_elsewhere`, `unmessageable`) for each still in reach, and `describe(conn, filter)`. `InvitationItems` is the Invitation one. On the web, `dispatch/SendRunWalker.tsx` takes a `RunSource` (read, act, the card for one item, the end-list rows); `SendRun.tsx` (`/send-run`) is the Invitation source and start form.

**The walker** shows `SendSheet` (the Invitation sheet) for the item. It moves on when the sender comes back (window focus or visibility) or taps **Next**, after the tap's record has been answered. A send taken back by the sheet (a failed share) is waited for, and the run read again. A run that answers `{"run": null}` or `409 run_finished` was finished elsewhere, and the walker says so. A Household with a live link is never composed without **Write the message**, so **Skip** can't break a link.

### Deep links (`chatLinks.ts`, pure)

| Channel | What a tap does | Contact on the Dispatch |
| :-- | :-- | :-- |
| Email | `mailto:` link | the chosen address |
| WhatsApp | `https://wa.me/<E.164 digits>?text=` in a new window (`wa.me/?text=` with no number) | the chosen number |
| Telegram | `https://t.me/share/url?url=<Household Link>&text=<message>` | none |
| Signal, phone or tablet with a share sheet | copy, then `navigator.share({text})` | none |
| Signal, elsewhere | copy, then `https://signal.me/#p/+<number>` (nothing opens with no number) | the chosen number |

"A phone" is decided from the user agent, because computer browsers have `navigator.share` too. The copy and the opening both start inside the tap, or the browser blocks them.

For one Guest (`ownContact`), `url` is their Guest Link and the chosen number is recorded on every Channel, including Telegram and the Signal share sheet. The window opens with `noopener,noreferrer`.

Outside production `mailto_address` is `null` unless the email allow-list allows it, and `link_number` is always `null` ([staging-safety.md](staging-safety.md)).

## Ceremony Assets (#216)

- **Choice.** Nothing about which asset is stored by this spec: `invitation_message.invitation_cards(conn, household_id, language, address_of)` reads `ceremony_assets.hero_asset` (Spec 3.2's Shared-by-default asset: the language, else any-language, else English) for the first invited Ceremony, or for every invited one when the Household has `send_each_ceremony_asset` (migration `0061`, expand; `households.set_send_each_ceremony_asset` writes the history). It returns the cards and the names of Ceremonies with none. Bulk Runs use it too.
- **Message.** `compose_message(..., cards=)` adds one line per card (`message.invitation.card`, or `ceremony_card` with the Ceremony's name) and also returns `text_without_cards`.
- **API.** Compose adds `assets` (`id`, `ceremony_id`, `ceremony`, `content_type`, `address`, `file_name`), `text_without_cards`, `missing_cards` and `send_each_ceremony_asset`. `PUT /api/households/{id}/invitation/cards` `{send_each_ceremony_asset}` (Send to Circle) sets the switch. A Dispatch's tap takes `assets: [{id, how}]`, `how` `attached` or `linked`; an asset must belong to a Ceremony the Household is invited to (`422`, `assets: invalid_assets`).
- **Attach or link** (`SendVia.tsx`, `useCardFiles.ts`), so every screen that uses `SendVia` gets it. A phone with `navigator.canShare` for the files, on any Channel but email, shares the files with the text without links, and copies that text. The files are fetched from their public addresses (same origin, so the CSP's `connect-src 'self'` allows it) before the tap, because a share only opens during one. Anything else links: a computer, email, a phone that can't share files, a failed fetch, or "Send a link to the card instead".
- **Recording a share.** The attached send is written to the outbox on the tap, before `navigator.share` is called (nothing is awaited between the tap and the share, which needs the user activation). A sheet closed by the sender (`AbortError`) stays recorded, with **I didn't send it**. Any other failure marks that Dispatch Not sent (`didNotSend`) and offers the links.
- **Test note.** Outside production the "number is left out" note shows on the share path too.
- **Logs** hold ids only; an asset address is never logged.

## Permissions and access checks

**Send to Circle** (`send_to_circle`, Household-scoped, default Inviter and Admin). Outside reach, or a Household not accepted, is `404`; no Permission `403`; signed out `401`. The compose (`GET` and `POST`), record, history, not-sent and card switch routes, the three wording routes, the two Sending progress routes and the six Send Run routes are all in `STAFF_CATALOGUE` (`api/tests/cross_household.py`). Sending progress needs **Manage Invitations** (an Inviter or Coordinator gets `403`), and counts and lists only its reach. Log fields: `channel`, `mode`, `dispatch_status`, with ids.

## Tests

- `api/tests/test_dispatch_contract.py`: the module, including a Bulk Dispatch with duplicate and out-of-order events as Spec 4.5 records them.
- `api/tests/test_dispatch_api.py`: composing, recording, history, filters, access, the log scrub, the reach provider.
- `api/tests/test_invitation_cards.py`: which card goes, the switch, what a Dispatch records, access, logs.
- `api/tests/test_invitation_wording.py` and `web/src/invitation-message/InvitationMessageSettings.test.tsx`: editing, placeholders, versions, preview, reach, length, logs. Screenshots `invitation-message`, `invitation-message-preview`.
- `api/tests/test_send_runs.py`: filters, walking, what drops out, access, the log scrub. `web/src/SendRun.test.tsx`, `web/e2e/send-run.e2e.ts`; screenshots `send-run-start`, `send-run-item`, `send-run-end`.
- `api/tests/test_sending_progress.py`: counts against lists, Bulk statuses, reach, access, filters, the log scrub. `web/src/SendingProgress.test.tsx`, `web/e2e/sending-progress.e2e.ts`; screenshots `sending-progress`, `sending-progress-households`, `households-sent`.
- `api/tests/test_migrations.py`: the new migrations. `web/src/Households.test.tsx`: the Invitation status filter and Send Run link.
- `web/src/dispatch/` (`InvitationSending`, `SendVia`, `chatLinks`, `mailto`, `outbox` tests) and `web/e2e/invitation.e2e.ts` (network cut, recorded once, taken back; WhatsApp, Telegram and Signal with `window.open`, `navigator.share` and the clipboard stubbed). Screenshots: `send-invitation-warning`, `send-invitation` (Email), `send-invitation-whatsapp`, `send-invitation-signal`, `send-invitation-telegram`, `send-invitation-unreachable`, `dispatch-history`, `my-circle`.
- `api/tests/test_member_send_api.py` and `web/e2e/member-send.e2e.ts`: sending one Guest their link (own Contacts only, minors, reach, the warning, the log scrub). Screenshots: `member-send-warning`, `member-send`, `member-send-household`.
- Seed (`seed_dispatches.py`): Personal Dispatches, one marked Not sent; the other Households were never sent.

## Known issues

- A Household sent its Household Link, by any Channel or mode, gets nothing more in Bulk unless **send again** is chosen ([Bulk Runs](sending-account.md)); a new second Household address waits for that too. The one exception is an invited adult's own email added after that send, which gets their Guest Link (#385).
- An `invitation_bulk` email queued by the previous release to an address an invited adult owns is **Cancelled** at hand-over (it would now carry their Guest Link). The next Bulk Run sends it.
- Adding, for a second Guest, an address another Guest of the Household owns is refused (`already_linked`): it doesn't become the Household's own by itself (#387). Until then edit the Contact and set **Whose is it?** to **The Household's**.
- **Fixed before release (#385):** a Hand Delivery, or a delivery to an address since removed, hid a newer bounce from the Invitation status.
- **Fixed (#214):** "I didn't send it" after the tap had been flushed or refused looped for ever and left the Dispatch counted as sent; a cancelled Bulk email was called "Already sent by"; and `record` accepted any existing Ceremony id.
- A tap flushed only after its Ceremony's Invitation has ended is refused and not logged.
- A Personal send can't be confirmed: the log records the tap.
- Status lists work out who is left for every Household sent only Guest Links, on each read, in a fixed number of queries: fine at one wedding's size.
- **Fixed before release:** a Household whose only Bulk emails were still waiting in the queue read **Some sent**, hiding that nothing had left.
- **Fixed before release:** in a Send Run, the send sheet started again (Channel and language forgotten) when the sender's Permissions loaded after it.
- **Fixed before release:** a double tap on **Show more** on Sending progress added the same page twice; a page is now added only where it starts.
- **Fixed before release (#25 story 20):** **Send to** a Guest gave no **Already sent** warning after the Household Link had gone.
- **Fixed before release:** after a second tap in one sheet (email, then WhatsApp), changing language or card said **That has been sent since**: only the latest tap was set aside.
- **Fixed before release:** who is left was read one Household at a time, several queries each, on every list read, run read and Bulk preview.
- A send queued offline is recorded as tapped, even if someone else reached that person meanwhile.
- **Fixed before release:** one Guest's link sent marked the whole Household Sent, so the rest were left out of Send Runs. A closed share sheet or a blocked window still counts until the sender says "I didn't send it".
- Signal takes no pre-filled text, so the message is copied and pasted. Some Signal versions drop shared text; **Copy the message** covers it.
- Telegram's share link needs a `url`, so the Household Link or Guest Link shows twice (once on its own, once in the message), and the sender picks the chat.
- WhatsApp and Telegram links carry the message, its Household Link or Guest Link included, to their web servers (`wa.me`, `t.me`): part of the Personal-mode exception (ADR-012).
- Making a message stops the earlier link working even if the message is never sent.
- The walker can't tell that the sender actually pressed Send; coming back to the app is what moves it on. A tap made offline keeps the run on that Household until it is recorded.
- A tap queued offline is sent only when the same person opens the app again on that phone.
- A shared send is recorded on the tap, so a sheet closed without sending counts until the sender says "I didn't send it".
- Whether the chat app keeps the message sent with a file is up to that app; hence the copy.
- A run item revisited when its Household already has a live link (after **I didn't send it**, say) asks **Write the message** first. This is deliberate: a new link would break the earlier one.
- **Fixed before release (#25 review):** the wording preview left out the card lines; a share was recorded only when the sheet closed; changing the card switch or language forgot the send; a run finished elsewhere said it couldn't be reached; a repeated or unknown skip was logged; and a save while a message was composed could leave its version naming other words.
- The Dispatch tables still need to register an eraser when retention erasure (#213) is built.
