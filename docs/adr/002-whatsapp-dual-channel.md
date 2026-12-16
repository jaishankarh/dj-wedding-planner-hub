# ADR-002: Dual-Channel WhatsApp & Media Delivery

- **Status:** Superseded by [ADR-011](011-channel-agnostic-dispatch-email-first.md) (2026-12-16): WhatsApp is now one Channel among several, and email goes first.
- **Context:** Most invitations should come from someone the family knows. Only a few agreed people should send from the shared number. Ceremony assets include PDFs and 30–60s videos. Printed cards are identical and hand-delivered.
- **Decision:**
  - **Personal (default):** Every Inviter/Admin sends their own accepted Households' Invitations via the Android Share Sheet / `wa.me` deep links. The tap is logged as an Invitation Dispatch; delivery cannot be confirmed.
  - **Bulk:** Meta WhatsApp Cloud API Direct on a dedicated number, usable only by people holding the **Bulk Send** Permission. Videos are normalized via `ffmpeg` under Meta's 16 MB H.264 limit.
  - **Nothing is sent to a Proposed Household**, on any channel.
  - **Multi-Ceremony Delivery:** Default to 1 message (hero media + the Household's own Ceremonies + Household Link), with a per-Household override to send individual Ceremony assets for non-tech-savvy relatives.
  - **Physical:** Cards are a stock count, not tracked individually. Each Household has a **Physical Delivery** (deliverer, defaulting to its proposer; `To deliver → Delivered`). RSVPs from cards come via the Card QR (ADR-010).
