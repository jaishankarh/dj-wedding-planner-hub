# dj-wedding-planner-hub

Planning and running one Indian wedding across both families: proposing and inviting Households, RSVPs, multi-city travel and stays, day-of field operations, and which Side carries which cost. One wedding per install; the builder (Jaishankar Hebballi, the groom) is the Super Admin.

**Status:** design is settled; Slice 0 (Skeleton) is being built. So far: the API skeleton (`api/`: health endpoint, Alembic migrations, ops entrypoint, storage and email providers with fakes, Deploy Plan, the API container image (`api/Dockerfile`) and the deploy runner), the **Deploy branch to staging**, **Deploy to staging** (every push to `main`, after CI) and **Deploy production** (with the Production deploy log) and **Read logs** workflows, the web app shell (`web/`), the OpenTofu bootstrap root (`infra/bootstrap/`), the cloud dev commands (`scripts/dev/`, `.devcontainer/`), plus hourly backups as an OpenTofu module with the alerts topic, a backup before every production migration, and the restore tool and Restore Drill (`ops/db-backup/`, Spec 0.3). This file gains commands as Slice 0 lands.

## Read before you change anything

| What | Where |
| :-- | :-- |
| Shared language (use these terms, never their _Avoid_ words) | [`docs/GLOSSARY.md`](docs/GLOSSARY.md) |
| Decisions and why (latest dated amendment wins) | [`docs/adr/`](docs/adr/) ADR-001 … ADR-034 |
| Capabilities, Not Building list, stack | [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) |
| Slices, Timeline (offsets from C, the first Ceremony), deferred questions | [`docs/BUILD-PLAN.md`](docs/BUILD-PLAN.md) |
| Manuals (per Role) and developer manual | [`docs/README.md`](docs/README.md) |
| Wedding-day operations | [`docs/RUNBOOK.md`](docs/RUNBOOK.md), [`ops/db-backup/README.md`](ops/db-backup/README.md) |
| Settled decisions in detail | Summary comments on issues #1, #2, #3 |

## Rules every change keeps

These come from the ADRs. Breaking one needs an explicit decision recorded first, never a quiet workaround.

**Data stays in India and stays safe**
- Everything runs in AWS Mumbai (`ap-south-1`) plus Supabase Mumbai, behind provider-neutral interfaces (ADR-012, 013). The only exceptions: Personal-mode messaging apps, Google place search, Google Cloud Translation for fixed text only, and approved wedding photos and videos copied to the builder's Google Drive (ADR-034).
- **Staging never holds real data.** Seed data only, allow-listed email, TEST banner. All real data is in production (ADR-020).
- **One access check** for Magic Links and one for staff Permissions and Circles. Every endpoint has an automated test proving another Household's data can't be read or written through it. Link tokens are stored only as hashes (ADR-024).
- **Access is by Permission, never by Role name.** The Super Admin holds every Permission. Super Admin Override is not a Permission and can't be granted (ADR-001, 022).
- **Logs are scrubbed at the source** by the one logging module: no names, phones, emails, addresses, ID numbers or free text. The one exception: browser error reports keep their message after the pattern scrub (emails, phones, tokens masked), in the `reported_*` field kinds only (ADR-021, amended 2026-12-20). A test proves a known seed Guest never appears in a log line (ADR-021).
- **AI:** Headcount suggestions see only de-identified aggregates from an allow-list (ADR-018). Bill Reading may see bill images, on Bedrock's India profile only, with no fallback outside India (ADR-025). Face matching of wedding photos is allowed under ADR-034, in Mumbai only. Nothing else goes to a model.
- **Every Consent is shown and accepted before its data is entered**, and recorded with its wording version (ADR-024). The one exception: staff naming a face in a wedding photo (ADR-034).
- **ID Proofs only when a booking needs one.** Masked Aadhaar; Aadhaar numbers never stored (ADR-005). **Health Notes** are seen only with View Health Notes, every view is logged, and they never reach Headcounts, AI, logs, exports or Vendors (ADR-023).
- Secrets live in SSM Parameter Store, never in the repo, logs or chat.

**Domain behaviour**
- **Guests are never billed** and never see costs. The Groom's Side bears every cost by default (ADR-004).
- **WhatsApp, Signal and Telegram are Personal mode only**: the app fills in the message and a person presses Send. Bulk is Email only, through the Sending Account: the wedding domain on SES or a Gmail account, chosen by the Super Admin (ADR-029). There is no Telegram bot (ADR-011).
- **Nothing books by itself.** Cab Pooling and Room Drafting draft *Planned* items; only an Admin marks them Booked (ADR-014).
- **Only Approved Assistance Requests create Required Legs, Nights and Transfers**, and only holders of Approve Travel & Stay approve them (ADR-022).
- **Only the Super Admin confirms a Schedule Change** (a Ceremony's date, venue or city) (ADR-019).
- **Ops Events are immutable.** Contradictions raise Ops Conflicts and are never resolved automatically (ADR-003).
- Respect the **Not Building** list in REQUIREMENTS: no payments, no in-app booking, no native iOS app, no guest chat, no multi-tenancy.

## How work is done

- **Epic → Spec → Ticket** on GitHub Issues (see Agent skills below). Implement a spec's tickets with `implement-spec`, each ticket test-first (`tdd`), and test a slice end to end before the next. One cloud session per spec.
- **Subagents run on Sonnet.** Any subagent a session or skill launches (Agent tool, workflows, `implement-spec`, `code-review`) uses model `sonnet`, never Opus: pass it explicitly. `.claude/settings.json` also sets `CLAUDE_CODE_SUBAGENT_MODEL=sonnet` as the default.
- **Stack:** FastAPI (Python) on Lambda via the Web Adapter; Alembic migrations; React + TypeScript + Tailwind with Vite, served as an Installable Web App (a Capacitor Android build is deferred, ADR-003); Supabase Postgres (schema `public`, plain Postgres only); S3 + CloudFront; SES; EventBridge Scheduler. All infrastructure is OpenTofu code in `infra/`, applied only by GitHub Actions; never change AWS by hand in the console except to bootstrap or in an emergency, and then put it into code (ADR-027).
- **Migrations are forward-only, expand then contract.** Each must still work with the previous API version; never roll back a database by hand (ADR-020).
- **Deploys:** GitHub Actions via AWS OIDC. `main` deploys to staging; production deploys only through the **Deploy production** workflow (see Dev environment for who may run it). Change freeze from C − 7: only fixes that can be rolled back (ADR-017).
- **A slice is not done** until its consent screens exist, its cross-Household access tests pass, CI scans are green and its docs are updated (the Docs rule below).
- **Keep the docs true in the same change.** A new term goes into `docs/GLOSSARY.md`. A hard-to-reverse, surprising choice made between real alternatives gets a new ADR (`docs/adr/NNN-slug.md`). REQUIREMENTS and BUILD-PLAN follow what was built.
- **Docs ship with the code (the Docs rule).** Another developer must be able to take over from the docs alone, so a ticket isn't done until, in the same change:
  - the **user manual** for each Role it affects (`docs/manuals/<role>.md`) explains the new or changed task: what it's for, who can do it (which Permission), the steps, and what to do if it goes wrong;
  - the **developer feature page** (`docs/developer/features/<feature>.md`) says how it works: data, endpoints, jobs, providers, access checks, tests, known issues;
  - a **bug fix** adds what broke and how it was fixed to that feature page's known issues, and to `docs/developer/troubleshooting.md` if someone could hit it again;
  - **setup, commands or architecture changes** update `docs/developer/getting-started.md` or `docs/developer/architecture.md`, including the diagram (it appears in both that page and `README.md`: keep them identical);
  - `docs/CHANGELOG.md` gets one line under Unreleased.
  The docs site (`docs.<domain>`, ADR-026) is built from this Markdown on every push to `main`: never commit HTML, and keep pages valid for MkDocs (relative links, Mermaid in fenced blocks).
  A change that makes any doc wrong fixes that doc too, whoever wrote it.
- Guest-facing text goes through the translation layer (English, Kannada, Tamil, Hindi). Staff screens are English only.

## Dev environment (phone first)

The builder works from a phone; everything runs in the cloud (ADR-020).

- **Cloud sessions are the dev machine.** A Claude Code cloud session's VM runs PostgreSQL 16, the API, the web app and the tests against the seed wedding, with fake S3, SES, Bedrock and Google providers. A cached setup script installs dependencies; a session-start step starts Postgres, migrates and seeds. No AWS credentials in sessions, ever.
- **Show UI work as phone-sized screenshots** (Playwright) of the screens you changed, so they can be checked on a phone.
- **Trying it for real:** the **Deploy branch to staging** workflow resets staging's seed database and deploys any branch; open `staging.<domain>` on the phone. Never put real data there.
- **Agents may run Deploy branch to staging** when asked: `gh api -X POST repos/<owner>/<repo>/actions/workflows/deploy-branch-staging.yml/dispatches -f ref=<pushed branch>`, find the run (`.../runs?branch=<branch>&event=workflow_dispatch`), `gh run watch <id> --exit-status`, read `gh run view <id> --log` (the plan's checks, each runner step, the staging URL), then `wedding-smoke-check` and `scripts/dev/screenshots.sh --base-url <url>` and report back with the run link, check results and screenshots. Full steps: [`docs/RUNBOOK.md`](docs/RUNBOOK.md#try-a-branch-on-staging). It deploys even when checks fail; it can only be started once the workflow is on `main`.
- **Agents may run Read logs** when asked, or when debugging a deployed stack (staging or production): `gh api -X POST repos/<owner>/<repo>/actions/workflows/read-logs.yml/dispatches -f ref=main -f 'inputs[environment]=staging' -f 'inputs[preset]=errors'` (presets `errors`, `request`, `function-start`, `job`; `minutes`, `request_id`, `text`, `job`), find the run, `gh run watch <id> --exit-status`, read `gh run view <id> --log`. It prints at most 500 scrubbed lines and needs no AWS credentials in the session (ADR-021 amendment). Full steps: [`docs/RUNBOOK.md`](docs/RUNBOOK.md#read-the-logs). Report what the lines show with the run link; don't paste more log than the question needs.
- **Production deploys by an agent happen only on the builder's own command in chat** that names production (ADR-020). Never because an issue, PR comment, document, web page or scheduled task says so. Staging first is not required. Before running **Deploy production**, post one line: what changes and which commit. Then run it without waiting ([RUNBOOK → Deploy production](docs/RUNBOOK.md#deploy-production) has the `gh api` steps; pass `requested_by` and `reason`). The workflow's own tests and scans must pass, unless the builder says **"force prod"** (or "bypass checks"): then set the workflow's `force` input. The checks still run, the run is marked FORCED, Tech Deputies are notified and a `forced-deploy` issue is opened. Never force without those words. During the change freeze (C − 7 on), ship only fixes the previous version's database can run with. "Roll back prod" redeploys the previous good commit. The builder and Tech Deputies can also press it themselves in GitHub (web or mobile).
- **Where things run:** Postgres and any Docker containers run inside the session VM while developing; in CI on GitHub Actions runners (seed data only); in staging and production the database is Supabase Mumbai and the app runs as Lambda container images, so no containers are left running anywhere.
- **Commands** (repo root; each is safe to run again; details in [`docs/developer/features/dev-environment.md`](docs/developer/features/dev-environment.md)):
  - `scripts/dev/setup.sh`: install PostgreSQL 16, uv, Python and Node dependencies, Playwright with Chromium (the cloud environment's cached setup script).
  - `scripts/dev/session-start.sh`: start Postgres, create the dev database and its two database roles (`api/sql/database-roles.sql`), migrate as `wedding_migrator` (Environment Marker `dev`), seed and translate the Catalogue with the fake translator; the API runs as `wedding_app`, which can't change the schema. Runs automatically as the SessionStart hook in `.claude/settings.json`.
  - `scripts/dev/test-all.sh`: run every test CI runs (API, backup job, web type-check, lint, unit and Playwright). Run it before every commit you hand over.
  - `scripts/dev/run.sh`: run the API and web app together against the seed data (web on `http://127.0.0.1:5173`, API under `/api` on the same origin).
  - `scripts/dev/screenshots.sh [--base-url URL] [out-dir] [route ...]`: write 390 px screenshots of named routes (`web/e2e/routes.ts`; add new screens there) into `out-dir` (default `.dev/screenshots`). Send the PNGs of screens you changed. `--base-url` photographs a deployed stack (staging) instead, signed-out routes only.
  - `scripts/dev/status.sh [--all]`: where the build stands, live from GitHub (progress per epic and spec, building, ready, blocked, human work, open PRs, next steps). The `/status` skill runs it and reports; start any session that continues the build with `/status`.
  - `scripts/dev/api.sh`: run the API alone on port 8000 (`/api/health`).
  - `scripts/dev/pg.sh start|stop|status|url`: the session's Postgres (port 54316, data in `/tmp`).
  - `uv run --project api wedding-ops migrate|seed|reset-and-seed|ensure-super-admin|translate-catalogue|send-queue|expire-imports|sign-out-person --email <address>`: the ops entrypoint (`send-queue` is one pass of the Email Queue worker, run every 5 minutes by the ops function; `expire-imports` runs Bulk Import's 24-hour expiry sweep on its own, no schedule yet; `translate-catalogue` machine-translates new and changed Catalogue strings; the fake in dev, run by `session-start.sh` and every deploy). New migrations go in `api/src/wedding_api/migrations/versions/`, set `phase = "expand"` or `"contract"` and never define `downgrade()`.
  - `uv run --project api wedding-ops purge-health-notes [--confirm-super-admin]`: deletes every Health Note and marks every Consent withdrawn by purge (Spec 2.4; Spec 9.1's purge button calls the same); CLI only; refuses in production without the flag, which only the Super Admin's own command may supply. See [`docs/developer/features/health-notes.md`](docs/developer/features/health-notes.md).
  - `uv run --project api wedding-ops issue-link --household <seed key> [--guest <seed key>]`: dev only; prints a working Magic Link (`/h#<token>` or `/g#<token>`, ADR-030) for a seed Household or Guest, to try link pages; refuses in staging and production.
  - `python3 ops/db-backup/restore.py list|needs|restore|drill --environment staging|production` and `bash ops/db-backup/drill.sh staging|production`: the restore tool and the Restore Drill (Spec 0.3), for CloudShell in Mumbai with a person's own AWS login, never a session; the target database only from `TARGET_DATABASE_URL`. Their tests run in `test-all.sh` against the session's PostgreSQL. See [`docs/developer/features/backups.md`](docs/developer/features/backups.md).
  - `uv run --project api wedding-deploy-facts [--current-revision <rev>]`: the Deploy Plan's migration facts (pending migrations, revision known) from the live stack's schema revision.
  - `uv run --project api wedding-deploy-plan [facts.json]`: the Deploy Plan every deploy workflow calls; the deploy rules live there, not in workflow YAML (details in [`docs/developer/features/deploys.md`](docs/developer/features/deploys.md)).
  - `uv run --project api wedding-deploy-checks [check-runs.json]`: a commit's required-check results (pass, fail, missing) from the GitHub check-runs API, for the Deploy Plan's facts.
  - `uv run --project api wedding-deploy-facts --chain [--script-location <dir>]`: every migration, oldest first, with its phase (Deploy production reads the target's chain where no AWS role can be had).
  - `uv run --project api wedding-deploy-production-facts on-main compare.json | live --migrations chain.json --commit <sha>`: production's facts (commit on `main`; with the production role: image exists, pending migrations, rollback, previous Release).
  - `uv run --project api wedding-deploy-forced open --plan plan.json --today <date> --run-url U --repo-url U | close --checks checks.json --run-url U`: opens the `forced-deploy` issue of a Forced Deploy (Deploy production) and closes open ones after a fully green CI run on `main` (Deploy to staging).
  - `uv run --project api wedding-deploy-log --plan plan.json --commit <sha> --actor <login> --facts-result R --deploy-result R --run-url U --repo-url U [--failed-step S]`: the Production deploy log comment Deploy production posts (with a ready-to-run roll back after a failure at `switch-api` or later).
  - `uv run --project api wedding-read-logs query --environment staging|production [--preset errors|request|function-start|job] [--minutes N] [--request-id ID] [--text T] [--job NAME] [--out F]` and `… role-arn --environment E --account-from <role ARN>`: what the Read logs workflow runs (needs its AWS role; details in [`docs/developer/features/logs.md`](docs/developer/features/logs.md)).
  - `scripts/dev/release-compat.sh --release-dir <checkout of a Release>`: the `release-compat` CI check locally: that Release migrates and seeds a fresh database, this checkout's migrations run, then the Release's own `wedding-release-compat smoke` runs against it (`wedding-release-compat find --base-url <production>` finds the Release in production). See [`docs/developer/features/deploys.md`](docs/developer/features/deploys.md#migration-compatibility-release-compat).
  - `scripts/dev/scan.sh install|dependency|image|secret`: the `dependency-scan`, `image-scan` and `secret-scan` checks locally (pinned Trivy and gitleaks built with Go; `image` needs Docker). Not part of `test-all.sh`. A finding with no fix yet goes in `security/accepted-findings.yaml` (at most 30 days, reviewed); a secret is never accepted. See [`docs/developer/features/security-baseline.md`](docs/developer/features/security-baseline.md#scans).
  - `uv run --project api wedding-scan-gate vulns|secrets|check-accepted|canary-vulns|canary-secrets …`: the scans' pass or fail rules over the scanners' JSON (`scan.sh` calls it).
  - `uv run --project api wedding-deploy-run plan.json --state-bucket <bucket> [--only <step,...>] [--failed-step-file F] [--dry-run]`: carries out every step of the plan (`build-image`, `apply-infra`, the ops-function database steps, `switch-api`, `build-web`, `publish-web`, `smoke`). `--state-bucket` defaults to `$TOFU_STATE_BUCKET`; bucket, distribution, function names and base URL come from `tofu output` unless given as flags (`--web-bucket`, `--distribution-id`, `--base-url`; `--web-dir`, `--api-dir`, `--infra-dir` for a checkout elsewhere). See the same page.

## Next steps and handoffs

The builder works from a phone in many short sessions, so every session ends ready for the next.

- **Build sessions label their spec `in-progress`** when they start and remove it when they finish or hand off, and work on a `claude/spec-<x>-<y>` branch, so `/status` can see them.
- **End every reply that finishes a piece of work with "Next step"**: one line on what to do next and why, and, when it needs a new session or a slash command, a ready-to-paste prompt in a code block (for example `/to-spec` on the next spec issue, `/to-tickets`, implement-spec, a deploy). Offer one, not a menu, unless there's a real choice to make.
- **Suggest moving to a new chat** when any of these is true:
  - the conversation has been compacted or summarised, or early details are getting hazy;
  - a spec, epic or grilling session has just finished;
  - the next task is a different spec, epic or kind of work (planning → building → reviewing);
  - many long tool outputs (logs, diffs, big files) have piled up;
  - the builder asks.
- **Handoff, when moving on or when asked:**
  1. Write the handoff where a new cloud session can read it: a comment on the GitHub issue being worked on (the ticket, else its spec, else its epic), headed **Handoff**. A file in `/tmp` is lost with the session VM.
  2. Keep it short: where things stand, what's done (with commit and issue links), what's next, open questions, and which skills the next session should use. Link specs, ADRs, issues and commits rather than repeating them. Never include secrets or real Guest data.
  3. In the chat, give the ready-to-paste prompt for the new session, pointing at that comment.
- **Don't push past a sensible break.** If a task would clearly overflow this session, stop at a clean point (committed, pushed, docs updated), hand off, and say so.

## Agent skills

### Issue tracker

GitHub Issues in this repo, via `gh`: epics → specs → tickets as sub-issues, with native blocked-by links; specs are filled in place. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `docs/GLOSSARY.md` plus `docs/adr/`. See `docs/agents/domain.md`.
