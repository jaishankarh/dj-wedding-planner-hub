# ADR-026: The Docs Site Runs on CloudFront Behind the Staff Login, Built from Markdown

- **Status:** Decided (2026-12-18); amended 2026-12-18 by [ADR-028](028-server-side-staff-sessions-and-short-docs-pass.md): the cookie the edge checks is a 15-minute Docs Pass, not the staff session cookie; the docs are built twice (manuals and full); production docs publish with Deploy production, not on every push to `main`
- **Context:** The docs (user manuals, developer manual, runbook, ADRs) should read as a website, from a phone, so another developer or a family helper can take over. GitHub Pages on a private personal repo is either unavailable (Free) or public to anyone (Pro); private Pages need an organisation on GitHub Enterprise Cloud. The docs include the runbook and the security design, so they must not be public.
- **Decision:**
  1. **Markdown in `docs/` is the only source.** The website is generated from it by GitHub Actions with **MkDocs Material** (search, mobile layout, Mermaid diagrams) on every push to `main`. HTML is never committed, so the two can't drift.
  2. **Hosted in Mumbai** in a private S3 bucket behind CloudFront at `docs.<domain>`, like the app (ADR-013).
  3. **Behind the app's own staff login.** A CloudFront Function checks the signed staff session cookie the app sets for the wedding domain; without one, the reader is sent to the app's login page. No second password.
  4. **Two areas:** `manuals/` for anyone with a staff login; everything else (developer manual, runbook, ADRs, requirements, build plan) only for the Super Admin and holders of the **View Developer Docs** Permission, which the Super Admin grants (e.g. to the Tech Deputies).
  5. **Guests never use it.** Their help stays inside the app, translated.
- **Considered Options:**
  - *GitHub Pages:* public on this account's plans; rejected.
  - *Committing both Markdown and HTML:* the copies drift; rejected in favour of generating HTML.
  - *CloudFront with a shared Basic Auth password:* a password to share, rotate and leak; rejected in favour of the staff login.
  - *Reading Markdown on GitHub only:* works, but only for people with repo access, and not for family helpers.
- **Consequences:** The staff session cookie must be scoped to the wedding domain and signed with a key the CloudFront Function can check. A Tech Deputy without a staff login gets one with View Developer Docs. The site goes when the app is Closed (ADR-016).
