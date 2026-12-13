# ADR-004: Domain Model, Needs-Driven Booking & Side Settlement

- **Status:** Decided (amended 2026-12-14: per-Guest links, needs-driven booking, costs settled between Sides)
- **Context:** Indian weddings involve guests added by families themselves, multiple contacts per family, cross-household room/cab sharing, multi-city ceremonies, and cost arrangements between the two families that don't follow who belongs to which Side.
- **Decision:**
  - **Two kinds of Magic Link:** one **Household Link** (RSVP for everyone, add people) and one **Guest Link** per Guest (their own Itinerary, including shared cabs, rooms and tickets; may edit only their own attendance, Stay Window and uploads). Both edit the same per-Guest records, so nothing is double-counted. A link never reveals another Household.
  - **Invitations:** Household Invitations with per-Guest Exclusions, plus Individual Invitations. Self-added Guests inherit Household Invitations only.
  - **Self-added Guests are trusted** up to the Household Size Cap (ADR-009); Admins arrange their travel and stay.
  - **Needs-driven booking:** the RSVP captures each Guest's Travel Need, Stay Need (`Host-arranged` / `Self-arranged` / `Not needed`) and Stay Window. Required Nights and Required Legs are derived from these plus their Ceremonies; the **Booking Gap Report** lists every uncovered one.
  - **Many-to-Many Logistics:** Guests (not Households) link to Lodging Allocations and Travel Groups, with UI shortcuts to pick a whole Household.
  - **Costs settle between Sides, never with Guests:** each Expense records a **Payer** (a Side or an individual Advance). Split shares roll up to a **Bearing Side**, which Admins set per Household, override per Guest and per Expense. The output is a **Settlement** between Sides. Guests never see costs.
- **Considered Options:** Inferring Bearing Side from each Guest's Side, rejected: the Groom's side has agreed to cover a branch of the Bride's relatives, which no automatic rule captures.
