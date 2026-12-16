# Build Plan

Build in thin vertical slices, each usable end to end, in the order the domain depends on itself. Terms follow [GLOSSARY.md](GLOSSARY.md); decisions follow the [ADRs](adr/).

## Do this first (lead time)

- **Apply for Meta WhatsApp Business verification and template approval now.** It can take days to weeks, and Bulk Send, Auto-Reply and the Card QR One-Time Code all depend on it.
- **Work backwards from the date invitations must go out:** Slices 0–5 must be done by then; Slices 6–9 can follow during the RSVP period.

## Slices

| # | Slice | Scope | Depends on | ADRs |
| :-- | :-- | :-- | :-- | :-- |
| 0 | **Skeleton** | FastAPI + Postgres migrations, React + Vite app, deploy to Cloud Run + Neon, R2 bucket, staff login | — | 001 |
| 1 | **People & Permissions** | Users, Roles, individually granted Permissions, Super Admin settings (Invitation Quotas, Household Size Cap) | 0 | 001, 009 |
| 2 | **Planning** | Contacts, Households, Guests, Sides, Proposed Households, merge by phone, Admin acceptance queue, Quota counting; bulk import with proposer and status columns | 1 | 006, 009 |
| 3 | **Ceremonies & Invitations** | Ceremonies, Ceremony Assets (R2), Household and Individual Invitations, Exclusions | 2 | 002, 004 |
| 4 | **Links & RSVP** ← *first slice the family can use* | Household Link, Guest Link, RSVP (attendance, Travel/Stay Need, Stay Window), self-added Guests within Size Cap; Personal sending via `wa.me` with Invitation Dispatch log | 3 | 002, 004 |
| 5 | **Reach** | Physical Delivery tracking; Bulk WhatsApp; Card QR + One-Time Code; Triage Inbox + Auto-Reply | 4 + Meta approval | 002, 007, 010 |
| 6 | **Bookings** | Required Nights and Legs, Lodging Allocations, Travel Groups, ticket/voucher uploads, Booking Gap Report, Itineraries | 4 | 004 |
| 7 | **Costs** | Expenses, Split Strategy, Payer and Advances, Bearing Side, Settlement, cost Permissions | 6 | 004, 008 |
| 8 | **Coordinator app** | Capacitor Android build, Ops Events, Offline Action Queue, Ops Conflicts | 6 | 003 |
| 9 | **ID Proofs** | Private uploads, viewing rights, post-wedding purge | 4 | 005 |

## How to run each slice

Give a slice to an agent as a spec: *"Implement Slice N per docs/GLOSSARY.md and the listed ADRs."* Test it end to end before starting the next. When a slice forces a new term or decision, update the glossary or add an ADR in the same change.

## Open questions

Settle each before the slice that needs it.

| Question | Needed by | Suggested answer |
| :-- | :-- | :-- |
| How do Admins, Inviters and Coordinators log in? | Slice 0 | One-time code to their own phone (WhatsApp or SMS) |
| Can every Coordinator see ID Proofs, or only those granted it? | Slice 9 | Make it a Permission, like costs |
| What do Inviters see after Acceptance: their Households' RSVPs and bookings, or nothing beyond sending? | Slice 4 | RSVP status of their own Households only |
| Catering headcount: per Ceremony from RSVPs? What cutoff date ends "unanswered"? | Slice 4 | Per Ceremony; Super Admin sets the cutoff |
| Expenses covering no Guests (decor, venue): Bearing Side always set by hand, or a default ratio? | Slice 7 | Set by hand, with a 50/50 default |
