# Dev environment, API skeleton, migrations and ops entrypoint

**What it does:** gives every Claude Code cloud session a working API against its own PostgreSQL 16 with no manual steps, holding seed data only. It also lays the base every later feature builds on: the FastAPI app with its health endpoint, Alembic migrations with their rules, the Environment Marker, and the ops entrypoint (`migrate`, `seed`, `reset-and-seed`).

Spec 0.1 (issue #5), ticket #58. Decisions: [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (cloud dev, staging seed-only, forward-only migrations), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (no personal data in logs), [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md).

## Commands

All from the repo root. Each is safe to run again.

| Command | What it does |
| :-- | :-- |
| `scripts/dev/setup.sh` | Installs PostgreSQL 16 (if missing), uv, the API's Python dependencies, the docs site tooling (`docs-site/`), the web app's Node dependencies (`web/`) and Playwright with Chromium. The cloud environment runs and caches it; so does the `.devcontainer`. |
| `scripts/dev/session-start.sh` | The SessionStart hook in `.claude/settings.json`: starts Postgres, creates `wedding_dev` and runs the database roles script in it (`api/sql/database-roles.sql`; a database made before the roles is adopted by `scripts/dev/adopt-dev-database.sql`), migrates as `wedding_migrator` (writing the Environment Marker `dev`), seeds and translates the Catalogue with the fake translator (`translate-catalogue`). A second run reports `up-to-date`, `already-seeded` and `translated: 0`. |
| `scripts/dev/test-all.sh` | Runs every test CI runs: the API tests, the backup job tests, `infra/check.sh` (OpenTofu fmt/validate when `tofu` is installed, and the bootstrap IAM tests) the docs site tests and strict builds ([docs-site.md](docs-site.md)) and `npm run test:all` in `web/` (type-check, lint, unit tests, Playwright at 390 px). Starts Postgres itself. Extra arguments go to the API's pytest, e.g. `-k health`. |
| `scripts/dev/api.sh` | Runs the API on `http://127.0.0.1:8000` (`API_PORT` to change); health at `/api/health`. |
| `scripts/dev/run.sh` | Runs the API and the web app together against the seed data: web app on `http://127.0.0.1:5173` (`WEB_PORT`), API under `/api` on the same origin. `WEB_MODE=preview` serves the production build under the exact Content Security Policy (what Playwright uses). See [web-shell.md](web-shell.md). |
| `scripts/dev/screenshots.sh [--base-url URL] [out-dir] [route ...]` | Writes 390 px Playwright screenshots of named routes (`web/e2e/routes.ts`) into `out-dir` (default `.dev/screenshots`). `--base-url` photographs a deployed stack such as staging instead: it starts nothing and skips routes that sign in or fake `config.json` (a deployed stack has no dev outbox). See [web-shell.md](web-shell.md). |
| `scripts/dev/scan.sh install\|dependency\|image\|secret` | The scan checks locally (not part of `test-all.sh`: they need Go, Docker and a vulnerability database download). See [security-baseline.md](security-baseline.md#scans). |
| `scripts/dev/status.sh [--all]` | Where the build stands, read live from GitHub (`gh` and `git` only): per epic and spec, tickets done, building, in a PR, ready or blocked (and by what), human work, open PRs with their checks, and next steps. A spec counts as building once it has the `in-progress` label, a `claude/spec-<x>-<y>` branch or an open PR. The `/status` skill (`.claude/skills/status/`) runs it and reports the next step. |
| `scripts/dev/pg.sh start\|stop\|status\|url [db]` | The local cluster: data in `/tmp/wedding-pg-<port>`, port `54316` (`WEDDING_PG_PORT` to change), trust auth on `127.0.0.1` only, `fsync` off (seed data only: after a crash, delete the folder and start again). |
| `uv run wedding-ops migrate\|seed\|reset-and-seed\|ensure-super-admin\|translate-catalogue\|expire-imports\|sign-out-person --email <address>` | The ops entrypoint, run from `api/` (or with `UV_PROJECT=api`). `sign-out-person` ends every session of one person (count-only report). |
| `uv run wedding-ops issue-link --household <seed key> [--guest <seed key>]` | Dev only: (re)issues a Magic Link for a seed Household (or one of its Guests) and prints it (`http://127.0.0.1:5173/h#<token>`); refuses unless `APP_ENV` and the Environment Marker say `dev`. See [magic-links.md](magic-links.md). |

## How it works

### Layout

- `api/`: the Python project (uv, Python 3.13). Code in `api/src/wedding_api/`, tests in `api/tests/`.
  - `settings.py`: settings from environment variables plus SSM.
  - `app.py`: the FastAPI app; `wedding_api.app:app` is built on first access (cold start).
  - `db.py`: engines (psycopg 3, prepared statements off for the Supabase transaction pooler), Alembic configuration.
  - `migrations/`: Alembic environment and `versions/`.
  - `migration_rules.py`: the forward-only and phase checks.
  - `ops.py`: the ops entrypoint (`wedding-ops`).
  - `deploy_plan.py`: the Deploy Plan and `wedding-deploy-plan` CLI (see [deploys.md](deploys.md)).
- `api/sql/database-roles.sql`: the two database roles, run in every Environment ([security baseline](security-baseline.md#least-privilege)).
- `scripts/dev/`: the commands above; `common.sh` holds the shared dev settings.
- `.claude/settings.json`: the SessionStart hook, and `CLAUDE_CODE_SUBAGENT_MODEL=sonnet` so subagents that sessions and skills launch run on Sonnet (AGENTS.md).
- `.devcontainer/devcontainer.json`: the same environment in GitHub Codespaces. It runs `scripts/dev/setup.sh` on create and `scripts/dev/session-start.sh` on every start, and forwards port 5173 (web app) for `scripts/dev/run.sh`.
- `web/`: the web app; see [web-shell.md](web-shell.md).

### Settings

- `APP_ENV` must be `dev`, `staging` or `production`; anything else stops startup.
- In staging and production, the parameters under `/wedding/<APP_ENV>/` (or `SSM_PREFIX`) are read once at cold start. A parameter's last segment names the setting: `/wedding/staging/database-url` → `DATABASE_URL`. Environment variables win over SSM.
- Dev never calls SSM. Sessions hold no AWS credentials.
- Settings used now: `RELEASE` (the commit SHA; `local` if unset), `DATABASE_URL` (the API's app URL), `MIGRATOR_DATABASE_URL` (the ops function's URL; elsewhere it must be set). In dev `scripts/dev/common.sh` sets both: the API as `wedding_app`, `wedding-ops` as `wedding_migrator` ([security baseline](security-baseline.md#least-privilege)); if `MIGRATOR_DATABASE_URL` is unset, dev falls back to `DATABASE_URL`, and migrations then fail as the app role. Sign-in settings: `CODE_HASH_KEY` and `LINK_HASH_KEY` (dev has obviously fake ones; [magic-links.md](magic-links.md)), `APP_ORIGIN`, `CODE_REQUESTS_PER_ADDRESS`, `CODE_REQUESTS_PER_CLIENT` (see [staff-sign-in.md](staff-sign-in.md)). `CLIENT_ERRORS_PER_MINUTE` (default 30) limits browser error reports per client address ([logging-and-alarms.md](logging-and-alarms.md#client-error-reports)); `HELP_NUMBER_READS_PER_MINUTE` (default 30) limits reads of the public Help Number ([card-qr.md](card-qr.md#help-number-273)). Provider settings (`STORAGE_PROVIDER`, `EMAIL_PROVIDER`, buckets, `EMAIL_FROM_DOMAIN`, `FAKE_PROVIDER_DIR`) are on [providers.md](providers.md).
- Settings never print connection URLs.

### Health endpoint

`GET /api/health`, unauthenticated, no personal data:

```json
{"environment": "dev", "release": "abc1234", "schema_revision": "0001", "database": "ok"}
```

`schema_revision` is the database's Alembic revision (`null` before the first migration). When the database doesn't answer within 3 seconds it returns `503` with `"database": "unreachable"` and `"schema_revision": null`.

### Migrations

- Alembic, forward-only (ADR-020). A revision never defines `downgrade()`.
- Each revision sets `phase = "expand"` (safe for the previous Release) or `phase = "contract"` (removes something the previous Release used). The template in `migrations/script.py.mako` starts as expand.
- `upgrade(app_env)` receives the Environment as an argument.
- Revisions are numbered `0001`, `0002`, …; files are `NNNN_slug.py`.
- `0001` creates the **Environment Marker**: table `environment_marker` with one row (`environment`, `initialised_at`, `seeded_at`), written from `APP_ENV` on the first migration.
- Run migrations only through `wedding-ops migrate`; plain `alembic` CLI use isn't wired up.

### Ops entrypoint

Runs as the ops function in deployed stacks, holding the migrator credential (the API function doesn't). Prints one JSON line, never a URL. Exit `0` on success, `2` on a refusal.

| Command | Does | Refuses when |
| :-- | :-- | :-- |
| `migrate` | Upgrades to head. Reports `upgraded` or `up-to-date`. | Never refuses. On a revision this code doesn't know (a rollback to an older Release) it reports `skipped-unknown-revision` and changes nothing; it never downgrades. |
| `seed` | Writes the Seed Wedding by running the ordered seed steps ([seed-data.md](seed-data.md)). Idempotent: `seeded`, then `already-seeded`. Sets the marker's `seeded_at`. | `APP_ENV` is production; there is no marker; the marker names another Environment; in staging, `FAMILY_MAILBOX` is missing or not on `EMAIL_ALLOW_LIST`. |
| `reset-and-seed` | Drops and recreates schema `public`, migrates, seeds. A brand-new database (no marker and nothing at all in `public`: no table, view, sequence, function or type) is migrated and seeded without a drop, so the first staging deploy on a new Supabase project works. | `APP_ENV` isn't dev or staging (so production is never set up this way); the marker isn't dev or staging, or differs from `APP_ENV`; the marker is missing and `public` holds anything; staging's seed configuration is refused (checked before anything is dropped). |

**Seed sizes and settings.** `SEED_SIZE` is `standard` (default; 50 Households, used in dev) or `large` (400 Households, for staging volume checks). `FAMILY_MAILBOX` and `EMAIL_ALLOW_LIST` (comma-separated mailboxes) are needed only in staging, from SSM like any setting; the same ops command serves both. Dev needs none of them. Inspect a cast: `uv run --project api python -c "from wedding_api.seed_data import build_cast; print(len(build_cast('large').households))"`.

| `translate-catalogue` | The catalogue sync ([translations.md](translations.md#the-catalogue-sync)): machine-translates new and changed Catalogue strings into Kannada, Tamil and Hindi with the configured translator (the fake in dev), marks gone keys retired, flags corrections whose English changed. Idempotent. Reports counts (`translated`, `unchanged`, `pending`, `failed`, `retired`, `unretired`, `flagged`), never text. | Never refuses; a translator failure leaves strings `pending` and still succeeds. |
| `ensure-super-admin` | Creates the Super Admin from `SUPER_ADMIN_EMAIL` and `SUPER_ADMIN_NAME`; a no-op if it exists. Dev needs no configuration (the fixed invented Super Admin). | A Super Admin with a different email exists; the configured email belongs to another account; the settings are missing or not an address. |

`reset-and-seed` locks the marker row and drops the schema in the same transaction, so the check and the drop can't be separated.

## Permissions and access checks

The health endpoint is public by design and returns no personal data. Staff sign-in is in [staff-sign-in.md](staff-sign-in.md); the single access checks arrive with #6.

## Tests

Run with `scripts/dev/test-all.sh`. They use a real PostgreSQL 16 (`TEST_DATABASE_URL`, an admin URL; each test that asks for `empty_db` gets a new, empty database; `dev_db` is a copy of one database migrated and seeded once per run, so tests that only need the seed wedding start in milliseconds; the API tests run in parallel with `pytest -n auto`, so parametrize ids must not hold run-time values: give them fixed `ids`) and moto for SSM, never a mock database.

Every test builds its own app. `api/tests/fast_routes.py` (installed by `conftest.py`) remembers FastAPI's analysis of the route parameters, so building it again is quick; apps, endpoints, databases and providers are never shared. It replaces two private FastAPI functions: if a FastAPI upgrade moves them, `test_fast_routes.py` fails, and removing the `install()` call makes the suite slower but still correct. The Email Queue's 0.1 s wait between emails is also off by default in tests (`conftest.py`); a test of the pace passes its own `pause`. The test PostgreSQL (`pg.sh`, and the service in CI) runs with `fsync` off, as its data is thrown away; a cluster started before that change picks it up after `pg.sh stop` and `start`.

- `api/tests/test_health.py`: the health fields through an ASGI client against a migrated database; unreachable database; empty database.
- `api/tests/test_settings.py`: `APP_ENV` values; staging and production read their SSM path; dev never reads SSM; URLs never shown.
- `api/tests/test_migrations.py`: every revision in the repo follows the rules; a revision with `downgrade()` or without a phase is reported; upgrade from empty reaches head and writes the marker.
- `api/tests/test_ops.py`: `migrate` at head and on an unknown revision; `seed` idempotent and refusing production and a mismatched marker; `reset-and-seed` rebuilding dev and staging and refusing production `APP_ENV`, a production marker and a missing marker; setting up a brand-new staging database, refusing one with no marker but a function in `public`, and never setting up a brand-new production database.
- `api/tests/test_seed.py`: the roster, the cast, the known identities, reset reproducing identical rows, sign-in for every seeded person, staging's `+tag` emails and refusals; see [seed-data.md](seed-data.md#tests).
- `api/tests/test_staff_sign_in.py`: staff sign-in end to end; see [staff-sign-in.md](staff-sign-in.md#tests).
- `ops/db-backup/test_handler.py`: the backup job, unchanged.
- `web/`: type-check, lint, unit and Playwright tests; see [web-shell.md](web-shell.md#tests).

## Known issues

- Playwright's Chromium download (`cdn.playwright.dev`) may be blocked by a session's network settings. `setup.sh` then warns and carries on; end-to-end tests and screenshots fall back to an installed Chrome or Chromium (see [web-shell.md](web-shell.md#chromium)) and fail only if there is none.
- ADR-020 names the production SSM path `/wedding/prod/…`, while the spec and this code use `/wedding/<APP_ENV>/…`, i.e. `/wedding/production/…`. Set `SSM_PREFIX` on the production functions if the parameters are created under `/wedding/prod/`.
- Fixed: the first staging deploy on a new Supabase project failed at `reset-and-seed` with "the environment marker says nothing; APP_ENV is staging": a never-migrated database has no marker, which the safety check treated like an unknown database. `reset-and-seed` now treats a database with no marker and an empty `public` schema as brand new and migrates and seeds it (dev and staging only); anything in `public` without a marker is still refused.
