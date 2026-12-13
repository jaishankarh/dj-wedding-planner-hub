# ADR-010: One Generic Card QR, Gated by a WhatsApp One-Time Code

- **Status:** Decided
- **Context:** Printed cards are identical and handed out by many people, so a per-Household QR code is impractical. Guests holding a card still need a way into their own RSVP. Phone numbers are widely known within the family, so a number alone proves nothing.
- **Decision:** Every card carries the **same Card QR**, leading to a phone-number entry. A number matching a known Contact receives a **One-Time Code** by WhatsApp (Meta authentication template). Only after entering it does the visitor get Household Link access; a Contact of several Households then chooses among only their own. Unknown numbers are refused, and anyone unable to receive a code is shown a Coordinator's number.
- **Considered Options:** Unique QR per Household (rejected: cards are generic and handed out ad hoc); phone number alone (rejected: anyone who knows a relative's number could read and change that Household's RSVP, rooms and tickets).
- **Consequences:** Each code is a paid WhatsApp authentication message — cheap at a few hundred guests, but the bulk number must be live before cards go out.
