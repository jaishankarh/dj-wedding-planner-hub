# Build Plan

Build in thin vertical slices, each usable end to end, in the order the domain depends on itself. Terms follow [GLOSSARY.md](GLOSSARY.md); decisions follow the [ADRs](adr/).

**Email first.** WhatsApp is one Channel among several (ADR-011), so nothing waits on Meta approval: invitations, RSVPs, the Card QR and reply triage all go live on email, and WhatsApp Bulk is added as its own slice later.

## Do this first (lead time)

- **Buy or pick a wedding domain and set up a sending address** (SPF, DKIM, DMARC) with a transactional email provider such as Resend or Amazon SES. Without it, bulk email lands in spam.
- **Apply for Meta WhatsApp Business verification in parallel.** It is no longer on the critical path, but it takes days to weeks.
- **Work backwards from the date invitations must go out:** Slices 0–5 must be done by then. Slices 6–10 can follow during the RSVP period.

## Slices

| # | Slice | Scope | Depends on | ADRs |
| :-- | :-- | :-- | :-- | :-- |
| 0 | **Skeleton** | FastAPI + Postgres migrations, React + Vite app, deploy to Cloud Run + Neon, R2 bucket, email provider wired up, staff login by email One-Time Code | — | 001 |
| 1 | **People & Permissions** | Users, Roles, individually granted Permissions (incl. Bulk Send per Channel), Super Admin settings (Invitation Quotas, Household Size Cap) | 0 | 001, 009 |
| 2 | **Planning** | Contacts (phone, email, postal address), Households, Preferred Channel, Guests, Sides, Proposed Households, merge by phone or email, Admin acceptance queue, Quota counting; bulk import with proposer and status columns | 1 | 006, 009 |
| 3 | **Ceremonies & Invitations** | Ceremonies, Ceremony Assets (R2), Household and Individual Invitations, Exclusions | 2 | 004 |
| 4 | **Links, RSVP & Email** ← *first slice the family can use* | Household Link, Guest Link, RSVP (attendance, Travel/Stay Need, Stay Window), self-added Guests within Size Cap; Invitation Dispatch log; Personal mode for Email, WhatsApp, Signal and Telegram (`mailto:`, `wa.me`, Signal and Telegram share); **Bulk Email** with delivery/bounce status | 3 | 004, 011 |
| 5 | **Cards & Replies** | Hand Delivery and Post/Courier tracking; Card QR with email One-Time Code; email Triage Inbox + Auto-Reply | 4 | 007, 010, 011 |
| 6 | **Bookings** | Required Nights and Legs, Lodging Allocations, Travel Groups, ticket/voucher uploads, Booking Gap Report, Itineraries | 4 | 004 |
| 7 | **Costs** | Expenses, Split Strategy, Payer and Advances, Bearing Side, Settlement, cost Permissions | 6 | 004, 008 |
| 8 | **Coordinator app** | Capacitor Android build, Ops Events, Offline Action Queue, Ops Conflicts | 6 | 003 |
| 9 | **ID Proofs** | Private uploads, viewing rights, post-wedding purge | 4 | 005 |
| 10 | **WhatsApp Bulk** *(when Meta approves)* | Bulk WhatsApp sending with `ffmpeg` video normalization, WhatsApp One-Time Codes for the Card QR, WhatsApp replies into the Triage Inbox | 5 + Meta approval | 007, 010, 011 |

## How to run each slice

Give a slice to an agent as a spec: *"Implement Slice N per docs/GLOSSARY.md and the listed ADRs."* Test it end to end before starting the next. When a slice forces a new term or decision, update the glossary or add an ADR in the same change.

## Open questions

Settle each before the slice that needs it.

| Question | Needed by | Suggested answer |
| :-- | :-- | :-- |
| Which email provider and sending domain? | Slice 0 | Resend (simple API + inbound) or Amazon SES (cheapest at volume), on a wedding domain |
| Staff login: email One-Time Code only, or also phone? | Slice 0 | Email code now; add WhatsApp code in Slice 10 |
| Can every Coordinator see ID Proofs, or only those granted it? | Slice 9 | Make it a Permission, like costs |
| What do Inviters see after Acceptance: their Households' RSVPs and bookings, or nothing beyond sending? | Slice 4 | RSVP status of their own Households only |
| Catering headcount: per Ceremony from RSVPs? What cutoff date ends "unanswered"? | Slice 4 | Per Ceremony; Super Admin sets the cutoff |
| Expenses covering no Guests (decor, venue): Bearing Side always set by hand, or a default ratio? | Slice 7 | Set by hand, with a 50/50 default |
