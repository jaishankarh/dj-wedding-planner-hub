# Base Requirements & Architecture Plan

## Core Capabilities
1. **Guest & Household Management:**
   - Group guests into Households with 1+ contacts, optional seat limits, dietary/special-needs flags, and dynamic guest additions (pre-seeded, guest-added, or Admin placeholders).
   - **Bulk Import (MVP):** Upload CSV/Excel sheets with column mapping, E.164 (`+91` default) phone normalization, dry-run validation, and idempotent upsert.
2. **Multi-City / Multi-Ceremony Scheduling:**
   - Support multiple ceremonies per day across different venues and cities, with per-ceremony invited lists and media assets (PDFs and 30–60s video clips).
3. **Invitations (Digital & Physical):**
   - Invitations are designed externally and uploaded per ceremony.
   - Select specific ceremony assets per Household.
   - Send via automated bulk WhatsApp (dedicated number), personal WhatsApp (tap-to-send for close family), or track physical delivery (`Printed -> Assigned -> Delivered`).
4. **Shared-Household RSVP & WhatsApp Triage:**
   - One Magic Link per Household (shared across all contacts in that Household) to prevent double-counting, supporting granular per-guest/per-ceremony updates and catering headcounts.
   - Capture direct WhatsApp replies to the Meta Cloud API number via webhook into a lightweight Admin Triage Inbox, with an automatic fallback reply containing the Household's Magic Link and a Coordinator contact.
5. **Multi-Leg Travel & Lodging (Out-of-App Booking):**
   - Upload flight/train/cab PDFs and hotel vouchers; associate any combination of guests (across or within Households) to rooms and cabs.
   - Support arbitrary multi-city travel legs (`Origin -> City A -> City B -> Return`) and track `Host-managed` vs. `Self-managed` arrangements.
6. **Actual Cost, Lump-Sum Bills & Split Management:**
   - Log actual costs with optional `base_amount`, `extras_amount` (e.g., extra mattress, tolls), and `tax_amount` (GST).
   - Link an Expense to 0, 1, or multiple rooms/cabs (for consolidated vendor packages) and track payer/side (default: Groom's side).
   - Split costs across covered guests via `Equal`, `Weighted` (e.g., room-nights), or `Manual` allocation.
7. **Guest Self-Service & ID Uploads:**
   - Guests view their itinerary/vouchers/tickets via Magic Link and upload self-booked tickets or ID proofs (Aadhaar/Passport) securely to a private bucket with post-wedding auto-purge.

## Proposed Stack (On-Demand / Low-Cost)
- **Backend:** FastAPI (Python) on scale-to-zero hosting (Cloud Run / Fly.io)
- **Database:** PostgreSQL (Neon / Supabase)
- **Object Storage:** Cloudflare R2 (private bucket for IDs/vouchers, zero egress for videos)
- **Media Processing:** `ffmpeg` pipeline to normalize videos under Meta's 16 MB H.264 cap
- **Client:** React + TypeScript + Tailwind wrapped in **Capacitor** (Web + Android APK)
