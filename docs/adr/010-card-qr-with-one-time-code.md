# ADR-010: One Generic Card QR, Gated by a One-Time Code

- **Status:** Decided (amended 2026-12-16: code sent by email or WhatsApp)
- **Context:** Printed cards are identical and handed out by many people, so a per-Household QR code is impractical. Guests holding a card still need a way into their own RSVP. Phone numbers and email addresses are widely known within the family, so knowing one proves nothing.
- **Decision:** Every card carries the **same Card QR**, leading to a phone-number or email entry. A value matching a known Contact receives a **One-Time Code** on that Contact's Channel: by email from day one, by WhatsApp (Meta authentication template) once WhatsApp Bulk is live. Only after entering it does the visitor get Household Link access; a Contact of several Households then chooses among only their own. Unknown numbers and addresses are refused, and anyone unable to receive a code is shown a Coordinator's number.
- **Considered Options:** Unique QR per Household (rejected: cards are generic and handed out ad hoc); phone number alone (rejected: anyone who knows a relative's number could read and change that Household's RSVP, rooms and tickets).
- **Consequences:** Email codes work before Meta approval, so cards need not wait for WhatsApp. Each WhatsApp code is a paid authentication message, cheap at a few hundred guests.
