# ADR-007: Off-Link WhatsApp Replies & Lightweight Triage Inbox

- **Status:** Decided (amended 2026-12-14: links only auto-sent on an unambiguous match)
- **Context:** Many relatives—especially older family members—will reply directly to the bulk WhatsApp number with free-text RSVPs or arrival times instead of using their link. One phone number can be a Contact for several Households, and new numbers appear.
- **Decision:** Wire the Meta Cloud API inbound webhook to a two-part handler:
  1. **Auto-Reply:** If the sender is a Contact of **exactly one** Household, send one reply (at most once per 24h) with that Household Link and a Coordinator's number. If they match **several or no** Households, send only the Coordinator's number, so no link ever reaches the wrong family.
  2. **Triage Inbox:** Store inbound messages (text and media pointers) with `unread` / `resolved` status. Unambiguous senders are matched to their Household; others are **Unmatched** until an Admin attaches them. Admins and Coordinators click through to the Household to log the RSVP or travel details.
