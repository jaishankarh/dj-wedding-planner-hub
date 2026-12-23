# Backups and restore

**What it does:** backs up each stack's database every hour into a private, locked S3 bucket in Mumbai, and emails the builder and every Tech Deputy when a backup fails or none has run for 3 hours; restores a backup into a new, empty database with one command; and lets anyone rehearse that (the **Restore Drill**) in a throw-away PostgreSQL in CloudShell. Spec 0.3 ([#7](https://github.com/jaishankarh/dj-wedding-planner-hub/issues/7)): the backup module and alerts topic (#121); the backup image per Release and the backup before every production migration (#122); the restore tool and the Restore Drill (#123). Decisions: [ADR-013](../../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md) (hourly portable backups, 30 days kept, 7 locked), [ADR-017](../../adr/017-tech-deputies-and-operational-access.md) (Tech Deputies restore too), [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (staging holds seed data only), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (alerts reach the builder and Tech Deputies), [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md) (OpenTofu only, applied by GitHub Actions).

## How it works

### The backup module (`infra/modules/backup`)

Ported from the SAM template that used to live in `ops/db-backup/` (removed in #121), with the same behaviour. Both stacks call it through `infra/modules/stack` and differ only in values:

| | staging | production |
| :-- | :-- | :-- |
| Schedule | `rate(1 hour)` | `rate(1 hour)` |
| Kept (lifecycle expiry) | 7 days | 30 days |
| Locked (Object Lock, governance) | 1 day | 7 days |
| Reserved concurrency | none (the new account's quota) | none until the quota is raised, then 1 (runs never overlap) |

Staging is backed up too (seed data only) so the module, alarms and restore tool are proven there first; its short lock keeps it easy to tear down.

It creates, all named `wedding-<env>-*`:

- **The bucket** `wedding-<env>-backups-<account id>`: public access blocked, `BucketOwnerEnforced`, SSE-S3 (AES256; ADR-024 names own keys only for ID Proofs and Health Notes), versioned, **Object Lock in governance mode** with the lock days as default retention, a lifecycle rule that expires `db-backups/` after the kept days (old versions after 1 day), and a bucket policy that refuses any request not over TLS.
- **The backup function** `wedding-<env>-backup`: the container image built from `ops/db-backup/` (`handler.py`: `pg_dump --format=plain --no-owner --no-privileges` of schema `public`, gzipped, uploaded with its SHA-256 in the object's metadata, then `db-backups/latest.json` pointing at it). 512 MB, 10 minutes, 2 GB of `/tmp`. Its environment: `BACKUP_BUCKET`, `BACKUP_PREFIX=db-backups/`, `BACKUP_SCHEMAS=public`, `DATABASE_URL_PARAM=/wedding/<env>/backup/database-url`, `APP_ENV`, `RELEASE`. As with the API, `image_uri` and `RELEASE` are in `ignore_changes`: deploys own them.
- **Its role** `wedding-<env>-backup`, with the stack's permissions boundary, allowed exactly: `ssm:GetParameter` on its one parameter, `s3:PutObject` (and `AbortMultipartUpload`) under `db-backups/` of its bucket, and its own log stream. It cannot read, list or delete a backup.
- **The schedule** `wedding-<env>-backup` in the stack's schedule group (`wedding-<env>-schedules`), 2 retries; the stack's scheduler role gets one inline policy, `invoke-backup`, allowing `lambda:InvokeFunction` on this function only.
- **Two alarms** on the stack's alerts topic: `wedding-<env>-backup-failed` (the function's `Errors` ≥ 1 in an hour) and `wedding-<env>-backup-missing` (fewer than 1 `Invocations` in 3 hours; no data counts as missing). Their descriptions name the Environment and point at the RUNBOOK, and nothing about the data.

### The alerts topic (`infra/modules/alerts`)

One SNS topic per stack, `wedding-<env>-alerts`, with an email subscription per address. This spec created it because it was the first to need one; Spec 0.2's API error and SES alarms publish to the same topic, so new alarms reach the same people with no new subscriptions.

The addresses come from the **`ALERT_EMAILS` repository variable** (comma-separated: the builder and every Tech Deputy). Each deploy workflow's "Run the plan" step passes it as `TF_VAR_alert_emails`, the root variable `alert_emails` hands it to the stack, which splits and trims it. Addresses are never in the repo; they land only in the encrypted state. Empty means the topic exists with no subscribers: the runner's `apply-infra` prints `warning: ALERT_EMAILS is empty: the alerts topic emails nobody`, and the stack output `alert_subscribers` reads 0. Every new address gets an AWS confirmation email and receives nothing until it is confirmed.

### The credential

`/wedding/<env>/backup/database-url`, a SecureString entered by hand (never by OpenTofu): the **session pooler** URL (port 5432; the transaction pooler breaks `pg_dump`) for the read-only `wedding_backup` role ([getting-started](../getting-started.md#create-the-supabase-projects-and-database-roles)). It sits one level below `/wedding/<env>/` like the migrator URL, so the API (which reads only parameters directly under `/wedding/<env>/`) never loads it, and both the API and ops roles carry an explicit `Deny ssm:*` on `/wedding/<env>/backup/` (`NeverTheBackupCredential` in `infra/modules/app`). It is listed in the stack output `parameters_entered_by_hand`. The old name `/wedding/db/backup-url` is retired.

### The backup image, built per Release (#122)

The deploy runner's `build-image` builds `ops/db-backup/` (Python, boto3, `awslambdaric` and `postgresql-client-${PG_MAJOR}` from the PostgreSQL apt repository) and pushes it, tagged with the commit, to the stack's second repository, `wedding-<env>-backup` (the `backup_registry` module in the stack, same lifecycle as the API's). `apply-infra` passes it as `backup_image_uri`, which only matters when the function is first created; `switch-api` (or `backup`, when it runs first) then points the function at each Release, so the hourly backup always runs the same Release as the API. A rollback reuses that Release's backup image; a Release with none (from before #122) leaves the function as it is. `PG_MAJOR` (17) is the build setting: at least production's server major.

### A backup before every production migration (#122)

Migrations are forward-only (ADR-020), so the Deploy Plan puts a `backup` step right before `migrate` on production whenever migrations are pending and the live database has a schema revision (the production live facts' `database_revision`). There is no backup on staging, on a rollback, with nothing pending, or for an empty database. The runner invokes the backup function and waits; a failure (or timeout) stops the deploy before anything is migrated, even a Forced Deploy. The backup's key goes into the Production deploy log (**Backup before migrating:** `db-backups/…sql.gz`), and if `migrate` then fails the log names it as the backup to restore. Details: [deploys](deploys.md#backup).

### The restore tool (`ops/db-backup/restore.py`, #123)

Standard library and boto3 only (no API package), so it runs in CloudShell as it is; psql does the restoring. Commands: `list` (recent backups, newest first, time and size), `needs` (the PostgreSQL major a backup needs, read from the first 64 KB of the gzip), `restore` and `drill` (`--environment staging|production`, optional `--key`, `--bucket`, `--download-dir`, `--report-json`). The bucket is found by name (`wedding-<env>-backups-*`), the backup defaults to the one `latest.json` names.

`restore` and `drill`, in order: download into a private temporary directory (`mkdtemp`, 0700; always deleted) → compare its SHA-256 with the object's `sha256` metadata → read the dump header (`Dumped from database version`, `Dumped by pg_dump version`) and refuse a target whose major is older than the newer of the two (a newer pg_dump writes settings, e.g. `transaction_timeout`, that older servers reject) → refuse a target with any table in `public` → `psql -X -v ON_ERROR_STOP=1 --single-transaction -f -` fed from the gzip stream, so a failure rolls everything back → the report.

**The target** comes only from `TARGET_DATABASE_URL`, never an argument (the runbook reads it with `read -rs`). The tool turns it into libpq variables (`PGHOST`, `PGPASSWORD`, ...), so neither the URL nor its password is ever on a command line, and scrubs both from every error.

**The report** is built from catalogue queries and `count(*)` only, so it can't carry row content (ADR-021): mode, source Environment, backup key, time (from the key) and size, restore duration, dump and target PostgreSQL majors, schema revision (`alembic_version`), Environment Marker, table count, rows per table, and Households (`households` once that table exists; until Epic 2 "no Households table yet"). Printed as JSON and as a Markdown block for the drill ticket ("Restore Drill report" or "Restore report"); `--report-json` also writes the JSON.

**Exit codes:** 0 done; 2 usage (no `TARGET_DATABASE_URL`); 3 refused before restoring (missing, tampered or unchecked backup, older or non-empty or unreachable target, AWS refused); 4 the restore failed and was rolled back.

### The Restore Drill wrapper (`ops/db-backup/drill.sh`, #123)

`bash drill.sh staging|production [key]`, for CloudShell in Mumbai only: it refuses any region but `ap-south-1` (`AWS_REGION`, else `aws configure get region`). It asks the tool which major the backup `needs`, finds a PostgreSQL server binary of at least that major (`PG_BIN`, `/usr/lib/postgresql/<n>/bin`, `/usr/pgsql-<n>/bin`, `initdb` on `PATH`) or installs `postgresql<n>-server` with `dnf` (CloudShell is Amazon Linux), then `initdb`s a throw-away cluster in `mktemp -d` (Unix socket only, no TCP, trust auth), runs the tool's `drill` against it with `--download-dir` inside the same directory, and on any exit (success, failure, `INT`, `TERM`) stops the cluster (`pg_ctl -m immediate`) and deletes the directory, printing `drill: removed the throw-away database and the downloaded backup`. Under root (test containers only) it runs PostgreSQL as `postgres`. `RESTORE_TOOL` replaces `python3 restore.py` (the tests' shim). How people run it: [RUNBOOK → Rehearse a restore](../../RUNBOOK.md#rehearse-a-restore-restore-drill).

### Deploy roles

The production deploy role is an administrator held back by its guard, so it needed nothing new. The staging role allows by name only, so `infra/bootstrap/staging.tf` now also allows `sns:*` on `arn:aws:sns:ap-south-1:<id>:wedding-staging-*` (the topic and its subscriptions) and `cloudwatch:*` on `arn:aws:cloudwatch:ap-south-1:<id>:alarm:wedding-staging-*`. **The bootstrap must be re-applied from CloudShell** (`bash cloudshell.sh`, [getting-started](../getting-started.md#bootstrap-the-aws-account)) before staging's next deploy, or `apply-infra` fails with `AccessDenied` on `sns:CreateTopic`.

## Access

No endpoints and no Permissions. Who can read backups is decided by AWS logins (the builder's and Tech Deputies' own, ADR-017), not by the app. The route inventory test is unchanged.

## Tests

- `infra/modules/backup/tests/test_backup_module.py` (offline HCL, run by `infra/check.sh`): the bucket's Object Lock (governance, lock days), lifecycle expiry, encryption, versioning, public access block and TLS-only policy; the function role reads exactly its parameter, writes only under the prefix, touches only SSM, S3 and its logs, and carries the boundary; the scheduler role may invoke only this function; both alarms publish to the alerts topic and name the Environment; the topic subscribes each address from the root variable and no address is written in `infra/`; both stacks' values; the parameter is one level down, listed by hand, never created, and denied to the API and ops roles; the SAM template is gone.
- `infra/bootstrap/tests/test_bootstrap.py`: the staging role may create the bucket's lock and lifecycle, the topic, its subscriptions and the alarms by name, and none of production's; the staging boundary keeps the backup role to staging's parameter and bucket; the production role manages its own.
- `api/tests/test_alert_emails_workflows.py`: every deploy workflow passes `TF_VAR_alert_emails` from `vars.ALERT_EMAILS`. `api/tests/test_deploy_runner_api.py`: `apply-infra` warns when it is empty and never prints an address.
- `api/tests/test_deploy_plan.py`: production with pending migrations and a known revision gets `backup` right before `migrate` (also forced, also reusing an image); nothing pending, an empty or never-migrated database, a rollback and both staging kinds get none; no `database_revision` at all backs up.
- `api/tests/test_deploy_runner_api.py`: `build-image` builds and pushes both images (both registries created first on an empty account); `backup` switches the backup function to the Release, invokes it before `migrate`, writes the key; a failed, timed-out or keyless backup fails the run with `migrate` not run; a rollback reuses its backup image or leaves the function alone; an older root gets no `backup_image_uri`. `api/tests/test_deploy_log.py`: the log names the key and what a failed `backup` or `migrate` means. `api/tests/test_deploy_production_facts.py`: the live facts give `database_revision`. The workflow tests: the backup image's build context and the key's way to the log job.
- `ops/db-backup/test_restore.py` (real PostgreSQL 16, mocked S3): the migrated and seeded dev database is backed up through the handler and restored with `drill` into a new database: rows per table, table count, schema revision and Environment Marker equal the source's; `restore` with a named key; Households counted once the table exists; refused with exit 3 and nothing restored: a tampered backup (SHA-256), a non-empty target, a target older than the dump ("PostgreSQL 99 or newer"), a missing backup, an unreachable target; no `TARGET_DATABASE_URL` is exit 2; a dump that fails partway (exit 4) leaves `public` empty; `list` newest first and per Environment; the target's password never in output, errors or the report; the report (JSON and Markdown) and the backup function's log line carry no name, email or phone of the Known Seed Guest or Known Seed Staff person; the download is deleted after success and refusal; `needs` gives pg_dump's major.
- `ops/db-backup/test_drill_wrapper.py`: runs `drill.sh` with a fake `aws` (it only answers the region), the session's PostgreSQL 16 server binaries and the tool behind `testing/restore_shim.py` (moto's S3 in the tool's own process): after a success, a refused restore and a `SIGINT` to the process group mid-drill, nothing is left in `TMPDIR`; regions other than `ap-south-1` (and none) and unknown Environments are refused before anything is made. It skips where no `initdb` exists.
- `ops/db-backup/test_handler.py` (kept): a real PostgreSQL 16 dumps into a mocked S3 with its SHA-256 and `latest.json`, and restores elsewhere; a failed dump uploads nothing and never shows the password.

## Known issues

- **The expected restore time is not known yet**: the longest **Restore took** from the drills (#125) goes here.
- **Getting the tool into CloudShell** goes through GitHub's "Download ZIP" and CloudShell's upload, because the repository is private ([RUNBOOK](../../RUNBOOK.md#get-the-restore-tool-into-cloudshell)).
- **The drill installs PostgreSQL with `dnf`** in CloudShell (Amazon Linux 2023's `postgresql<n>-server`); only tested with the session's Debian binaries. The first drill (#125) is its first real run.
- **A restore needs a target at least as new as the backup's pg_dump** (17 with today's image), not just the server it came from; a new Supabase project is 17.

- **Not yet run against AWS.** The module passes `tofu validate` and the HCL tests; the first staging apply is the real check (#124).
- **CI doesn't build the backup image**; the first staging deploy is its first build. Its `apt.postgresql.org` download needs the runner's network.
- **A locked backup can't be deleted early**, by design: closing a stack (ADR-016) waits out the lock days, or someone with `s3:BypassGovernanceRetention` removes them on purpose.
- **The missing-backup alarm counts invocations, not successes**: a backup that fails every hour raises the failure alarm instead.
