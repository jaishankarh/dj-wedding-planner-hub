# dj-wedding-planner-hub

Operations, guest logistics, multi-channel invitations (email, WhatsApp, Signal, Telegram, hand delivery, post/courier), RSVP tracking, multi-city travel, accommodation, and cost-splitting platform for an Indian wedding.

## Architecture

All real Guest data stays in Mumbai: the app on AWS (`ap-south-1`) and the database on Supabase. (De-identified Headcount counts may go to a model outside India, only if the Super Admin switches that on.) Details and the decision behind each piece: [docs/developer/architecture.md](docs/developer/architecture.md). Editable version: [architecture whiteboard](https://claude.ai/artifact/A6YfBdw5WrY9NTY4uWSaCd).

```mermaid
flowchart LR
  subgraph People
    G["Guests<br/>phone browser: Household Link, Guest Link, Card QR"]
    S["Admins, Inviters, Coordinators<br/>Installable Web App on phones:<br/>service worker (app shell only), IndexedDB"]
    V["Hotels, drivers, caterers<br/>no login: ID packs, Driver Sheets, Headcounts"]
  end

  subgraph AWS["AWS Mumbai (ap-south-1)"]
    CF["CloudFront<br/>web app + Ceremony Assets"]
    S3P[("S3 public bucket<br/>static app, cards, videos")]
    DOCS["Docs site<br/>docs.domain: private S3 + CloudFront,<br/>edge function checks the Docs Pass"]
    API["API Lambda<br/>FastAPI container, one access check<br/>staff sign-in: server-side Sessions, issues the Docs Pass<br/>settings from SSM at cold start"]
    OPS["Ops Lambda<br/>same image: migrate, seed, reset-and-seed,<br/>ensure-super-admin, sign-out-person, send-queue<br/>holds the migrator credential"]
    JOBS["EventBridge Scheduler → job Lambdas<br/>Email Queue worker every 5 min (Ops Lambda), Digest, Guest Notice emails,<br/>re-drafts, pin refresh; one schedule per Hot Period pings the API"]
    INB["SES receipt rules (one active set)<br/>rsvp@ invites@ updates@, spam and virus scan"]
    S3IN[("S3 inbound bucket + KMS<br/>raw mail, 30 days")]
    BK["Backup Lambda<br/>hourly pg_dump, its own image per Release;<br/>also before every production migration"]
    ALR["SNS alerts topic, one per stack<br/>emails the builder + every Tech Deputy"]
    R53["Route 53<br/>thedjwedding.com DNS<br/>(registered at GoDaddy)"]
    ECR["ECR, one repository per environment<br/>app container images"]
    SES["Amazon SES<br/>invites@ rsvp@ codes@ updates@"]
    GMAIL["Gmail API<br/>the wedding Gmail address, send-only grant<br/>refresh token in SSM"]
    BR["Bedrock, India profile<br/>Headcount aggregates; Bill Reading"]
    CW["CloudWatch Logs + alarms<br/>scrubbed at source"]
    SSM["SSM Parameter Store<br/>secrets"]
    TFS[("OpenTofu state<br/>S3 + KMS, one file per stack")]
    ROLES["Deploy roles via GitHub OIDC<br/>plan, staging, production"]
  end

  subgraph Data["Real personal data (Mumbai)"]
    DB[("Supabase Postgres<br/>production records, staff Users and Sessions")]
    S3X[("S3 private bucket + KMS<br/>ID Proofs, tickets, vouchers, invoices")]
    S3B[("S3 backup bucket<br/>30 days, Object Lock 7 days")]
  end

  subgraph Outside["Outside India: no Guest records kept"]
    GM["Google Maps Platform<br/>place search, pin refresh"]
    GT["Google Cloud Translation<br/>fixed text only"]
    MSG["WhatsApp, Signal, Telegram<br/>sender's own app"]
    BRG["Bedrock, global profile (optional)<br/>Headcount aggregates only<br/>off unless the Super Admin allows it"]
  end

  G --> CF
  S --> CF
  CF --> S3P
  S --> DOCS
  DOCS -. "no valid Docs Pass: back to sign in" .-> API
  API -. "15-minute Docs Pass from the live Session" .-> DOCS
  CF --> API
  API --> DB
  OPS -->|migrations| DB
  API --> S3X
  JOBS --> DB
  JOBS -->|"warm ping every 5 min in a Hot Period"| API
  API --> SES
  JOBS --> SES
  API -. "Gmail Sending Account" .-> GMAIL
  JOBS -. "queued email on Gmail" .-> GMAIL
  SES -->|"mail received (MX in Route 53)"| INB
  INB -->|store| S3IN
  INB -->|"invoke: triage-inbound"| OPS
  S3IN --> OPS
  OPS -->|"Replies, Triage Inbox"| DB
  OPS -->|"Reply attachments"| S3X
  SES -->|"delivery, bounce, complaint, unsubscribe events (EventBridge rule)"| OPS
  API --> BR
  API -. "only if switched on and India's profile is unavailable" .-> BRG
  API --> GM
  BK --> DB
  BK --> S3B
  CW -->|"alarms: backup failed, none for 3 hours"| ALR
  S -. Personal mode .-> MSG

  subgraph Build["Build & deploy: seed data only"]
    CC["Claude Code cloud sessions<br/>setup script + session-start hook: Postgres 16, API, fake providers, phone screenshots"]
    GH["GitHub<br/>repo, issues, GitHub app"]
    GA["GitHub Actions<br/>tests + security scans, OIDC to AWS"]
    STG["Staging stack<br/>seed data, staging.domain"]
  end
  CC --> GH --> GA
  GA -->|OIDC: named workflow + ref| ROLES
  ROLES --> TFS
  GA --> STG
  GA -->|Deploy production| AWS
  GA -->|"build + publish docs<br/>(staging on push, production with Deploy production)"| DOCS
```

## Documentation
- **[Start here: docs/README.md](docs/README.md)**: user manuals per Role, developer manual, runbook, changelog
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
  - [ADR-026: The Docs Site Runs on CloudFront Behind the Staff Login](docs/adr/026-docs-site-on-cloudfront-behind-staff-login.md)
  - [ADR-027: Infrastructure as Code with OpenTofu](docs/adr/027-infrastructure-as-code-with-opentofu.md)
- **Operations:**
  - [Wedding-Day Runbook](docs/RUNBOOK.md)
  - [Database backups (hourly `pg_dump` to S3)](ops/db-backup/README.md)
