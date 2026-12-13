# ADR-007: Off-Link WhatsApp Replies & Lightweight Triage Inbox

- **Status:** Decided
- **Context:** Many relatives—especially older family members—will reply directly to the WhatsApp API invite with free-text RSVPs or arrival times instead of clicking the Magic Link. Ignoring inbound webhook messages risks losing RSVPs and frustrating guests.
- **Decision:** Wire the Meta Cloud API inbound webhook to a two-part handler:
  1. **Auto-Reply Fallback:** Match the sender's phone number to their Household and send a single concise auto-reply (rate-limited to once per 24h window to avoid loops) containing their Magic Link and a human Coordinator's phone number.
  2. **Lightweight Triage Inbox:** Store inbound messages (text and media pointers) in an `inbound_messages` table linked to the Household with `unread` / `resolved` status. Admins and Coordinators can read replies in an Inbox tab and click directly into that Household's record to log their RSVP or travel details.
