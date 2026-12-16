# ADR-011: Channel-Agnostic Invitation Dispatch, Email First

- **Status:** Decided (supersedes ADR-002; amended 2026-12-16: Telegram added as a Personal-only Channel)
- **Context:** Waiting for Meta WhatsApp Business approval was blocking every outbound message. Families also reach people in different ways: WhatsApp, email, Signal, a card by hand, or post/courier abroad. WhatsApp should be one Channel among several, not the backbone.
- **Decision:**
  - **Channels:** `Email`, `WhatsApp`, `Signal`, `Telegram`, `Hand Delivery`, `Post/Courier`. Every Invitation Dispatch records its Channel, mode, sender, the Ceremony Assets sent and status. Nothing is sent to a Proposed Household on any Channel.
  - **Contacts are any way to reach a Household:** a phone number (WhatsApp/Signal/Telegram), an email address, or a postal address. Proposals merge when they share a phone number or an email address.
  - **Personal mode (everyone's default):** opens the sender's own app (`mailto:`, `wa.me`, Signal share/deep link, Telegram share link) pre-filled with the message and Household Link. Logged on tap; delivery not confirmable.
  - **Bulk mode (Bulk Send Permission only):** **Email first**, from a shared wedding address through a transactional email provider (e.g. Resend or Amazon SES), with delivery/bounce status. **WhatsApp Bulk** via the Meta Cloud API is added when approval lands (videos normalized via `ffmpeg` under Meta's 16 MB limit). Signal has no business API, so Signal is personal-only. **Telegram** is personal-only too: a Telegram bot cannot message anyone who has not first started it, so it cannot deliver a first Invitation. A bot can be added later behind the same per-Channel sender (ADR-012).
  - **Hand Delivery:** a deliverer (default: the Household's proposer) and `To deliver → Delivered`. Printed cards are only a stock count.
  - **Post/Courier:** postal address, carrier, tracking number, and `Dispatched → Delivered` (or `Returned`).
  - **Preferred Channel:** each Household may name the Channel it is best reached on; the default suggestion when sending.
  - **Message shape** is the same on every digital Channel: one message with hero asset, the Household's own Ceremonies and Household Link; per-Household override to attach individual Ceremony assets.
- **Consequences:** Invitations, RSVPs and Card QR access can all go live on email alone. WhatsApp Bulk becomes an add-on slice instead of a blocker.
- **Considered Options:** WhatsApp-only with a personal/bulk split (ADR-002), rejected because Meta approval gates the whole launch and some guests are better reached by email, post or Telegram.
