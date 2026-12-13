# ADR-002: Dual-Channel WhatsApp & Media Delivery

- **Status:** Decided
- **Context:** Close family should receive invites from a personal WhatsApp number, while bulk invites should be automated. Ceremony assets include PDFs and 30–60s videos.
- **Decision:**
  - **Bulk Automated:** Meta WhatsApp Cloud API Direct on a dedicated SIM/number (zero platform markup). Upload pipeline normalizes videos via `ffmpeg` to stay under Meta's 16 MB H.264 limit.
  - **Personal Number:** Android native Share Sheet / `wa.me` deep links for one-tap manual sending.
  - **Multi-Ceremony Delivery:** Default to 1 WhatsApp message (hero media + ceremony list + Magic Link), with a per-household override to send individual ceremony PDFs/videos directly in chat for non-tech-savvy relatives.
