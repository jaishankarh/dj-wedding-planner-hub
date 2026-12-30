# Feature notes

One page per feature (usually per spec), named after it, e.g. `household-and-guest-links.md`. Each page covers:

- **What it does**, in glossary terms, and which spec and ADRs it implements;
- **How it works:** data it owns, endpoints, jobs, providers;
- **Permissions and access checks** it relies on;
- **Tests** that prove it, including cross-Household access tests;
- **Known issues and past bugs**, with what fixed them.

## Pages

- [dev-environment.md](dev-environment.md): cloud dev session, API skeleton and health endpoint, migrations, Environment Marker, ops entrypoint.
- [providers.md](providers.md): object storage, email and sealed data interfaces, their fakes and AWS adapters, the storage purpose, the provider registry and its startup refusals; how to add a kind.
- [infrastructure.md](infrastructure.md): the staging and production stacks as OpenTofu modules (registry, storage, keys, functions, CloudFront, email, scheduler, parameters, backups, alerts), state and plans on pull requests.
- [security-baseline.md](security-baseline.md): Spec 0.2's security controls: Keys (the ID Proofs and Health Notes KMS keys and who can use them) and least privilege (the `wedding_app` and `wedding_migrator` database roles, the start-up role check, IAM policy tests) and Scans (dependency, image and secret scans as required checks, Accepted Findings, canaries).
- [backups.md](backups.md): hourly database backups (the OpenTofu backup module, Object Lock bucket, schedule, alarms), the per-stack alerts topic and `ALERT_EMAILS`.
- [logs.md](logs.md): Read logs, the workflow and read-only roles that let agents and the builder read one Environment's scrubbed CloudWatch logs without AWS credentials.
- [deploys.md](deploys.md): the Deploy Plan and the deploy rules (production gate, Forced Deploy, Change Freeze, rollback, Tech Deputy notifications).
- [docs-site.md](docs-site.md): the two strict MkDocs Material builds (staff manuals, everything else), their search indexes, the preview command and tests.
- [web-shell.md](web-shell.md): the web app shell (Environment, Release, API health), `/config.json`, the Installable Web App (manifest, service worker, Update banner, This phone), the combined dev run and 390 px screenshots.
- [staff-sign-in.md](staff-sign-in.md): staff email One-Time Code sign-in, Sessions, the `users` table, the dev Super Admin and the sign-in screens.
- [docs-pass.md](docs-pass.md): the Docs Pass (15-minute signed cookie for the docs site), its endpoint, the edge function, contract vectors and key rotation.
- [sending-account.md](sending-account.md): the Sending Account module (`submit`), the Email record, Settings → Email, how other specs send email (Spec 4.5).
- [staging-safety.md](staging-safety.md): staging can't email a real person: the email allow-list guard, `[TEST]` subjects, the TEST/DEV banner, noindex.
- [public-pages.md](public-pages.md): the signed-out home and privacy pages, and the public contact address (#378).
- [seed-data.md](seed-data.md): the Seed Wedding: seed steps, staff roster (the contract for Spec 1.1), invented cast, known identities, staging `+tag` emails and refusals.
- [logging-and-alarms.md](logging-and-alarms.md): the one logging module (JSON lines, field kinds, the pattern net), Request IDs from browser to API to the ops function, the request line, the suite-wide no-seed-person test.
- [rsvp.md](rsvp.md): the link pages and the RSVP (Spec 4.3): `GET /api/link/home`, and answer routes.
- [privacy-and-consent.md](privacy-and-consent.md): the Privacy Notice on every link, the privacy gate, the Consent module and versioned wordings (Spec 4.1).
- [magic-links.md](magic-links.md): the one Magic Link check (tokens, `magic_links`, the `link_scope` dependency, `GET /api/link`), the cross-Household test catalogue and how later specs add entries, `wedding-ops issue-link`, the `/h` and `/g` landing.
- [people-and-permissions.md](people-and-permissions.md): the Permission registry, the one access check, route policy and inventory, adding people (Spec 1.1).
- [bulk-import.md](bulk-import.md): Bulk Import (Spec 2.3): CSV upload, preview and apply: the sheet reader, mapper, normalizer, matcher, planner and applier, the Import Batch tables, the endpoints, the limits.
- [households.md](households.md): Households and their Guests (Spec 2.1): the Households module (the only writer), the data model with Contacts, the endpoints, the Household history, the screens.
- [health-notes.md](health-notes.md): Health Notes (Spec 2.4): the Health Notes module (the only code that touches them), sealing with the Health Notes key, the minimal Consent store, the view log, deletion with the Guest.
- [proposals-and-circles.md](proposals-and-circles.md): Household reach in the one staff access check (`may(..., household=)`, `reach()`, `require_household`), planning status and Proposers, the staff cross-Household catalogue; later Proposals, the Acceptance Queue, Quotas, merging and Circles (Spec 2.2).
- [super-admin-settings.md](super-admin-settings.md): the planning rules (Household Size Cap, Age Group bands, Invitation Quotas), the settings service later specs call, its history (Spec 1.2).
- [super-admin-override.md](super-admin-override.md): Super Admin Override: the Override registry, the lock check, `SUPER_ADMIN_ONLY` routes, lifting, the marker (Spec 1.2).
- [setup-panel.md](setup-panel.md): the Setup Panel shell, its section registry and how to add a Setup section (Spec 3.1).
- [invitations.md](invitations.md): Household Invitations and the Invitation resolver (`invited_ceremonies`, `household_invitations`, `invited_guests`, `invited_households`), how later specs call it (Spec 3.3).
- [headcounts.md](headcounts.md): Headcounts (Spec 6c.1): Headcount Items, the counting rules behind Confirmed and Maximum, plates, routes and access.
- [ceremonies.md](ceremonies.md): Ceremonies and Ceremony Kinds, programme order, C, the read interface later specs use (Spec 3.1).
- [invitation-dispatch.md](invitation-dispatch.md): the Dispatch log and Personal sends (Spec 4.4): the Dispatch module later specs write through, Invitation status, the Invitation Message, the `mailto:` link and the on-device outbox.
- [triage-inbox.md](triage-inbox.md): the Triage Inbox (Spec 5.3): the inbound email provider, the Triage module filing Replies and matching them to a Household, Handle Replies, the `/api/replies` routes, the dev Receive an email form.
- [card-qr.md](card-qr.md): the Card QR (Spec 5.1): the Help Number (setting, history, the public read and the "link not found" line) and the Card QR artwork for the printer; the `/card` page and its codes as they land.
- [hot-periods.md](hot-periods.md): Hot Periods and warm pings (Spec 4.5): the module, the reconcile rule and *not in place*, the scheduler provider, the `/events` warm ping, the IAM.
- [places-and-availability.md](places-and-availability.md): Places (the only writer, pin source, the Unpinned queue, merge and its reference hook, the place picker, routes) and the Availability sections that follow it (Spec 6.1).
- [bill-reading.md](bill-reading.md): the Bill Reader provider (Spec 7.2): fake and Bedrock India adapter with no fallback, the fixed prompt and parser, file caps, IAM and the region guard, costs, the log line.
- [translations.md](translations.md): the Catalogue, the translation store, the public bundle, `useT` and `render`, English fallback, the Guest page frame and its lint rules (Spec 4.2).
- [ceremony-assets.md](ceremony-assets.md): Ceremony Assets (uploading a Card, Image or Video straight to the public bucket, checks, permanent addresses) and External Links (Photo Album and Live Stream per Ceremony), and the read interfaces later specs use.
