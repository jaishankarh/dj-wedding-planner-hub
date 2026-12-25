# Invitation Dispatch

**What it does:** records every sending of a Household's Invitation (the Dispatch log), works out each Household's Invitation status, and lets staff send one personally from their own mail app.

Spec 4.4 (issue #25), ticket #214. Decisions: [ADR-011](../../adr/011-channel-agnostic-dispatch-email-first.md), [ADR-029](../../adr/029-email-sending-account-domain-or-gmail.md), [ADR-030](../../adr/030-magic-links-are-hash-links.md). Links come from [magic-links.md](magic-links.md), wording from [translations.md](translations.md), Ceremonies from [invitations.md](invitations.md).

## How it works

### Data (migration `0044`, phase `expand`, no downgrade)

- `invitation_dispatches`: Household, `guest_id` (migration `0055`: the Guest whose Guest Link it carried; null for a Household Link), `channel`, `mode` (`personal`, `bulk`), sender, Contact id, `language`, `message_version`, `send_run_id`, `client_id` (unique), `sending_account`, `email_stream`, `provider`, `provider_message_id`, `status`, `status_at`, `created_at`, `seq`.
- `dispatch_ceremonies` (Ceremony id and listed `position`) and `dispatch_assets` (asset id, `attached` or `linked`).
- `dispatch_status_events`: `status`, `at`, `source` (`tap`, `sender`, `provider`), `provider_event_id` (unique), `detail_code`.

It **never** holds message text, the Household Link or its token, or a Contact value.

### Statuses

| | Dispatch statuses |
| :-- | :-- |
| Personal | `opened` (logged on tap), `not_sent` |
| Bulk | `queued`, `handed_over`, `failed`, `delivered`, `bounced`, `complained` (forward-only in that order); `cancelled` (only from `queued`, final) |

**Invitation status** is derived, never stored: the latest Dispatch that isn't `not_sent`, `failed` or `cancelled`: `queued` is Queued, `opened` and `handed_over` Sent, `delivered` Delivered, `bounced` and `complained` Bounced (shown as **Bounced or complained · send personally**); none is Not sent. A Household is Bounced when its newest bounce or complaint stands: no counted Dispatch after it avoided one, and no other address the Household still has had its latest Dispatch avoid one. So one Guest's bounce doesn't hide another's Invitation, while an earlier Dispatch with no Contact (Hand Delivery, Post/Courier, a share with no number), or to an address since removed or replaced, never hides a bounce. Otherwise the newest Dispatch that stands gives the status (a Bulk Dispatch is as old as its run). Bulk statuses after `handed_over` come from SES events ([sending account](sending-account.md#delivery-events-192)).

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
- `record` takes only a live, accepted Household (`households.NotFound`), a Contact of that Household fitting the Channel and Ceremonies it is invited to (`Refused("invalid_ceremonies")`; a Personal record for a Household invited to none is `no_invitations`). It is idempotent on `client_id`; the same id for another Household or sender is `Refused("client_id_used")`. `record_on` joins the caller's transaction, so a Bulk Run can write the Dispatch and the queued email together.
- Bulk needs `channel="email"`, a Contact, a `sending_account` (`wedding_domain`, `gmail`) and starts `queued` or `handed_over`.
- `record_status` is for Bulk only. It returns `False` for a repeated `provider_event_id`. An older status is kept as history and doesn't move the current one. Pass `moves=False` for an event that only records (a transient bounce, a delay). `detail_code` is a short code, never provider free text.
- Importing the module registers Spec 3.1's reach provider: Households with a counted Dispatch listing the Ceremony.
- No method logs; the route layer logs ids and codes.

### The message (`invitation_message.py`)

`compose_message(conn, household_id, language, sender_name, link)` builds the Invitation Message from the `message.invitation.*` Catalogue keys: greeting with the Household name, one line per Ceremony the Invitation resolver gives the Household (*Date to be announced* when there is none), the link and the sender's name. A [Bulk Run](sending-account.md#bulk-runs-spec-45-191) also passes `card_address` (the Hero Asset: the first invited Ceremony's Shared-by-default asset), added as a link. No Guest names, needs or answers. `message_version` is a hash of the English wording. With `guest_id` it writes the **personal** message (`greeting_guest`, `link_guest`): that Guest's name, only their Ceremonies, their Guest Link, and no other Guest.

### Endpoints (`dispatch_routes.py`)

| Route | Needs | |
| :-- | :-- | :-- |
| `GET /api/households/{id}/invitation/compose?language=&guest_id=` | Send to Circle | preview; no link is made, the text holds `{household_link}` |
| `POST /api/households/{id}/invitation/compose` | Send to Circle | the message with a link (`sendable_link`), contacts, `link_replaced`, `last_dispatch`, `test_mode` |
| `POST /api/households/{id}/dispatches` | Send to Circle | record a Personal send: `201`, or `200` for a repeated `client_id` |
| `GET /api/households/{id}/dispatches` | Send to Circle | Invitation status and history |
| `POST /api/dispatches/{id}/not-sent` | Send to Circle or Manage Invitations | the sender, or a Manage Invitations holder |

`409`: `no_invitations`, `not_reachable` (no email Contact), `minor_no_guest_link`, `client_id_used`, `link_exists`. `422` names fields by code.

### Sending one Guest their Guest Link (spec #383, #386)

Both compose routes and the record route take an optional `guest_id` (a query parameter on the GET, a body field on the POSTs).

- The message is the personal variant, the link that Guest's (`sendable_link(household, guest_id)`), and `link_live` and `last_dispatch` are about them alone. A preview still makes no link.
- `contacts` holds only the Contacts that Guest owns: email addresses, and phones with a messaging app (`{id, kind: "phone", value, apps, link_number}`; `link_number` is null outside production).
- A Guest not of the Household is `404`; a minor `409 minor_no_guest_link`; not invited `409 no_invitations`; no Contact of their own `409 not_reachable`.
- `record_on` with `guest_id` and `mode="personal"` also requires an adult, that Guest's own Contact (`422 contact_id`, also for Telegram, so the history can name it) and only that Guest's Ceremonies. Idempotency on `client_id` comes first, so a retry answers the same Dispatch.
- `GET /api/households/{id}/dispatches` also answers `guests`: the adults who can be sent their own link (invited, with a Contact of their own). The screen draws its buttons from it.

`GET /api/households` and `GET /api/circle` add `invitation_status` to each row for a holder of Send to Circle and take `invitation_status=` (`not_sent`, `queued`, `sent`, `delivered`, `bounced`). Without the Permission the filter is `403`.

**The link.** Only a link's hash is stored, so each message needs a new one and it replaces the link in earlier messages. That is why the preview never issues one, and why the screen asks before writing when a link is already live. Whether a re-send should keep the old link working is an open question to the builder (#120); there is no way to recover an old token.

### Screens (`web/src/dispatch/`)

`InvitationSending` (status, **Send Invitation** sheet, a **Send to** button per Guest, Dispatch history) is on the Circle Household view and the Admin Household screen. For one Guest the sheet offers each app: `appLinks.ts` builds `wa.me/<digits>?text=` (no digits outside production) and `t.me/share/url?url=&text=`; Signal takes no text, so the message is copied, then shared (`navigator.share`) or, without a share sheet, `signal.me/#p/<number>` is opened. The whole-Household send is still Email only (#215). `mailto.ts` is the pure `mailtoLink(address, subject, body)` (RFC 6068, UTF-8, CRLF). `outbox.ts` writes the tap to `localStorage` (ids and codes only, tagged with the signed-in person) before the request, sends it with `keepalive`, and retries on the next screen load or `online` with the same `client_id`; "I didn't send it" queues behind an unrecorded tap. If a flush has already recorded and dropped the tap, it is queued again: the API answers the same Dispatch for the same `client_id` (even if the Invitation has since ended), and that one is marked. A refusal ends the entry (`refused`), and `onDelivered` tells an open sheet how each tap ended. Switching language previews again and keeps the same link.

Outside production `mailto_address` is `null` unless the email allow-list allows it ([staging-safety.md](staging-safety.md)).

## Permissions and access checks

**Send to Circle** (`send_to_circle`, Household-scoped, default Inviter and Admin). Outside reach, or a Household not accepted, is `404`; no Permission `403`; signed out `401`. The five routes are in `STAFF_CATALOGUE` (`api/tests/cross_household.py`). Log fields: `channel`, `mode`, `dispatch_status`, with ids.

## Tests

- `api/tests/test_dispatch_contract.py`: the module, including a Bulk Dispatch with duplicate and out-of-order events as Spec 4.5 will record them.
- `api/tests/test_dispatch_api.py`: composing, recording, history, filters, access, the log scrub, the reach provider.
- `api/tests/test_member_send_api.py` and `web/e2e/member-send.e2e.ts`: sending one Guest their link (own Contacts only, minors, reach, the warning, the log scrub). Screenshots: `member-send-warning`, `member-send`, `member-send-household`.
- `web/src/dispatch/*.test.ts(x)`, `web/e2e/invitation.e2e.ts` (network cut, recorded once, taken back). Screenshots: `send-invitation-warning`, `send-invitation`, `dispatch-history`, `my-circle`.
- Seed (`seed_dispatches.py`): Personal Dispatches, one marked Not sent; the other Households were never sent.

## Known issues

- A Household invited another way (WhatsApp, say), or already emailed its Household Link, gets nothing further that would replace a link unless **send again** is chosen ([Bulk Runs](sending-account.md)); a new second Household address waits for that too.
- An `invitation_bulk` email queued by the previous release to an address an invited adult owns is **Cancelled** at hand-over (it would now carry their Guest Link). The next Bulk Run sends it.
- Adding, for a second Guest, an address another Guest of the Household owns is refused (`already_linked`): it doesn't become the Household's own by itself (#387). Until then edit the Contact and set **Whose is it?** to **The Household's**.
- **Fixed before release (#385):** a Hand Delivery, or a delivery to an address since removed, hid a newer bounce from the Invitation status.
- **Fixed (#214):** "I didn't send it" after the tap had been flushed or refused looped for ever and left the Dispatch counted as sent; a cancelled Bulk email was called "Already sent by"; and `record` accepted any existing Ceremony id.
- A tap flushed only after its Ceremony's Invitation has ended is refused and not logged.
- A Personal send can't be confirmed: the log records the tap.
- WhatsApp and Telegram get the message, with its Guest Link, in the address that opens them, so their servers see it: that is how Personal mode on those apps works (ADR-011).
- Making a message stops the earlier link working even if the message is never sent.
- A tap queued offline is sent only when the same person opens the app again on that phone.
- The Dispatch tables still need to register an eraser when retention erasure (#213) is built.
