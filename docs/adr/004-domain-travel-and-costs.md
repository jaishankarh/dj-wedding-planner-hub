# ADR-004: Domain Model, Multi-Leg Travel & Cost Splitting

- **Status:** Decided
- **Context:** Indian weddings involve unknown extra attendees, multiple contacts per family, cross-household room/cab sharing, multi-city travel, and flexible hotel/cab billing.
- **Decision:**
  - **Shared Household RSVP:** All contacts in a Household point to the same Magic Link; updates use granular row-level mutations to prevent concurrent overwrites.
  - **Dynamic Guests:** Support pre-seeded guests, guest-added attendees (`+ Add Person`), and Admin placeholders.
  - **Many-to-Many Logistics:** Link `Guests` (not Households) to `lodging_allocations` and `travel_groups` (with ordered `travel_legs`). Provide UI shortcuts to select an entire Household.
  - **Expenses:** Store actual cost and `payer_side` (default `Groom_Side`) on each expense, supporting `Equal`, `Weighted`, and `Manual` splits per guest.
