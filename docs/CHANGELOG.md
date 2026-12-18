# Changelog

What changed, newest first: one line per merged change, naming the feature, its spec or ticket, and any manual or developer page it updated.

## Unreleased

- Deploy facts: `wedding-deploy-facts` works out the Deploy Plan's pending migrations (with phases) and whether the stack's schema revision is known to the code being deployed, from the revision the live `/api/health` reports, so no database credential reaches a runner (Spec 0.1, #70, first part); developer page `features/deploys.md`.
- Fix: the bootstrap "no secrets in code" test skips `.terraform/` (binary provider plugins made it error after `tofu init`); CI pinned to `ubuntu-24.04` with the PostgreSQL 16 client (#60); troubleshooting, deploys page.
- CI: GitHub Actions workflow running the API tests (PostgreSQL 16 service container) with the backup tests, migration checks, web type-check/lint/unit tests, Playwright end-to-end tests and `tofu fmt`/`validate`, as the five required checks, with a test that keeps job names equal to `REQUIRED_CHECKS` (Spec 0.1, #60); developer page `features/deploys.md`, getting-started.
- Smoke check: `wedding-smoke-check` confirms a live stack serves the expected environment and Release (`/config.json`, `/api/health` with the database, the page shell, `noindex` on staging) with a usable exit code (Spec 0.1, #63); developer page `features/deploys.md`, troubleshooting.
- Fix: bootstrap staging guard lists each service's ARN, since IAM rejects a wildcard service (`arn:aws:*:…`); test added (#65); troubleshooting.
- Fix: bootstrap `cloudshell.sh` keeps OpenTofu and its plugins in `/tmp` and checks free space, since CloudShell's home folder is too small (#65); getting-started, troubleshooting.
- Web app shell: React + TypeScript + Tailwind (Vite) page showing Environment, Release and API health from `/config.json`; `scripts/dev/run.sh` (API + web together), `scripts/dev/screenshots.sh` (390 px), Playwright and web checks in `scripts/dev/test-all.sh`, `.devcontainer` (Spec 0.1, #59); developer page `features/web-shell.md`, dev-environment, getting-started, architecture, AGENTS.md.
- Providers: object storage and email interfaces with fakes (local disk, dev outbox page) and S3/SES adapters, a provider registry that refuses fakes in staging and production and AWS in dev (Spec 0.1, #61); developer page `features/providers.md`, architecture, getting-started, glossary.
- Deploy Plan: the deploy rules (production only from `main`, required checks and Forced Deploy, Change Freeze, `reset-and-seed` only on staging, rollback, image reuse, Tech Deputy notifications) as a tested pure function and the `wedding-deploy-plan` CLI (Spec 0.1, #62); developer page `features/deploys.md`, GLOSSARY (Release, Forced Deploy, Change Freeze, Tech Deputy).
- Bootstrap root `infra/bootstrap` (#64, spec #5): state bucket, KMS key, GitHub OIDC and the plan, staging and production deploy roles, with `infra/check.sh` (also run by `scripts/dev/test-all.sh`). Updated getting-started, dev-environment page, architecture (diagram), RUNBOOK and troubleshooting.
- API skeleton and cloud dev environment: health endpoint, forward-only migrations with the Environment Marker, ops entrypoint, setup script, session-start hook and `scripts/dev/test-all.sh` (Spec 0.1, #58); developer page `features/dev-environment.md`, getting-started, architecture, AGENTS.md.
- Docs structure: user manuals, developer manual, architecture diagram.
- Infrastructure as code: OpenTofu with encrypted state (ADR-027).
