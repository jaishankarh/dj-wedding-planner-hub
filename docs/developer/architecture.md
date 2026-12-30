# Architecture

How the app is put together and where everything runs. For why, see the ADRs linked below; for wedding-day operations, see [RUNBOOK.md](../RUNBOOK.md).

**Live diagram (whiteboard, editable):** [Wedding Planner Hub architecture](https://claude.ai/artifact/A6YfBdw5WrY9NTY4uWSaCd). The diagram below is the same picture as text, so it stays in the repo and changes with the code.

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

## The pieces

| Piece | What it does | Decision |
| :-- | :-- | :-- |
| CloudFront + S3 public bucket | Serves the React web app and Ceremony Assets; the API under `/api` on the same address. The web app reads `/config.json` (Environment, Release, API base), written by the deploy, so one build serves every Environment; see [web-shell](features/web-shell.md) | [ADR-013](../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md) |
| API Lambda | FastAPI in a container (Lambda Web Adapter); every staff request goes through one access check (Role defaults plus grants, every route declaring its Permission: [people and permissions](features/people-and-permissions.md)); staff sign in with an email One-Time Code and get a server-side Session, which also earns the Docs Pass ([staff sign-in](features/staff-sign-in.md), [Docs Pass](features/docs-pass.md)); settings from environment variables plus SSM `/wedding/<env>/` at cold start; public `/api/health`; reaches S3, SES and KMS only through provider interfaces chosen by the provider registry, which refuses fakes outside dev ([providers](features/providers.md)) | [ADR-001](../adr/001-backend-and-rbac.md), [ADR-024](../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) |
| Ops Lambda | Same image as the API; runs `migrate`, `seed`, `reset-and-seed`, `ensure-super-admin`, `sign-out-person`, `send-queue`, `email-event` (SES delivery status) and `triage-inbound` (mail received on the Wedding domain) (the Email Queue worker: hands queued email over every 5 minutes, [sending-account](features/sending-account.md#the-email-queue-and-the-daily-budget); `seed` and `reset-and-seed` refuse unless the Environment Marker agrees) with the migrator credential, which the API doesn't hold. Code in `api/`, see [dev-environment](features/dev-environment.md) | [ADR-020](../adr/020-staging-for-testing-production-holds-all-real-data.md) |
| Job Lambdas + EventBridge Scheduler | The Email Queue worker (every 5 minutes, on the Ops Lambda), Planning Digest, daily Guest Notice email, Cab Pooling and Room Drafting re-drafts, Google pin refresh, warm pings in Hot Periods | [ADR-013](../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md), [ADR-014](../adr/014-cab-pooling-plans-never-books.md), [ADR-015](../adr/015-place-search-google-with-manual-pins.md) |
| Supabase Postgres (Mumbai) | All wedding records; production on Pro from C − 66 | [ADR-013](../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md) |
| S3 private bucket + KMS | ID Proofs, tickets, vouchers, invoices. ID Proofs are written with their own KMS key, and Health Notes are sealed with theirs; only the API role can use either ([security baseline → Keys](features/security-baseline.md#keys)) | [ADR-005](../adr/005-guest-uploads-and-id-security.md), [ADR-024](../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) |
| Backup Lambda + backup bucket | Hourly portable `pg_dump`, Object Lock | [`ops/db-backup`](https://github.com/jaishankarh/dj-wedding-planner-hub/blob/main/ops/db-backup/README.md) |
| Gmail API | The Gmail account as a Sending Account (`gmail.send` only, OAuth with PKCE, refresh token in one SSM parameter, [sending account](features/sending-account.md)); chosen by the Super Admin instead of SES | [ADR-029](../adr/029-email-sending-account-domain-or-gmail.md) |
| Amazon SES | Bulk email, One-Time Codes, Guest Notices; receives replies to the Wedding domain: the account's one active receipt rule set (bootstrap) stores each message in the environment's inbound bucket and invokes the Ops Lambda's `triage-inbound` job ([triage inbox](features/triage-inbox.md#receiving-on-the-wedding-domain-289)) | [ADR-011](../adr/011-channel-agnostic-dispatch-email-first.md) |
| Bedrock (India profile) | Headcount suggestions from de-identified aggregates (optionally a global profile, outside India, when India's is unavailable and the Super Admin has switched that on; off by default); Bill Reading (India only) | [ADR-018](../adr/018-headcount-proposals-rules-plus-india-ai.md), [ADR-025](../adr/025-bill-reading-by-ai-inside-india-only.md) |
| CloudWatch | Central, scrubbed logs and alarms | [ADR-021](../adr/021-central-logging-in-cloudwatch-mumbai.md) |
| Google Maps, Google Translation, messaging apps | Outside India, along with the optional global Bedrock profile for Headcount aggregates (above); none keeps Guest records | [ADR-012](../adr/012-india-data-residency-and-swappable-providers.md) |
| OpenTofu (`infra/`) | Defines both stacks; encrypted state in S3 Mumbai | [ADR-027](../adr/027-infrastructure-as-code-with-opentofu.md) |
| Bootstrap (`infra/bootstrap`) and deploy roles | Applied once by hand from CloudShell: the state bucket and its KMS key, the GitHub OIDC provider, and three roles. The plan role is read-only, for pull requests. The staging role is trusted only by the staging workflows and limited to `wedding-staging-*`. The production role is trusted only by **Deploy production** on `main`. See [getting-started.md](getting-started.md#bootstrap-the-aws-account) | [ADR-027](../adr/027-infrastructure-as-code-with-opentofu.md), [ADR-020](../adr/020-staging-for-testing-production-holds-all-real-data.md) |
| Docs site | Manuals and developer docs, generated from Markdown, private S3 + CloudFront; an edge function checks the 15-minute Docs Pass the app issues to signed-in staff ([hosting](features/docs-site.md#hosting)) | [ADR-026](../adr/026-docs-site-on-cloudfront-behind-staff-login.md) |
| Cloud sessions, GitHub Actions, staging | Build, test and deploy with seed data only; a session sets itself up with `scripts/dev/setup.sh` and the session-start hook ([dev-environment](features/dev-environment.md)); fake storage and email keep everything on local disk, with a dev outbox page ([providers](features/providers.md)) | [ADR-020](../adr/020-staging-for-testing-production-holds-all-real-data.md) |

_Keep this page true: when a change adds, removes or moves a piece, update the diagram and table in the same change (and the whiteboard if you can)._
