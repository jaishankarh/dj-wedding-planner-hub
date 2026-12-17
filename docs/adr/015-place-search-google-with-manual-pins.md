# ADR-015: Places from Google Map Search, with Hand-Dropped Pins as Fallback

- **Status:** Decided (2026-12-17)
- **Context:** Cab Pooling (ADR-014) and every Required Leg, Required Transfer and booking need a start and end **Place** with real coordinates. Free text ("Belgaum stn", "Belagavi railway station") cannot be compared or pooled.
- **Decision:**
  - **Search first, enforced:** whenever a Guest or Admin picks the start or end of a Required Leg, Required Transfer, booking or Transfer Need, they choose from Google Maps Platform place search (autocomplete, India pricing). The app stores the Place's name, city, Google place ID and pin.
  - **Fallback:** if search has no good, correct entry, the person types the address and drops a pin on the map. A Place left without a pin is **Unpinned**; it shows on the Admin's checklist and in the Planning Digest, and Cab Pooling skips it until an Admin pins it.
  - **Reuse:** Ceremony venues and hotels become Places when created, and Places are offered again for later picks, so the same station is one Place, not ten.
  - **Distances** for pooling are straight-line between pins. No routing API.
  - **Swappable:** place search sits behind a provider-neutral interface (ADR-012), so it can switch to an India-hosted provider such as Mappls (MapmyIndia) without changing the domain.
- **Exception to ADR-012:** search text and selections go to Google, whose processing is not guaranteed to stay in India. It is accepted, like the messaging apps in ADR-012, because only place names and typed addresses pass through. Guest identities do not. The Place records themselves stay in the database in Mumbai.
- **Considered Options:**
  - *Admin-pinned list only:* slow, and Guests cannot choose new places themselves.
  - *Mappls (MapmyIndia):* India-hosted and keeps to ADR-012, but less familiar to users; kept as the swap-in alternative.
  - *Free text plus a geocoding service:* ambiguous results, and no human check.
- **Consequences:**
  - The Google Maps Platform account needs a card. At this scale, use should stay within India pricing's free monthly caps.
  - **Pin source and refresh (amended, session 4, after checking Google's Service Specific Terms):** Google lets a place ID be kept indefinitely but latitude and longitude for at most 30 consecutive days. So every Place records its pin's source. A **Google pin** keeps its place ID and is re-fetched by a scheduled job every 25 days (a few hundred lookups a month, within the free caps); if a refresh fails the Place becomes Unpinned and is flagged in the Planning Digest, never left with an expired pin. An Admin merely confirming a Google pin does not make it the families' data. A **hand-dropped pin**, including a Google pin an Admin moves by hand, is the families' own data and kept until Closed. At Archived, refreshing stops and Google coordinates are deleted within 30 days.
