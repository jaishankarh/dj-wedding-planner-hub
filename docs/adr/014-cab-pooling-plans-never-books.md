# ADR-014: Cab Pooling Drafts Cabs, Admins Book Them

- **Status:** Decided (2026-12-17)
- **Context:** Many Guests arrive at the same stations and airports and go to the same Ceremonies within a city, so pooling them into fewer, larger cabs (Vehicle Types with seats and a usual price) saves real money. Doing it by hand for hundreds of Required Legs and Transfers is slow. But real life (delayed trains, families who won't share) beats any algorithm, and a cab nobody meant to book is still paid for.
- **Decision:**
  - **Auto-draft:** Cab Pooling automatically creates **Planned** Travel Groups for every Required Leg and Required Transfer that needs a cab. It groups those in the same city whose pickups are within a distance limit (default 3 km) and a time window (default 30 min), heading to the same place or on the way, and fills the Vehicle Type with the lowest cost per seat that fits. It never exceeds seats, never puts a Guest with a Wheelchair Access Need in a Vehicle Type that is not step-free or wheelchair-ready (ADR-023), and counts station and airport pickups as needing one extra seat per family for luggage. The limits are Admin settings.
  - **Admins modify:** Admins can split, merge, move Guests, or change the Vehicle Type. Each draft shows its Guests, vehicle, estimated cost, longest wait, and the unpooled cost for comparison.
  - **Never books:** a Travel Group becomes **Booked** only when an Admin confirms it with a vendor. Only Booked groups cover an Unmet Need; Planned ones appear as "to book" in the Booking Gap Report and the Planning Digest.
  - **Re-drafting is safe:** when RSVPs, tickets or Transfer Needs change, Cab Pooling re-drafts only Planned groups that no Admin has edited. Edited or Booked groups are never touched; affected Guests are flagged instead.
- **Considered Options:** *Suggestions only, nothing drafted* (more clicks for hundreds of rides); *auto-booking* (rejected: a booking no Admin approved is money spent).
- **Consequences:** Pickup places need coordinates and pickup times (arrival tickets or RSVP answers). Estimated costs come from Vehicle Types and are visible only to people with cost Permissions.
