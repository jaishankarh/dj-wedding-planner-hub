# ADR-007: Off-Link Replies & Lightweight Triage Inbox

- **Status:** Decided (amended 2026-12-14: links only auto-sent on an unambiguous match; amended 2026-12-16: covers email replies; amended 2026-12-17: email only, since WhatsApp is Personal-only)
- **Context:** Many relatives—especially older family members—will reply directly to a Bulk email invitation with free-text RSVPs or arrival times instead of using their link. One phone number or email address can be a Contact for several Households, and unknown senders appear.
- **Decision:** Route inbound email replies (an Amazon SES receipt rule in Mumbai stores the message in S3 and triggers a Lambda, ADR-013) to a two-part handler. Replies to Personal-mode messages reach the sender's own app and are logged by hand:
  1. **Auto-Reply:** If the sender is a Contact of **exactly one** Household, send one reply on the same Channel (at most once per 24h) with that Household Link and a Coordinator's number. If they match **several or no** Households, send only the Coordinator's number, so no link ever reaches the wrong family.
  2. **Triage Inbox:** Store inbound messages (text and media pointers) with `unread` / `resolved` status. Unambiguous senders are matched to their Household; others are **Unmatched** until an Admin attaches them. Admins and Coordinators click through to the Household to log the RSVP or travel details.
