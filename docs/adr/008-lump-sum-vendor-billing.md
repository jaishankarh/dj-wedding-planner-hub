# ADR-008: Lump-Sum Vendor Billing & Flexible Expense Linking

- **Status:** Decided (amended 2026-12-17, session 4: Expense Categories, several Payers, Submitted Bills read by AI in India, ADR-025)
- **Context:** Real-world hotel and transport billing rarely maps 1-to-1 to a single room or trip. Hotels bill base room rates + extra mattress charges + GST on one folio, and cab agencies bill lump-sum fleet packages (e.g., ₹25,000 for 3 Innovas over 2 days).
- **Decision:**
  1. **Many-to-Many Resource Linking:** Allow a single `Expense` to link to 0, 1, or multiple `lodging_allocations` (`expense_lodging_links`) or `travel_groups` (`expense_travel_links`), as well as standalone general/ceremony costs.
  2. **Cost Breakdown Fields:** Store `base_amount`, `extras_amount` (mattresses, tolls, driver batta), and `tax_amount` (GST) alongside the total `actual_amount` and invoice PDF.
  3. **Pooled Guest Splitting:** When an Expense covers multiple rooms or cabs, compute `Equal`, `Weighted` (room-nights/legs), or `Manual` splits across the union of guests assigned to those linked resources. Guest shares roll up to each Guest's Bearing Side to produce the Settlement between Sides (ADR-004); guests are never billed.
