# Base Requirements & Architecture Plan

## Core Capabilities
0. **Planning Stage (Proposals & Quotas):**
   - Inviters and Admins propose Households against a per-person **Invitation Quota** (counted in Households) set by the Super Admin.
   - Each Inviter reports to one Admin, who accepts or rejects their proposals. Nothing can be sent to a Proposed Household.
   - Duplicate proposals (same phone) merge into one. A hard **Household Size Cap** (default 8, Super Admin setting) limits Guests per Household.
1. **Guest & Household Management:**
   - Households with 1+ Contacts (a Contact may belong to several Households), dietary/special-needs flags, and Guests that are pre-listed, self-added via link (trusted, within the Size Cap), or added by an Admin.
   - Each Guest has a **Side** (Bride/Groom).
   - **Bulk Import (MVP):** CSV/Excel with column mapping, E.164 (`+91` default) phone normalization, dry-run preview, and idempotent upsert.
2. **Multi-City / Multi-Ceremony Scheduling:**
   - Multiple ceremonies per day across venues and cities, each with media assets (PDFs and 30–60s video clips).
   - **Household Invitations** with per-Guest **Exclusions**, plus **Individual Invitations** for single Guests.
3. **Invitations (Digital & Physical):**
   - Designed externally and uploaded per ceremony; specific assets selectable per Household.
   - **Personal WhatsApp** (tap-to-send) is the default for every sender; **Bulk WhatsApp** (dedicated number) only for people with the Bulk Send Permission.
   - Physical cards are identical; each Household has a tracked **Physical Delivery** (deliverer + `To deliver → Delivered`). Every card carries one **Card QR**: phone number + WhatsApp **One-Time Code** opens that Household's RSVP.
4. **RSVP, Links & WhatsApp Triage:**
   - One **Household Link** (RSVP for everyone, add people) and one **Guest Link** per Guest (personal Itinerary incl. shared cabs/rooms/tickets; edits only their own attendance, Stay Window and uploads). A link never shows another Household.
   - RSVP captures attendance per Guest per Ceremony, **Travel Need** and **Stay Need** (`Host-arranged` / `Self-arranged` / `Not needed`), and **Stay Window**. No cost information.
   - Direct WhatsApp replies land in a **Triage Inbox**; an Auto-Reply sends the Household Link only when the sender matches exactly one Household, otherwise just a Coordinator's number, and the message is marked Unmatched.
5. **Multi-Leg Travel & Lodging (Out-of-App Booking):**
   - Upload flight/train/cab PDFs and hotel vouchers; associate any Guests (across or within Households) to rooms and cabs.
   - Derive **Required Nights** and **Required Legs** per Guest from their Ceremonies and Stay Window; the Admin **Booking Gap Report** shows what is Booked vs Unmet.
6. **Actual Cost, Lump-Sum Bills & Side Settlement:**
   - Log actual costs (`base`, `extras`, `tax`), linked to 0, 1 or many rooms/cabs.
   - Record the **Payer** (a Side or an individual Advance) and split via `Equal`, `Weighted` or `Manual`.
   - Shares roll up to a **Bearing Side** (set per Household, overridable per Guest and per Expense) to produce the **Settlement** between Sides. Guests are never billed.
   - Cost visibility and editing are individually granted **Permissions**, independent of Role.
7. **Coordinator Operations:**
   - Offline-capable, immutable **Ops Events** (`picked_up`, `no_show`, `arrived`, `checked_in`); contradictions raise an **Ops Conflict** for an Admin.
8. **Guest Self-Service & ID Uploads:**
   - Guests upload self-booked tickets or ID proofs (Aadhaar/Passport) to a private bucket with post-wedding auto-purge.

## Proposed Stack (On-Demand / Low-Cost)
- **Backend:** FastAPI (Python) on scale-to-zero hosting (Cloud Run / Fly.io)
- **Database:** PostgreSQL (Neon / Supabase)
- **Object Storage:** Cloudflare R2 (private bucket for IDs/vouchers, zero egress for videos)
- **Media Processing:** `ffmpeg` pipeline to normalize videos under Meta's 16 MB H.264 cap
- **Client:** React + TypeScript + Tailwind wrapped in **Capacitor** (Web + Android APK)
