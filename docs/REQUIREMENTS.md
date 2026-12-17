# Base Requirements & Architecture Plan

## Core Capabilities
0. **Planning Stage (Proposals & Quotas):**
   - Inviters and Admins propose Households against a per-person **Invitation Quota** (counted in Households) set by the Super Admin.
   - Each Inviter reports to one Admin, who accepts or rejects their proposals. Nothing can be sent to a Proposed Household.
   - After Acceptance an Inviter sees their **Circle**: their own Household, those accepted under them, and any an Admin or the Super Admin adds. They can fix Contacts and see Dispatch and RSVP status, but never logistics, costs or ID Proofs.
   - Duplicate proposals (same phone or email) merge into one. A hard **Household Size Cap** (default 8, Super Admin setting) limits Guests per Household.
1. **Guest & Household Management:**
   - Households with 1+ Contacts — phone numbers, email addresses, postal address — and a Preferred Channel (a Contact may belong to several Households), and Guests that are pre-listed, self-added via link (trusted, within the Size Cap), or added by an Admin.
   - Each Guest has a **Side** (Bride/Groom), a **Diet** (Veg / Non-veg / Jain), **Food Needs** (No sugar, Low salt, Satvik, Vegan) and **Access Needs** (Wheelchair, Can't manage stairs, Needs help walking), all per Guest (ADR-023). Diet and Food Needs reach caterers as counts only; Access Needs steer Room Types and Vehicle Types.
   - **Age Group** (Adult 18+, Teen 13–17, Child 5–12, Infant under 5) derived from a birth date or age. Minors get no Guest Link and are entered only through the Household Link; Children are a child-plate count, Infants no plate, no cab seat and not counted in room sleeps; the Size Cap counts everyone (ADR-023).
   - Optional, consented **Health Notes** (Diabetic, High BP, Other + note), visible only with **View Health Notes** (granted by the Super Admin, views logged), withdrawable, never in Headcounts, AI prompts, logs or exports, and purged with ID Proofs (ADR-023).
   - **Bulk Import (MVP):** CSV/Excel with column mapping, E.164 (`+91` default) phone normalization, email validation, dry-run preview, and idempotent upsert.
2. **Multi-City / Multi-Ceremony Scheduling:**
   - Multiple ceremonies per day across venues and cities (date, venue and city set only by the Super Admin; **Ceremony Kind** defaults: Marriage → Bengaluru, Reception & Party → Puducherry), each with media assets (PDFs and 30–60s video clips), optional external links (photo album, live stream) and its own **Vendors** (caterer, event organizer, decorator...).
   - **Headcounts:** for every **Headcount Item** of every Ceremony or journey (meals by diet, seats, return gifts, cab/bus seats), the app **proposes** a number (Confirmed / Expected / Maximum, by diet and Side) from an explained rules-based likelihood per unanswered Guest, with an AI suggestion beside it (Claude on Amazon Bedrock, India-only inference, de-identified aggregates only; ADR-018); an Admin or the Super Admin revises and **finalizes** it before it goes to the Vendor. Each Ceremony has an **RSVP Deadline** (default: 21 days before the first Ceremony) that drives Digest chasers; unanswered is never treated as declined.
   - **Date to be announced** (ADR-019): a Ceremony's date and venue are optional. Invitations can be sent before they are set; the RSVP takes attendance at once, and travel and stay questions open when the date is set. Only the Super Admin sets or changes a Ceremony's date, venue or city: Admins and Manage Setup holders propose a **Schedule Change**, and the Super Admin confirms it, seeing how many Households it reaches. Confirming emails a **Ceremony Update** (Household Link and updated Ceremony Asset, not a new Invitation) from `updates@` at once; Households it did not reach stay marked as needing one and go into a Notice Run for Admins and, for their Circle, Inviters.
   - **Household Invitations** with per-Guest **Exclusions**, plus **Individual Invitations** for single Guests.
3. **Invitations (Multi-Channel, Email First):**
   - Designed externally and uploaded per ceremony; specific assets selectable per Household.
   - **Channels:** Email, WhatsApp, Signal, Telegram, Hand Delivery, Post/Courier. Every send is an Invitation Dispatch with its Channel, mode, sender and status.
   - **Personal mode** (opens the sender's own mail/WhatsApp/Signal/Telegram app) is everyone's default. **Bulk mode** is Email only (Amazon SES), for people with the Bulk Send Permission. WhatsApp, Signal and Telegram are Personal-only: the app fills in the message (and on phones attaches the Ceremony Asset) and the sender presses Send; a **send run** moves an Inviter through their Households one tap at a time.
   - Printed cards are identical: **Hand Delivery** (deliverer + `To deliver → Delivered`) or **Post/Courier** (carrier, tracking number, `Dispatched → Delivered / Returned`). Every card carries one **Card QR**: phone or email + a **One-Time Code** (email) opens that Household's RSVP.
4. **RSVP, Links & Reply Triage:**
   - **Languages (guest-facing only):** every Guest-facing page and message (Household Link, Guest Link, Card QR, One-Time Code email, Invitation and update messages) goes through a translation layer in **English, Kannada, Tamil and Hindi**, chosen by the Household's **Preferred Language** (set at proposal or import, changeable on the link). Staff screens (Admin, Inviter, Coordinator, Setup Panel) are English only. Translations are AI-drafted and checked by a family member per language; Admins enter Ceremony names in each language.
   - One **Household Link** (RSVP for everyone, add people) and one **Guest Link** per Guest (personal Itinerary incl. shared cabs/rooms/tickets; edits only their own attendance, Stay Window and uploads). A link never shows another Household.
   - **Assisted RSVP & approvals (ADR-022):** holders of **Enter RSVPs** (configured by the Super Admin, who also approves requests for it) fill in a whole RSVP on a Household's behalf; Inviters without it record attendance only. Answers show who entered them; the Household's own later answers win. Host-arranged legs, stays and Needed transfers are **Assistance Requests**, approved or declined only by holders of **Approve Travel & Stay** (granted by the Super Admin); Admins request on Guests' behalf. A Declined request never changes attendance; it becomes a follow-up for the Household's **Proposer** (the person it was accepted under, whatever their Role), who works out a solution with the family and sees that Declined request even without Enter RSVPs. Approval itself stays with Approve Travel & Stay. The **Super Admin Override** makes any value read-only to everyone else.
   - RSVP captures attendance per Guest per Ceremony, **Travel Need** (per Required Leg: the Guest marks which legs they want help with; Admins can change it) and **Stay Need** (`Host-arranged` / `Self-arranged` / `Not needed`), **Transfer Needs**, and **Stay Window**. No cost information.
   - **Guest Notices (after the RSVP):** the Guest Link Itinerary is the source of truth. Any change affecting a Guest (booking Booked, changed or cancelled; pickup time or Place changed; an Assistance Request Declined, with the Recommended Travel Options; an Approved one that needs Passenger Details or an ID Proof; Ceremony Update; never a Planned cab or a request still Requested) raises a Guest Notice. Email Notices go automatically from `updates@` in the Preferred Language, batched to one email a day per address, or at once when travel is within 48 hours. Households with no email go into a **Notice Run** (Personal mode) for Coordinators and Admins; Inviters run only Ceremony Updates for their Circle. Every Itinerary offers an `.ics` calendar download.
   - Direct replies to Bulk email land in a **Triage Inbox**; an Auto-Reply on the same Channel sends the Household Link only when the sender matches exactly one Household, otherwise just a Coordinator's number, and the message is marked Unmatched.
5. **Multi-Leg Travel & Lodging (Out-of-App Booking):**
   - **Room Drafting** (ADR-014): Approved stays are drafted into *Planned* Lodging Allocations per Room Type (a virtual allotment; Hotels give room numbers only at check-in, where a Coordinator records them). Each Household is roomed on its own; only Admins put Guests from different Households together. Room Types record sleeps (at the rate), Max Occupancy (with extra beds), usual price, rooms held and features (ground floor/lift, accessible bathroom...), which steer Guests with Access Needs and are passed to the Hotel as requests. Drafts fill rooms only up to sleeps and may offer an extra bed for a Child or Teen as a cheaper option; no room ever exceeds Max Occupancy (Infants not counted). Admins edit and mark rooms *Booked*.
   - Upload flight/train/cab PDFs and hotel vouchers; associate any Guests (across or within Households) to rooms and cabs.
   - Derive **Required Nights** and **Required Legs** per Guest from their Ceremonies and Stay Window, splitting long journeys at Admin-named **Gateways** (e.g. an airport in a nearby big city); the Admin **Booking Gap Report** shows what is Booked vs Unmet.
   - RSVP asks **Transfer Needs** (local rides to/from each Ceremony and arrival/departure points); approved Assistance Requests become **Required Transfers** (per Ceremony *Transfers Provided*, or one by one). Cab Travel Groups have a **Vehicle Type** (seats, usual price) and never exceed its seats. Every start and end point is a **Place** picked from Google map search, or typed with a hand-dropped pin when search has no good match; **Unpinned** Places wait for an Admin (ADR-015). **Cab Pooling** auto-drafts *Planned* cabs (nearby pickups, similar times, cheapest per seat); Admins edit them and mark them *Booked* (ADR-014).
   - A **Planning Digest** checklist (default every 6 hours, configurable) goes to **Digest Recipients** on each connected Channel they chose (Email; Telegram bot once connected; never WhatsApp or Signal). No costs.
6. **Actual Cost, Lump-Sum Bills & Side Settlement:**
   - Log actual costs (`base`, `extras`, `tax`), linked to 0, 1 or many rooms/cabs.
   - Record the **Payer** (a Side or an individual Advance) and split via `Equal`, `Weighted` or `Manual`.
   - Shares roll up to a **Bearing Side**: the **Groom's Side by default for everything**, overridable per Household, Guest, Travel Group or Expense (e.g. some travel legs borne by the Bride's Side) to produce the **Settlement** between Sides. Guests are never billed.
   - Cost visibility and editing are individually granted **Permissions**, independent of Role. The **Super Admin** holds every Permission.
7. **Coordinator Operations:**
   - Offline-capable, immutable **Ops Events** (`picked_up`, `no_show`, `arrived`, `checked_in` with the Hotel's room number); contradictions raise an **Ops Conflict** for an Admin.
8. **Guest Self-Service & ID Uploads:**
   - **ID Proofs only when a booking needs them (ADR-005):** an Approved stay at a Hotel marked *ID required at check-in*, or a Host-arranged ticket marked *ID needed*. Masked Aadhaar by default; Aadhaar numbers never stored. Ordinary train and flight bookings ask only **Passenger Details** (name as on ID, gender, birth date or age, berth/seat preference).
   - Guests upload self-booked tickets or requested ID proofs to a private bucket; the Super Admin purges ID Proofs, and Health Notes with them, after the wedding.
   - Viewing needs the **View ID Proofs** Permission, granted by an Admin per person and scoped to chosen hotels; watermarked viewing, deliberate logged downloads, per-hotel ID packs for front desks, and a full access log.
9. **Post-Wedding Wind-Down (manual):**
   - The Super Admin moves the app through **Live → Archived → Closed** (ADR-016); nothing happens automatically. Suggested dates (ID purge +15 days, archive +30, close once Settlement is closed, max +90) only raise Planning Digest reminders. Closed = final export, then all data deleted; the domain is kept one more year for a thank-you page.

10. **Setup Panel (Super Admin):**
   - One place to manage the wedding's setup: **Ceremonies** (Kind, date, city, venue; Kind defaults Marriage → Bengaluru incl. pre-wedding rituals, Reception & Party → Puducherry), **Places** and **Gateways**, **Hotels** with **Room Types** (sleeps, usual price, rooms held), **Travel Options** between Places (offered ones feed Cab Pooling, recommended ones show in the RSVP), **Vendors** and **Vehicle Types**.
   - A per-city **Availability** view: what Gateways, Hotels, Travel Options, Vendors and Vehicle Types each city has. Others need the **Manage Setup** Permission, and can only propose Schedule Changes.

## Privacy & Security (ADR-024)
- **Consents shown and accepted before data is entered:** the Privacy Notice on first visit to any Guest-facing link, plus ID Proof, Health Note and guardian consents at the point of use; recorded with wording version and withdrawals. The Super Admin (Jaishankar Hebballi), for both families, is named as responsible, with the family mailbox as contact.
- **Security enforced by construction:** one access check for links and one for staff Permissions, with cross-Household access tests on every endpoint; hashed, revocable link tokens; rate-limited, short-lived One-Time Codes; private encrypted buckets with separate KMS keys for ID Proofs and Health Notes; least-privilege roles; no sensitive data in URLs or logs; strict CSP; vulnerability and secret scanning gating production; access logs; an independent security review (OWASP ASVS L2) before invitations go out; a breach runbook.

## Not Building

Requests for these get a polite no; each has a simpler outside answer.
1. **Gift registry or gift tracking**, including a gifts-received log for thank-you notes.
2. **Guest photo and video sharing.** A Ceremony can carry a link to an external album (e.g. a shared Google Photos album), shown on Itineraries.
3. **Live streaming.** A Ceremony can carry a link to an external stream (YouTube, Zoom).
4. **Seating charts and table plans.**
5. **Guest-to-guest chat, group chats or a social feed.**
6. **A vendor payments ledger:** payment schedules, balances due, reminders to pay vendors, or invoices raised by the families. Expenses record actual bills, Payers and Advances only.
7. **Online payments of any kind.** Guests are never billed; the app never takes or sends money.
8. **Booking through the app.** No ticket, hotel or cab purchases (ADR-014).
9. **A native iOS app.** iPhone users use the web app; only Coordinators need the Android build.
10. **More than one wedding per install.** No multi-tenancy.

## Proposed Stack (India-First, On-Demand / Low-Cost)
Everything that can be kept in India is kept in India (ADR-012); providers are swappable behind provider-neutral interfaces. Choices and alternatives: ADR-013.
- **Backend:** FastAPI (Python) container on **AWS Lambda**, Mumbai (`ap-south-1`), via the Lambda Web Adapter and a Function URL; reserved concurrency capped
- **Database:** **Supabase PostgreSQL**, Mumbai, Free plan, through the connection pooler; plain Postgres in schema `public` only
- **Backups:** hourly (configurable) `pg_dump` Lambda → private S3 bucket in Mumbai, 30-day retention, 7-day Object Lock, failure alerts (`ops/db-backup/`); restores into any PostgreSQL
- **Object Storage:** **Amazon S3**, Mumbai: a private bucket (ID Proofs, tickets, vouchers, invoices) and a public bucket (Ceremony Assets, static web app) behind **CloudFront**
- **Email:** **Amazon SES**, Mumbai: Bulk email, One-Time Codes and inbound replies, from a wedding domain address
- **Domain & DNS:** new wedding domain registered and hosted on Route 53, records managed by script; `invites@` (Bulk), `rsvp@` (Reply-To → Triage Inbox), `codes@` (One-Time Codes), `updates@` (Guest Notices)
- **AI suggestions:** Amazon Bedrock, India geographic inference (Mumbai/Hyderabad), behind a swappable estimator; only de-identified aggregates from an allow-list, never personal data or ID Proofs (ADR-018)
- **Scheduled tasks:** EventBridge Scheduler → Lambda for backups, the Planning Digest, the daily Guest Notice email, Cab Pooling re-drafts, the ID Proof purge, and warm pings during Admin-set **Hot Periods** (cold starts accepted otherwise)
- **Place search & maps:** Google Maps Platform (India pricing) behind a swappable interface; Mappls is the India-hosted alternative (ADR-015)
- **WhatsApp, Signal, Telegram:** Personal mode only (click-to-chat / share links filled in by the app); no Meta Cloud API
- **Environments & deployment:** staging (seed data only, never real data) and production, both Mumbai; GitHub Actions with AWS OIDC; production deploys need approval; Alembic forward-only migrations (ADR-020)
- **Logging & error alerts:** one central log service, CloudWatch Logs in Mumbai, fed by every component (Lambdas directly; web and Coordinator apps via `/client-errors`); one scrubbing logging module with request IDs; CloudWatch alarms emailed to the builder and Tech Deputies; 30-day retention; no Sentry (ADR-021)
- **Client:** React + TypeScript + Tailwind wrapped in **Capacitor** (Web + Android APK)
