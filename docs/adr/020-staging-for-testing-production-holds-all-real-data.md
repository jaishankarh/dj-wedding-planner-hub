# ADR-020: Staging Is for Testing Only; Production Holds All Real Data

- **Status:** Decided (2026-12-17)
- **Context:** A broken change during the RSVP period would hit hundreds of Households at once, so changes need somewhere to be tried first. But a second copy of the app is a second place for Guests' data to leak from, and SES production access covers the whole AWS account and region, so a test environment could email a real relative.
- **Decision:**
  - **Two environments, both in Mumbai, in the one wedding AWS account:** **staging** and **production**, as separate stacks with name prefixes and separate SSM paths (`/wedding/staging/…`, `/wedding/prod/…`).
  - **Staging is for testing the app only.** It never holds real data: no real Households, Contacts, RSVPs, tickets or ID Proofs, and no copy or restore of a production backup. It runs on a **seed script**: an invented wedding (about 50 Households, every Ceremony Kind, Hotels, Places, Vehicle Types) whose email Contacts are family-mailbox `+tag` addresses.
  - **All real data is entered through production only**: every Household Link, Guest Link, Card QR, Bulk email and staff login that families or Guests use points at production. Staging lives on a `staging.` subdomain, shows a "TEST" banner on every page, is hidden from search engines, and its email sender refuses any recipient outside an allow-list.
  - **Databases:** two Supabase projects. Production sits in its **own Supabase organisation**, because an organisation has one plan, so production can move to Pro without moving staging.
  - **Deployment:** GitHub Actions authenticating to AWS by **OIDC** (no stored keys). Every push to `main` deploys to staging; production deploys from `main` only through a manual workflow approved by the builder or a Tech Deputy (ADR-017).
  - **Migrations:** Alembic, forward-only, **expand then contract**: each migration must still work with the previous API version, so rolling back means redeploying the previous version, never rolling back the database. Migrations run just before the API deploy.
  - **Restore drills** use a real production backup restored into a scratch database that is deleted afterwards (`ops/db-backup/`), never into staging.
- **Considered Options:**
  - *Production only:* simplest and no second copy, but every change is tried on real Guests.
  - *Staging seeded with a copy of production:* realistic, but a second store of personal data and a risk of emailing real relatives.
- **Consequences:** Both Supabase Free projects are used up (one per organisation). Bugs that only show with real data volumes are caught late, so the seed script should be able to generate a few hundred Households.
