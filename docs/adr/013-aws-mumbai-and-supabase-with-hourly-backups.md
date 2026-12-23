# ADR-013: AWS Mumbai + Supabase Postgres, with Hourly Portable Backups

- **Status:** Decided (2026-12-16; amended 2026-12-17: scheduled tasks and Hot Periods; amended 2026-12-17, session 4: production on Supabase Pro from C − 66 until 2 weeks after the last Ceremony; amended 2026-12-18: deployed with OpenTofu, ADR-027; amended 2026-12-23: no reserved concurrency until the Lambda quota is raised)
- **Context:** ADR-012 requires everything that can stay in India to stay in India, with every provider swappable. Email has to be Amazon SES in Mumbai, so an AWS account is needed anyway. Traffic is near zero most days, with bursts when invitations go out and around Ceremonies. The cheapest India-region PostgreSQL is Supabase Free in Mumbai, but it pauses after a week of low database activity, and in 2025 Supabase temporarily could not create or restore projects in Mumbai.
- **Decision:**
  - **Everything except the database runs on AWS, Mumbai (`ap-south-1`):**
    - **API:** FastAPI as a container on **AWS Lambda** (via the Lambda Web Adapter) behind a Function URL. Reserved concurrency is capped (about 20) so a Bulk-send burst cannot exhaust database connections.
    - **Files:** **Amazon S3**. A private bucket holds ID Proofs, tickets, vouchers and invoices, reached only through short-lived presigned URLs (ADR-005). A public bucket holds Ceremony Assets and the static web app, served through **CloudFront**.
    - **Email:** **Amazon SES** for Bulk email and One-Time Codes. Inbound replies go through an SES receipt rule to S3, then a Lambda, into the Triage Inbox (ADR-007).
    - **Domain & DNS:** a new wedding domain (not a subdomain of anyone's business), **registered and hosted on Route 53** in the wedding AWS account, with auto-renew and transfer lock on. All records (SES verification and DKIM, CloudFront at the bare domain via an alias record, the API) are created by script, so switching a provider is a scripted record change. Addresses: `invites@` sends Bulk email, `rsvp@` is the Reply-To feeding the Triage Inbox, and `codes@` sends One-Time Codes, kept apart so a complaint about one stream doesn't hurt the other.
    - **Scheduled tasks:** **EventBridge Scheduler** (free tier: 14 million invocations a month) invokes Lambdas for every recurring job: database backups (hourly), the Planning Digest (6-hourly), Cab Pooling re-drafts, and the post-wedding ID Proof purge. Intervals are settings, not code.
    - **Cold starts are accepted; Hot Periods remove them.** When an Admin creates a Hot Period, the app creates a 5-minute recurring schedule with that period's start and end dates, which keeps one API instance warm. Editing or deleting the Hot Period updates or deletes the schedule. Outside Hot Periods, the RSVP page shell loads instantly from CloudFront and shows a loading state while the API wakes (typically 1–3 s). No provisioned concurrency.
  - **Database: Supabase PostgreSQL, Mumbai, Free plan**, reached through Supabase's connection pooler. Only plain PostgreSQL in schema `public` is used. Supabase Auth, Storage and Realtime are not, so the database can move to any PostgreSQL.
  - **Hourly portable backups** (`ops/db-backup/`): a scheduled Lambda runs `pg_dump` (plain SQL, no owners or privileges, Supabase's own schemas left out) and uploads it, gzipped, to a private S3 bucket in Mumbai.
    - The schedule is configurable (default hourly).
    - Backups are kept 30 days and locked against deletion for 7 (S3 Object Lock).
    - An email alert goes out when a backup fails or none has run for 3 hours.
    - Any backup restores into any PostgreSQL with `psql`.
    - The hourly run also counts as database activity, which helps against the inactivity pause.
  - **Pro for the busy window (amended, session 4):** the production organisation moves to Pro (≈ $25/month, no inactivity pause) the day before the first Bulk send (C − 66, with a Planning Digest reminder at C − 70) and back to Free 2 weeks after the last Ceremony, about $75 in all. Staging stays Free. The hourly backups remain the safety net outside that window.
  - **Escape hatch:** if Supabase pauses and cannot restore, or its Mumbai region is out of capacity, restore the latest backup into a new database (Supabase, RDS or Cloud SQL) and repoint the API's `DATABASE_URL`. Whether to pay for Supabase Pro (no pausing) around the Bulk send is decided before Slice 4 (see BUILD-PLAN).
- **Considered Options:**
  - *Neon (free, scale-to-zero):* no India region; Singapore rejected under ADR-012.
  - *Google Cloud Run + Cloud SQL (≈ $11/month) with SES on AWS:* two clouds holding personal data, two cards.
  - *AWS RDS `db.t4g.micro`, public with forced TLS (≈ $21/month):* simplest single provider. Rejected for now on cost; it remains the first restore target if Supabase fails.
  - *Supabase Pro for the whole period ($25/month):* removes the pause risk but costs the most.
  - *A single India VPS:* cheapest, but one person must patch and run it, including on the wedding days.
- **Consequences:**
  - Two accounts hold personal data, AWS and Supabase, both in Mumbai.
  - Cloudflare R2, Cloudflare Pages, Neon and Resend are no longer in the stack.
  - Losing the database costs at most about an hour of changes.
  - A restore drill should be run once before invitations go out.

**Amendment, 2026-12-23 (#377): production reserves no Lambda concurrency for now.** The account's concurrent-executions quota in Mumbai is too small for any reservation, so an apply that reserves fails. The builder, who is the only user until the increase arrives, chose to go live without it. Until then the account quota itself bounds the API, a backup run can overlap the next, and every function (both Environments) shares the same few slots, so requests can be throttled. **Restore API 20, ops 2 and backup 1 as soon as the quota is raised, and before the first Bulk send:** without the cap a raised quota would let a burst exhaust the database connections.
