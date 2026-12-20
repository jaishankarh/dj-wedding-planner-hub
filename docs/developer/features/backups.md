# Backups and restore

**What it does:** backs up each stack's database every hour into a private, locked S3 bucket in Mumbai, and emails the builder and every Tech Deputy when a backup fails or none has run for 3 hours. Spec 0.3 ([#7](https://github.com/jaishankarh/dj-wedding-planner-hub/issues/7)): the backup module and alerts topic (#121). Decisions: [ADR-013](../../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md) (hourly portable backups, 30 days kept, 7 locked), [ADR-017](../../adr/017-tech-deputies-and-operational-access.md) (Tech Deputies restore too), [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (staging holds seed data only), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (alerts reach the builder and Tech Deputies), [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md) (OpenTofu only, applied by GitHub Actions).

## How it works

### The backup module (`infra/modules/backup`)

Ported from the SAM template that used to live in `ops/db-backup/` (removed in #121), with the same behaviour. Both stacks call it through `infra/modules/stack` and differ only in values:

| | staging | production |
| :-- | :-- | :-- |
| Schedule | `rate(1 hour)` | `rate(1 hour)` |
| Kept (lifecycle expiry) | 7 days | 30 days |
| Locked (Object Lock, governance) | 1 day | 7 days |
| Reserved concurrency | none (the new account's quota) | 1 (runs never overlap) |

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

### Deploy roles

The production deploy role is an administrator held back by its guard, so it needed nothing new. The staging role allows by name only, so `infra/bootstrap/staging.tf` now also allows `sns:*` on `arn:aws:sns:ap-south-1:<id>:wedding-staging-*` (the topic and its subscriptions) and `cloudwatch:*` on `arn:aws:cloudwatch:ap-south-1:<id>:alarm:wedding-staging-*`. **The bootstrap must be re-applied from CloudShell** (`bash cloudshell.sh`, [getting-started](../getting-started.md#bootstrap-the-aws-account)) before staging's next deploy, or `apply-infra` fails with `AccessDenied` on `sns:CreateTopic`.

## Access

No endpoints and no Permissions. Who can read backups is decided by AWS logins (the builder's and Tech Deputies' own, ADR-017), not by the app. The route inventory test is unchanged.

## Tests

- `infra/modules/backup/tests/test_backup_module.py` (offline HCL, run by `infra/check.sh`): the bucket's Object Lock (governance, lock days), lifecycle expiry, encryption, versioning, public access block and TLS-only policy; the function role reads exactly its parameter, writes only under the prefix, touches only SSM, S3 and its logs, and carries the boundary; the scheduler role may invoke only this function; both alarms publish to the alerts topic and name the Environment; the topic subscribes each address from the root variable and no address is written in `infra/`; both stacks' values; the parameter is one level down, listed by hand, never created, and denied to the API and ops roles; the SAM template is gone.
- `infra/bootstrap/tests/test_bootstrap.py`: the staging role may create the bucket's lock and lifecycle, the topic, its subscriptions and the alarms by name, and none of production's; the staging boundary keeps the backup role to staging's parameter and bucket; the production role manages its own.
- `api/tests/test_alert_emails_workflows.py`: every deploy workflow passes `TF_VAR_alert_emails` from `vars.ALERT_EMAILS`. `api/tests/test_deploy_runner_api.py`: `apply-infra` warns when it is empty and never prints an address.
- `ops/db-backup/test_handler.py` (kept): a real PostgreSQL 16 dumps into a mocked S3 with its SHA-256 and `latest.json`, and restores elsewhere; a failed dump uploads nothing and never shows the password.

## Known issues

- **Not yet run against AWS.** The module passes `tofu validate` and the HCL tests; the first staging apply is the real check (#124).
- **Until #122 the function starts with the API image** (the first-creation image the API uses), which can't run a backup; #122 builds the backup image and switches the function to it on every deploy.
- **A locked backup can't be deleted early**, by design: closing a stack (ADR-016) waits out the lock days, or someone with `s3:BypassGovernanceRetention` removes them on purpose.
- **The missing-backup alarm counts invocations, not successes**: a backup that fails every hour raises the failure alarm instead.
