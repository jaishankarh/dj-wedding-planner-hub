# Feature notes

One page per feature (usually per spec), named after it, e.g. `household-and-guest-links.md`. Each page covers:

- **What it does**, in glossary terms, and which spec and ADRs it implements;
- **How it works:** data it owns, endpoints, jobs, providers;
- **Permissions and access checks** it relies on;
- **Tests** that prove it, including cross-Household access tests;
- **Known issues and past bugs**, with what fixed them.

## Pages

- [dev-environment.md](dev-environment.md): cloud dev session, API skeleton and health endpoint, migrations, Environment Marker, ops entrypoint.
- [providers.md](providers.md): object storage and email interfaces, their fakes and AWS adapters, the provider registry and its startup refusals; how to add a kind.
- [infrastructure.md](infrastructure.md): the staging and production stacks as OpenTofu modules (registry, storage, functions, CloudFront, email, scheduler, parameters), state and plans on pull requests.
- [backups.md](backups.md): hourly database backups (the OpenTofu backup module, Object Lock bucket, schedule, alarms), the per-stack alerts topic and `ALERT_EMAILS`.
- [logs.md](logs.md): Read logs, the workflow and read-only roles that let agents and the builder read one Environment's scrubbed CloudWatch logs without AWS credentials.
- [deploys.md](deploys.md): the Deploy Plan and the deploy rules (production gate, Forced Deploy, Change Freeze, rollback, Tech Deputy notifications).
- [docs-site.md](docs-site.md): the two strict MkDocs Material builds (staff manuals, everything else), their search indexes, the preview command and tests.
- [web-shell.md](web-shell.md): the web app shell (Environment, Release, API health), `/config.json`, the combined dev run and 390 px screenshots.
- [staff-sign-in.md](staff-sign-in.md): staff email One-Time Code sign-in, Sessions, the `users` table, the dev Super Admin and the sign-in screens.
- [docs-pass.md](docs-pass.md): the Docs Pass (15-minute signed cookie for the docs site), its endpoint, the edge function, contract vectors and key rotation.
- [staging-safety.md](staging-safety.md): staging can't email a real person: the email allow-list guard, `[TEST]` subjects, the TEST/DEV banner, noindex.
- [seed-data.md](seed-data.md): the Seed Wedding: seed steps, staff roster (the contract for Spec 1.1), invented cast, known identities, staging `+tag` emails and refusals.
- [people-and-permissions.md](people-and-permissions.md): the Permission registry, the one access check, route policy and inventory, adding people (Spec 1.1).
- [super-admin-settings.md](super-admin-settings.md): the planning rules (Household Size Cap, Age Group bands, Invitation Quotas), the settings service later specs call, its history (Spec 1.2).
- [super-admin-override.md](super-admin-override.md): Super Admin Override: the Override registry, the lock check, `SUPER_ADMIN_ONLY` routes, lifting, the marker (Spec 1.2).
- [setup-panel.md](setup-panel.md): the Setup Panel shell, its section registry and how to add a Setup section (Spec 3.1).
- [ceremonies.md](ceremonies.md): Ceremonies and Ceremony Kinds, programme order, C, the read interface later specs use (Spec 3.1).
- [translations.md](translations.md): the Catalogue, the translation store, the public bundle, `useT` and `render`, English fallback, the Guest page frame and its lint rules (Spec 4.2).
- [ceremony-assets.md](ceremony-assets.md): Ceremony Assets (uploading a Card, Image or Video straight to the public bucket, checks, permanent addresses) and External Links (Photo Album and Live Stream per Ceremony), and the read interfaces later specs use.
