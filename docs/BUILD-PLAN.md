# Build Plan

Build in thin vertical slices, each usable end to end, in the order the domain depends on itself. Terms follow [GLOSSARY.md](GLOSSARY.md); decisions follow the [ADRs](https://github.com/jaishankarh/dj-wedding-planner-hub/tree/main/docs/adr).

**Email first, WhatsApp personal.** WhatsApp is one Channel among several and is sent only in Personal mode (ADR-011), so nothing waits on Meta: invitations, RSVPs, the Card QR and reply triage all run on email, and WhatsApp messages are filled in by the app and sent by a person.

## Do this first (lead time)

- **Register a wedding domain on Route 53** (a `.com` with privacy protection, auto-renew, transfer lock; name chosen by the families) and set up `invites@`, `rsvp@`, `codes@` and `updates@` (SPF, DKIM, DMARC) on Amazon SES in Mumbai, and **request SES production access** (new accounts start in a sandbox that only sends to verified addresses). Without these, bulk email from the wedding domain cannot go out or lands in spam. Until they are ready, email can go from a Gmail account instead (ADR-029); the domain is still needed for the app's web addresses.
- **Set up shared access (ADR-017):** a family mailbox as the account email for AWS, Supabase, Google Maps Platform and the domain; personal admin logins with two-factor for the builder and each Tech Deputy (one from each Side); AWS Budgets alerts at $25 and $50.
- **Work backwards from the first Ceremony (C).** The Ceremony dates are not fixed yet, so the timeline is kept as offsets from C (see below). Ceremony dates are set only by the Super Admin (Schedule Change); every offset is an Admin setting.

## Timeline (relative to the first Ceremony, C)

The Indian Railways booking window opens 60 days before travel, so out-of-town Households need their Invitations before then.

| When | Milestone | Slices that must be done |
| :-- | :-- | :-- |
| C − 70 days | Planning Digest reminds the Super Admin to move production to Supabase Pro | — |
| C − 66 days | Production Supabase organisation on **Pro** (no pausing, ≈ $25/month) until 2 weeks after the last Ceremony, ≈ $75 in all; staging stays Free | — |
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
| 0 | **Skeleton** | FastAPI + Alembic migrations (forward-only, expand then contract), React + Vite app; staging and production stacks as OpenTofu code in `infra/` (bootstrap root for state bucket, KMS key and OIDC roles; encrypted state; plan on PRs) (ADR-027), staging on seed data only; GitHub Actions deploys via OIDC (main → staging; **Deploy branch to staging** with reset and reseed; **Deploy production** run only by the builder or a Tech Deputy, with rollback to a commit); cloud dev sessions (cached setup script, session-start Postgres + migrate + seed, fake providers, phone-sized Playwright screenshots, `.devcontainer`); deploy API to Lambda (Mumbai) + Supabase (Mumbai); S3 private/public buckets + CloudFront; SES wired up; provider-neutral sender/storage interfaces; EventBridge Scheduler for recurring jobs; security baseline from ADR-024 (single access checks, hashed link tokens, KMS keys, least-privilege roles, CSP, CI vulnerability/secret scans and cross-Household access tests gating production); hourly DB backups (`ops/db-backup/`) with a restore drill by every Tech Deputy; secrets in SSM; docs site (MkDocs Material → two strict builds, staff and full, published to private S3 + CloudFront at `docs.<domain>`; an edge function checks the 15-minute Docs Pass the app issues from the live Session; the Super Admin reads everything, other Roles the manuals until View Developer Docs exists in Slice 1) (ADR-026, 028); central logging module (CloudWatch Mumbai, scrubbed, request IDs, `/client-errors`) and error alarms; staff sign-in by email One-Time Code (Spec 0.4: `users` with the four Roles, server-side hashed 30-day Sessions, devices and sign-out-others, the Super Admin created from configuration, the invented Seed Wedding with staff in every Role, staging's email allow-list and TEST banner) | — | 001, 012, 013, 017, 020, 021, 024, 026, 027, 028 |
| 1 | **People & Permissions** | Permissions on the Users and Roles Spec 0.4 already created (Spec 1.1 adds **no Role column** and **extends the Seed Wedding**), the People screen with deactivation, individually granted Permissions (incl. Bulk Send, Approve Travel & Stay, Enter RSVPs with Super Admin–configured request rules; Super Admin holds all), Super Admin Override (read-only lock with history), Super Admin settings (Invitation Quotas, Household Size Cap) | 0 | 001, 009, 022 |
| 2 | **Planning** | Contacts (phone, email, postal address), Households, Preferred Channel, Guests, Sides, per-Guest Diet, Food Needs, Access Needs and birth date or age (derived Age Group), Health Notes (consent, View Health Notes, view log) (ADR-023), Proposed Households, merge by phone or email, Admin acceptance queue, Quota counting, Inviter Circles (own Household, accepted-under, Admin-added); bulk import with proposer and status columns | 1 | 006, 009, 023 |
| 3 | **Ceremonies & Invitations** | **Setup Panel** shell (Manage Setup Permission); Ceremonies with Ceremony Kinds and default cities (Marriage incl. pre-wedding rituals → Bengaluru, Reception & Party → Puducherry), optional date and venue (Date to be announced, ADR-019), Schedule Changes proposed by Admins and Manage Setup holders and confirmed only by the Super Admin, Ceremony Assets and external links (album, stream) (public S3 bucket + CloudFront), Household and Individual Invitations, Exclusions | 2 | 004, 019 |
| 4 | **Links, RSVP & Email** ← *first slice the family can use* | Privacy Notice and Consent records (accepted before any answer; ID Proof, Health Note and guardian consents at point of use; ADR-024); Guest-facing translation layer (English, Kannada, Tamil, Hindi; fixed text machine-translated by Google Cloud Translation, translation edit screen for corrections, no required review; Preferred Language per Household; staff screens English only); Household Link, Guest Link, RSVP (attendance, Travel Need per leg, Stay/Transfer Needs, Stay Window; Assistance Requests; entered-on-behalf by Enter RSVPs holders with a check banner), self-added Guests within Size Cap; Hot Periods (Admin on/off, Ceremony days by default); Invitation Dispatch log; Personal mode for Email, WhatsApp, Signal and Telegram (`mailto:`, WhatsApp click-to-chat / share sheet with the Ceremony Asset, Signal and Telegram share) with send runs; **Bulk Email** with delivery/bounce status | 3 | 004, 011, 022, 024 |
| 5 | **Cards & Replies** | Hand Delivery and Post/Courier tracking; Card QR with email One-Time Code; email Triage Inbox + Auto-Reply; **Ceremony Updates** (emailed from `updates@` on Super Admin confirmation, Notice Run for the rest) | 4 | 007, 010, 011 |
| 6 | **Bookings** | Setup Panel sections for Places (Google search, hand-dropped pins, pin source, 25-day Google pin refresh, Unpinned queue), Gateways, Hotels and Room Types, Travel Options, Vendors, Vehicle Types and per-city Availability; Required Nights, Legs (split at Gateways, Travel Need per leg) and Transfers from Approved Assistance Requests (approval queue for Approve Travel & Stay holders, Transfers Provided per Ceremony), Vehicle Types with seat limits and step-free flag, Room Types with sleeps, Max Occupancy, features and per-night Room Blocks (release dates, outside-the-block rooms), Lodging Allocations, Travel Groups, Passenger Details for Approved train/air legs, ticket/voucher uploads, Booking Gap Report, Itineraries with `.ics` download, Guest Notices (daily `updates@` email, at once within 48 h of travel) and Notice Runs | 4 | 004, 015, 022 |
| 6a | **Cab Pooling & Room Drafting** | Auto-drafted Planned Lodging Allocations per Room Type (one Household each, features matched to Access Needs, within Room Blocks with Unplaced Guests flagged, Admins mix Households); Auto-drafted Planned cab Travel Groups (distance/time limits, cheapest per seat), Admin split/merge/edit, Planned → Booked, safe re-drafting | 6 | 014 |
| 6c | **Vendors & Headcounts** | Vendors per Ceremony, Headcount Items, proposed Headcounts (Confirmed/Expected/Maximum by Diet, Food Need and Side; explained rules baseline + Bedrock India AI suggestion from de-identified aggregates), Admin revise and finalize with change log, RSVP Deadlines and Digest chasers | 4 | 004, 018 |
| 6b | **Planning Digest** | Scheduled checklist (default 6-hourly) to Digest Recipients by Email only (no Telegram bot) | 6 | 004 |
| 7 | **Costs** | Expenses with Expense Categories, Submitted Bills, Bill Reading into draft Expenses (Bedrock India profile, ADR-025), invoices in the private bucket, several Payers per Expense, Advances marked Repaid, Split Strategy, Bearing Side (exceptions record who agreed), Settlement (net figure, cross-Side statement, Closed/reopened), cost Permissions | 6 | 004, 008, 025 |
| 8 | **Coordinator app** | Installable Web App (manifest, service worker, Coordinator screens offline; Capacitor Android build deferred, ADR-003), Posts and Travel Group escorts (Admin assignment, Digest gap check), Coordinator day view (Access Needs, Health Notes only with View Health Notes), Ops Events with room number at check-in, driver details on Booked cabs and Driver Sheets, Offline Action Queue, Ops Conflicts | 6 | 003 |
| 9 | **ID Proofs & Wind-down** | ID Proof requests raised only by bookings that need them (Hotel *ID required at check-in*, ticket *ID needed*), masked Aadhaar by default, withdrawn when the booking goes; private uploads, View ID Proofs Permission scoped to hotels, watermarked viewing, logged downloads, per-hotel ID packs, access log, Super Admin ID purge (with Health Notes), Wind-down Stages (Live → Archived → Closed), final export, suggested-date reminders in the Digest | 4 | 005, 016 |

## How to run each slice

Work is tracked on GitHub in three levels:

- **Epic:** one slice above (issues labelled `epic`, in a milestone per Timeline deadline, with blocked-by links following *Depends on*).
- **Spec:** one feature area of an epic (sub-issues labelled `spec`). Each starts as a placeholder and is written just in time, when its epic is next, with `/to-spec`.
- **Ticket:** a vertical slice of a spec, made with `/to-tickets` as sub-issues of the spec, with blocked-by links between them. Micro-tasks are comments on their ticket, never a fourth level.

Per spec, in a fresh session each: `/to-spec` → `/to-tickets` → implement-spec on the spec. Test it end to end before the next. Its user manual sections and developer feature page are part of done (AGENTS.md, the Docs rule). When a spec forces a new term or decision, update the glossary or add an ADR in the same change.

## Open questions

Settle each before the slice that needs it. Session 2 (issue #1) is recorded in ADR-012 to ADR-018 and session 3 (issue #2) in ADR-019 to ADR-024. Session 4 (issue #3) settled the rest, recorded in ADR-025 and amendments to ADR-003, 004, 008, 012–015, 018, 019, 022 and 024. What remains is deferred to the families, each with a default; none blocks building.

| Question | Needed by | Suggested answer |
| :-- | :-- | :-- |
| How the families are named in the Privacy Notice | Before Slice 4 goes live | Deferred (session 4): a Super Admin setting, filled in before Slice 4 goes live; Jaishankar Hebballi stays named as responsible |
| Wedding domain name (registered on Route 53) | Before Slice 0 is deployed | Deferred (session 4): a **.com**, not .in, because Route 53 offers no privacy protection for .in; privacy protection, auto-renew and transfer lock on; family mailbox as contact; short and easy to say on the phone; no business name. The families choose the name |
| Add a Capacitor Android build for Coordinators? | Before Epic 8's specs are written | Deferred (2026-12-20, ADR-003): build every Epic 8 feature in the Installable Web App first; add the Android build only if a field test shows queued Ops Events being cleared, unreliable sync, or a missing native feature |
| Ceremony dates (and so the calendar dates of the Timeline) | Slice 4 | Deferred: not known yet; set only by the Super Admin through a Schedule Change. Invitations may go out while Ceremonies are Date to be announced (ADR-019); the Timeline stays in offsets from C until dates are set |
