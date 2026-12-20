# Ceremony Assets and links (Spec 3.2)

The Ceremony's **Assets & links** section: Ceremony Assets (cards, images, short videos; #178 and later tickets) and **External Links**.

## External Links

**What it does.** At most one **Photo Album** and one **Live Stream** link per Ceremony (#180). Staff store and read them; Specs 4.3 and the Itinerary show them to Guests through the read interface. The app **never fetches, previews or checks** an address.

**Data.** `ceremony_external_links` (migration `0013`, expand-only): `ceremony_id`, `kind` (`photo_album` | `live_stream`, a check constraint), `url`, `set_by`, `set_at`; primary key `(ceremony_id, kind)`, so a second link of a kind replaces the first. The database also checks `https://` and at most 2,000 characters.

**Rules.** `external_links.checked_url`: an absolute `https` address with a host, at most 2,000 characters, no whitespace or control characters; any host. Refusal is `422 invalid_link` and never echoes the value.

**Endpoints** (`external_links.py`), all keyed by a Ceremony id:

| Route | Needs |
| :-- | :-- |
| `GET /api/ceremonies/{id}/external-links` → `{links: {photo_album, live_stream}}` (each `{url, set_by, set_at}` or `null`) | `manage_invitations` or `send_to_circle` (`require_any`) |
| `PUT /api/ceremonies/{id}/external-links/{kind}` body `{"url": "https://…"}` | `manage_invitations` |
| `DELETE /api/ceremonies/{id}/external-links/{kind}` (clearing nothing is fine) | `manage_invitations` |

An unknown Ceremony or kind is `404 not_found`. Coordinators and signed-out callers get the fixed `403` / `401` with no data.

**Read interface.** `external_links.links_by_ceremony(conn, ceremony_ids) -> {ceremony id (text): {kind: address}}` for several Ceremonies at once; a Ceremony with no links is absent. It returns the kind codes (`external_links.KINDS`), never display text: Guest-facing labels belong to the screens that show them (Spec 4.2).

**Access.** These endpoints are **wedding-level**: they take a Ceremony id and no Household id, and hold no Guest data, so no cross-Household path exists. (The cross-Household access catalogue arrives with Spec 2; these three routes belong in it as wedding-level.) A test proves no External Link route path takes a household parameter and that the route inventory passes. A link set through one Ceremony's path never changes another's.

**Logging.** Logger `wedding_api.external_links`: Ceremony id, kind, outcome (`set`, `cleared`, `refused code=…`) and the User id. Never an address; a test exercises every endpoint and checks no address and no Known Seed Guest detail is in the logs.

**Web.** `web/src/ExternalLinks.tsx`, mounted on the Ceremony screen under **Assets & links**: an Admin's form (Set, Clear per kind), an Inviter's read-only view with Copy; Coordinators don't see the section. Screenshot routes `external-links-admin` and `external-links-inviter`.

**Seed.** The Muhurtham gets an invented album and stream address (`*.seed-wedding.invalid`, which never resolves), inserted only if absent, so a re-seed overwrites nothing.

**Tests.** `api/tests/test_external_links.py` (HTTP API on real PostgreSQL: set, replace, clear, refusals, 2,000 limit, no outbound request, access, logs, read interface, seed); `test_migrations.py`; `web/src/ExternalLinks.test.tsx`; `web/e2e/external-links.e2e.ts`.

**Known issues.** None.
