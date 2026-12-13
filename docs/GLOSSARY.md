# Domain Glossary

| Term | Definition |
| :--- | :--- |
| **Household / Party** | A group of guests invited under one shared `magic_token` with 1 or more contact phone numbers and an optional `seat_limit`. |
| **Guest** | An individual belonging to a Household (pre-seeded, guest-added via RSVP, or an Admin placeholder for phone-call RSVPs). |
| **Ceremony / Function** | A scheduled event (multiple allowed per day, across cities) with its own venue, invited list, and attached Ceremony Assets. |
| **Ceremony Asset** | An externally designed PDF, image, or 30–60s video clip tied to a specific Ceremony. |
| **Invitation Dispatch** | A tracked send to a Household contact via `WhatsApp_API`, `WhatsApp_Personal`, or `Physical`, recording selected assets and status. |
| **Magic Link** | A secret, zero-login URL unique to a Household opening their shared RSVP, itinerary, vouchers, tickets, and upload portal. |
| **Role / Principal** | `Admin` (4–5 family members, full access + costs), `Coordinator` (ops-only: pickups, check-ins, arrivals; costs hidden), `Guest` (Magic Link). |
| **Travel Group & Leg** | A shared or individual transport booking (`Host-managed` or `Self-managed`) composed of ordered point-to-point legs (`origin -> dest`). |
| **Lodging Allocation** | A hotel room booking with check-in/out dates and voucher PDF, linked many-to-many to Guests. |
| **Expense & Package Link** | An actual vendor bill (`base + extras + tax`) that can link to 0, 1, or multiple Lodging Allocations or Travel Groups for lump-sum vendor billing. |
| **Split Strategy** | Per-expense allocation rule: `Equal`, `Weighted` (room-nights/seats), or `Manual` custom amounts. |
| **Payer / Side** | Funding source for an Expense (default: `Groom_Side`, also supports `Bride_Side` or individual family advances). |
| **ID Proof Asset** | Sensitive guest ID stored in a private bucket with short-lived signed URLs and post-wedding auto-purge. |
| **Offline Action Queue** | Local FIFO queue on Coordinator devices storing timestamped ops events (`picked_up`, `checked_in`) for idempotent sync on reconnect. |
| **Triage Inbox** | Lightweight Admin/Coordinator queue showing direct inbound WhatsApp replies sent to the Meta Cloud API number, matched to the sender's Household. |
| **Import Batch** | A tracked CSV/Excel guest upload with dry-run validation results and idempotent upsert mapping. |
