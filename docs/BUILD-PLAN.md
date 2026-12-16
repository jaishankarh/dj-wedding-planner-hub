# Build Plan

Build in thin vertical slices, each usable end to end, in the order the domain depends on itself. Terms follow [GLOSSARY.md](GLOSSARY.md); decisions follow the [ADRs](adr/).

**Email first, WhatsApp personal.** WhatsApp is one Channel among several and is sent only in Personal mode (ADR-011), so nothing waits on Meta: invitations, RSVPs, the Card QR and reply triage all run on email, and WhatsApp messages are filled in by the app and sent by a person.

## Do this first (lead time)

- **Register a wedding domain on Route 53** (auto-renew, transfer lock) and set up `invites@`, `rsvp@` and `codes@` (SPF, DKIM, DMARC) on Amazon SES in Mumbai, and **request SES production access** (new accounts start in a sandbox that only sends to verified addresses). Without these, bulk email cannot go out or lands in spam.
- **Set up shared access (ADR-017):** a family mailbox as the account email for AWS, Supabase, Google Maps Platform and the domain; personal admin logins with two-factor for the builder and each Tech Deputy (one from each Side); AWS Budgets alerts at $25 and $50.
- **Work backwards from the first Ceremony (C).** The Ceremony dates are not fixed yet, so the timeline is kept as offsets from C (see below). Ceremony dates and every offset are Admin settings.

## Timeline (relative to the first Ceremony, C)

The Indian Railways booking window opens 60 days before travel, so out-of-town Households need their Invitations before then.

| When | Milestone | Slices that must be done |
| :-- | :-- | :-- |
| C − 65 days | Invitations go out (Bulk Email and Personal sends begin; printed cards start to be handed out) | 0–4, plus the Card QR from Slice 5 |
| C − 58 days | Within a week of the first sends | Rest of Slice 5 (Hand Delivery and Post/Courier tracking, Triage Inbox, Auto-Reply) |
| C − 45 days | Admins start booking Host-arranged legs and rooms as RSVPs arrive | 6 (Bookings) |
| C − 21 days | RSVP Deadline (default for every Ceremony) | 6a (Cab Pooling), 6b (Planning Digest), 6c (Vendors & Headcounts) |
| C − 10 days | Costs, ID Proofs and field operations are ready | 7, 8, 9 |
| C − 7 days | Finalized Headcounts go to Vendors; change freeze starts (ADR-017) | — |

- **Independent security review before the invitation date (ADR-024):** Slices 0–5 reviewed against OWASP ASVS level 2 by someone (or an agent) that did not build them; every high finding fixed before C − 65.

## Slices

| # | Slice | Scope | Depends on | ADRs |
| :-- | :-- | :-- | :-- | :-- |
| 0 | **Skeleton** | FastAPI + Alembic migrations (forward-only, expand then contract), React + Vite app; staging and production stacks, staging on seed data only; GitHub Actions deploys via OIDC (main → staging, approved workflow → production); deploy API to Lambda (Mumbai) + Supabase (Mumbai); S3 private/public buckets + CloudFront; SES wired up; provider-neutral sender/storage interfaces; EventBridge Scheduler for recurring jobs; security baseline from ADR-024 (single access checks, hashed link tokens, KMS keys, least-privilege roles, CSP, CI vulnerability/secret scans and cross-Household access tests gating production); hourly DB backups (`ops/db-backup/`) with a restore drill by every Tech Deputy; secrets in SSM; central logging module (CloudWatch Mumbai, scrubbed, request IDs, `/client-errors`) and error alarms; staff login by email One-Time Code (30-day sessions, Admin sign-out) | — | 001, 012, 013, 017, 020, 021, 024 |
| 1 | **People & Permissions** | Users, Roles, individually granted Permissions (incl. Bulk Send, Approve Travel & Stay, Enter RSVPs with Super Admin–configured request rules; Super Admin holds all), Super Admin Override (read-only lock with history), Super Admin settings (Invitation Quotas, Household Size Cap) | 0 | 001, 009, 022 |
| 2 | **Planning** | Contacts (phone, email, postal address), Households, Preferred Channel, Guests, Sides, per-Guest Diet, Food Needs, Access Needs and birth date or age (derived Age Group), Health Notes (consent, View Health Notes, view log) (ADR-023), Proposed Households, merge by phone or email, Admin acceptance queue, Quota counting, Inviter Circles (own Household, accepted-under, Admin-added); bulk import with proposer and status columns | 1 | 006, 009, 023 |
| 3 | **Ceremonies & Invitations** | **Setup Panel** shell (Manage Setup Permission); Ceremonies with Ceremony Kinds and default cities (Marriage incl. pre-wedding rituals → Bengaluru, Reception & Party → Puducherry), optional date and venue (Date to be announced, ADR-019), Ceremony Assets and external links (album, stream) (public S3 bucket + CloudFront), Household and Individual Invitations, Exclusions | 2 | 004, 019 |
| 4 | **Links, RSVP & Email** ← *first slice the family can use* | Privacy Notice and Consent records (accepted before any answer; ID Proof, Health Note and guardian consents at point of use; ADR-024); Guest-facing translation layer (English, Kannada, Tamil, Hindi; Preferred Language per Household; staff screens English only); Household Link, Guest Link, RSVP (attendance, Travel Need per leg, Stay/Transfer Needs, Stay Window; Assistance Requests; entered-on-behalf by Enter RSVPs holders with a check banner), self-added Guests within Size Cap; Hot Periods (Admin on/off, Ceremony days by default); Invitation Dispatch log; Personal mode for Email, WhatsApp, Signal and Telegram (`mailto:`, WhatsApp click-to-chat / share sheet with the Ceremony Asset, Signal and Telegram share) with send runs; **Bulk Email** with delivery/bounce status | 3 | 004, 011, 022, 024 |
| 5 | **Cards & Replies** | Hand Delivery and Post/Courier tracking; Card QR with email One-Time Code; email Triage Inbox + Auto-Reply | 4 | 007, 010, 011 |
| 6 | **Bookings** | Setup Panel sections for Places (Google search, hand-dropped pins, Unpinned queue), Gateways, Hotels and Room Types, Travel Options, Vendors, Vehicle Types and per-city Availability; Required Nights, Legs (split at Gateways, Travel Need per leg) and Transfers from Approved Assistance Requests (approval queue for Approve Travel & Stay holders, Transfers Provided per Ceremony), Vehicle Types with seat limits and step-free flag, Room Types with ground-floor/lift flag, Lodging Allocations, Travel Groups, Passenger Details for Approved train/air legs, ticket/voucher uploads, Booking Gap Report, Itineraries | 4 | 004, 015, 022 |
| 6a | **Cab Pooling** | Auto-drafted Planned cab Travel Groups (distance/time limits, cheapest per seat), Admin split/merge/edit, Planned → Booked, safe re-drafting | 6 | 014 |
| 6c | **Vendors & Headcounts** | Vendors per Ceremony, Headcount Items, proposed Headcounts (Confirmed/Expected/Maximum by Diet, Food Need and Side; explained rules baseline + Bedrock India AI suggestion from de-identified aggregates), Admin revise and finalize with change log, RSVP Deadlines and Digest chasers | 4 | 004, 018 |
| 6b | **Planning Digest** | Scheduled checklist (default 6-hourly) to Digest Recipients by Email; Telegram bot delivery once connected | 6 | 004 |
| 7 | **Costs** | Expenses, Split Strategy, Payer and Advances, Bearing Side, Settlement, cost Permissions | 6 | 004, 008 |
| 8 | **Coordinator app** | Capacitor Android build, Ops Events, Offline Action Queue, Ops Conflicts | 6 | 003 |
| 9 | **ID Proofs & Wind-down** | ID Proof requests raised only by bookings that need them (Hotel *ID required at check-in*, ticket *ID needed*), masked Aadhaar by default, withdrawn when the booking goes; private uploads, View ID Proofs Permission scoped to hotels, watermarked viewing, logged downloads, per-hotel ID packs, access log, Super Admin ID purge (with Health Notes), Wind-down Stages (Live → Archived → Closed), final export, suggested-date reminders in the Digest | 4 | 005, 016 |

## How to run each slice

Give a slice to an agent as a spec: *"Implement Slice N per docs/GLOSSARY.md and the listed ADRs."* Test it end to end before starting the next. When a slice forces a new term or decision, update the glossary or add an ADR in the same change.

## Open questions

Settle each before the slice that needs it. Session 2 (issue #1) is recorded in ADR-012 to ADR-018 and session 3 (issue #2) in ADR-019 to ADR-024. Nothing below blocks Slices 0–5 except the domain name, Supabase Pro, the translation checkers and the Privacy Notice names, which each have a default. The rest are queued for grilling session 4 in [issue #3](https://github.com/jaishankarh/dj-wedding-planner-hub/issues/3), before Slice 6.

| Question | Needed by | Suggested answer |
| :-- | :-- | :-- |
| Supabase Pro (no pausing) from the Bulk send until 2 weeks after the last Ceremony, or stay on Free and rely on hourly backups + restore? | Slice 4 | Pro for that window (≈ $50–75 total) |
| **Updates to Guests after the RSVP** (session 3, Q3) | Slice 6 | The Guest Link Itinerary is the source of truth. A **Guest Notice** is raised for every change that affects a Guest (Ceremony Update, booking Booked, pickup time or Place changed; never a Planned cab). Email is sent automatically from `updates@`, batched to at most one a day per Household, at once within 48 h of travel. Households with no email go into a Personal-mode update run for Coordinators and Admins (Inviters only get Ceremony Updates, with no logistics). A downloadable `.ics` per Itinerary |
| **Room drafting** (Q9): auto-draft Lodging Allocations into Room Types, keeping families together? | Slice 6 | Yes, like Cab Pooling: Planned rooms drafted by Household, respecting sleeps; Admins edit and book |
| **Held rooms** (Q10): room blocks per Hotel and date, release deadlines, running out | Slice 6 | Rooms held per Room Type and night with a release date; the Digest warns before release and when held rooms run out |
| **Day-of operations** (Q11): Coordinator assignment, driver details to Guests, Coordinator day view | Slice 8 | Coordinators assigned to Places and Travel Groups; driver name and number added to the Booked cab and shown on the Itinerary |
| **Recording Expenses in practice** (Q12): who enters bills, GST invoices, repaying Advances, the Settlement when nearly everything is the Groom's Side | Slice 7 | Holders of record Expenses enter bills with the invoice in the private bucket; Advances repaid outside the app and marked repaid |
| **Coordinator app technology** (Q13): keep Capacitor (ADR-003) or switch to React Native | Slice 8 | Keep Capacitor: one codebase with the web app, and Coordinators need only a few screens |
| **Telegram bot** (Q16): for staff Digests and later One-Time Codes | After Slice 6b | Later; Email covers the Digest |
| Who checks the Kannada, Tamil and Hindi translations (one family member per language) | Slice 4 (before the invitation date) | Ask each Side; AI drafts first |
| How the families are named in the Privacy Notice | Slice 4 | A Super Admin setting, e.g. "the families of [Bride] and [Groom]" |
| Wedding domain name (registered on Route 53) | Slice 0 | A new name, not a subdomain of any business; the families choose |
| Ceremony dates (and so the calendar dates of the Timeline) | Slice 4 | Deferred: not known yet. Invitations may go out while Ceremonies are Date to be announced (ADR-019); the Timeline stays in offsets from C until dates are set |
| Google Maps terms on caching coordinates: keep place ID and refresh pins, or treat Admin-confirmed pins as the families' own data? (ADR-015) | Slice 6 | Check Google's current Service Specific Terms before building Places |
