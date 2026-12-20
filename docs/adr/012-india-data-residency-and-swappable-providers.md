# ADR-012: India Data Residency & Swappable Providers

- **Status:** Decided (2026-12-16; providers below as chosen in ADR-013; amended 2026-12-17, session 4: Google Cloud Translation for fixed text; no Telegram bot; amended 2026-12-20 by ADR-029: a Gmail account may be the Sending Account)
- **Context:** The app holds every Guest's Contacts, RSVPs, travel and stay details, and ID Proofs (Aadhaar or passport copies). The families want this data kept in India. Several of the cheapest providers cannot do that: Neon has no India region (nearest is Singapore), and Cloudflare R2 can only be *hinted* to APAC, with no India jurisdiction. Messaging platforms such as WhatsApp (Meta) store messages wherever they choose, and no India option exists at any price. Providers and their free tiers also change often, so no provider should be hard to replace.
- **Decision:**
  1. **India first.** Everything that *can* be kept in India *is* kept in India, even at some extra cost:
     - **API:** AWS Lambda, Mumbai (`ap-south-1`).
     - **Database:** PostgreSQL in an India region: Supabase, Mumbai (ADR-013).
     - **Private files** (ID Proofs, tickets, vouchers, invoices): a private Amazon S3 bucket in Mumbai, not R2.
     - **Email** (Bulk sending, One-Time Codes, inbound replies): Amazon SES in Mumbai (`ap-south-1`), which supports both sending and receiving there.
     - **Logs and error reports:** kept in an India region, or scrubbed of names, phone numbers and email addresses before leaving it.
  2. **Accepted exceptions**, where no India option exists: **WhatsApp**, **Signal** and **Telegram** (all Personal mode only: the sender's own app sends the message and the app stores nothing there), **Google place search** (ADR-015: place names and typed addresses only), and **Google Cloud Translation** for fixed text only (labels, message templates, Ceremony names; never Guest names or answers), and a **Gmail account** when the Super Admin chooses it as the Sending Account (ADR-029: send only, what the email carries). Only the minimum needed to deliver a message (a Contact, the message and its Ceremony Assets) passes through them. The system of record stays in India.
  3. **Swappable providers.** Every external service sits behind a small provider-neutral interface, chosen by configuration:
     - one **sender per Channel** (Email; no Telegram bot, decided in session 4), with a matching **inbound receiver** where the Channel supports replies;
     - a **One-Time Code sender** (email);
     - **object storage** (private and public buckets);
     - **place search** (ADR-015);
     - **Headcount estimator** (ADR-018: Bedrock India first; de-identified aggregates only);
     - **error reporting**.
     Domain code never imports a provider's SDK. Stored records carry a generic `provider` and `provider_message_id`, so history survives a provider change.
- **Considered Options:**
  - *Neon + Cloud Run in Singapore:* cheapest, with a free database. Rejected: the families want the data in India.
  - *Everything strictly in India, WhatsApp included:* impossible for messaging apps. (WhatsApp Bulk was later dropped anyway, ADR-011.)
  - *Resend for email:* simpler API, but US-hosted. Rejected for SES Mumbai under rule 1.
- **Consequences:** Neon and R2 are no longer the default for personal data. An AWS account is needed for SES, so the rest of the stack goes there too (ADR-013). Swapping a provider means writing one adapter, not touching domain code.
