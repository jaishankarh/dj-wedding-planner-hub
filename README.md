# dj-wedding-planner-hub

Operations, guest logistics, multi-channel invitations (email, WhatsApp, Signal, Telegram, hand delivery, post/courier), RSVP tracking, multi-city travel, accommodation, and cost-splitting platform for an Indian wedding.

## Documentation
- [Agent instructions](AGENTS.md) (also read via `CLAUDE.md`)
- [Base Requirements & Plan](docs/REQUIREMENTS.md)
- [Domain Glossary](docs/GLOSSARY.md)
- [Build Plan & Open Questions](docs/BUILD-PLAN.md)
- **Architecture Decision Records (ADRs):**
  - [ADR-001: Backend & Permission-Based Access](docs/adr/001-backend-and-rbac.md)
  - [ADR-002: Dual-Channel WhatsApp & Media Delivery](docs/adr/002-whatsapp-dual-channel.md) *(superseded by ADR-011)*
  - [ADR-003: Client Platform & Coordinator Offline Sync](docs/adr/003-client-and-offline-sync.md)
  - [ADR-004: Domain Model, Needs-Driven Booking & Side Settlement](docs/adr/004-domain-travel-and-costs.md)
  - [ADR-005: Guest Uploads & ID Proof Security](docs/adr/005-guest-uploads-and-id-security.md)
  - [ADR-006: Guest List Bootstrapping & CSV/Excel Bulk Import](docs/adr/006-guest-list-bulk-import.md)
  - [ADR-007: Off-Link Replies & Triage Inbox](docs/adr/007-whatsapp-inbound-triage.md)
  - [ADR-008: Lump-Sum Vendor Billing & Flexible Expense Linking](docs/adr/008-lump-sum-vendor-billing.md)
  - [ADR-009: Planning Stage — Proposals, Acceptance & Quotas](docs/adr/009-planning-proposals-and-quotas.md)
  - [ADR-010: Generic Card QR with One-Time Code](docs/adr/010-card-qr-with-one-time-code.md)
  - [ADR-011: Channel-Agnostic Invitation Dispatch, Email First](docs/adr/011-channel-agnostic-dispatch-email-first.md)
  - [ADR-012: India Data Residency & Swappable Providers](docs/adr/012-india-data-residency-and-swappable-providers.md)
  - [ADR-013: AWS Mumbai + Supabase Postgres, with Hourly Portable Backups](docs/adr/013-aws-mumbai-and-supabase-with-hourly-backups.md)
  - [ADR-014: Cab Pooling Drafts Cabs, Admins Book Them](docs/adr/014-cab-pooling-plans-never-books.md)
  - [ADR-015: Places from Google Map Search, with Hand-Dropped Pins as Fallback](docs/adr/015-place-search-google-with-manual-pins.md)
  - [ADR-016: Post-Wedding Wind-Down Is Manual](docs/adr/016-manual-wind-down.md)
  - [ADR-017: Tech Deputies & Operational Access](docs/adr/017-tech-deputies-and-operational-access.md)
  - [ADR-018: Headcount Proposals — Explained Rules, Plus AI Inside India](docs/adr/018-headcount-proposals-rules-plus-india-ai.md)
  - [ADR-019: Invitations Can Go Out Before Ceremony Dates Are Fixed](docs/adr/019-invitations-before-ceremony-dates.md)
  - [ADR-020: Staging Is for Testing Only; Production Holds All Real Data](docs/adr/020-staging-for-testing-production-holds-all-real-data.md)
  - [ADR-021: Central Logging and Error Alerts in CloudWatch, Mumbai](docs/adr/021-central-logging-in-cloudwatch-mumbai.md)
  - [ADR-022: Assistance Requests Need Approval; Only the Super Admin Overrides](docs/adr/022-assistance-requests-approval-and-super-admin-override.md)
  - [ADR-023: Per-Guest Diet, Food Needs and Access Needs; Consented Health Notes](docs/adr/023-per-guest-diet-access-needs-and-health-notes.md)
  - [ADR-024: Privacy Notice, Recorded Consent and a Security Baseline](docs/adr/024-privacy-notice-recorded-consent-and-security-baseline.md)
  - [ADR-025: Bills Are Read by AI Inside India Only](docs/adr/025-bill-reading-by-ai-inside-india-only.md)
- **Operations:**
  - [Wedding-Day Runbook](docs/RUNBOOK.md)
  - [Database backups (hourly `pg_dump` to S3)](ops/db-backup/README.md)
