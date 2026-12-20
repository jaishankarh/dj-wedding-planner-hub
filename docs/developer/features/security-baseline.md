# Security baseline

**What it does:** the protections every feature relies on without asking for them (ADR-024's security baseline), built in Spec 0.2 (issue #6). Each section is one part of the baseline, with its ticket.

Decisions: [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (security baseline), [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (the migrator credential stays with the ops function), [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md) (IAM in OpenTofu).

## Least privilege

Ticket #157. A bug or an injected query in the API can read and write rows, but it can't create, alter, drop or truncate a table, and no function's AWS role reaches more than it needs.

### The two database roles

One script, `api/sql/database-roles.sql`, sets them up in every Environment: the Supabase SQL editor in staging and production ([getting-started](../getting-started.md#create-the-supabase-projects-and-database-roles)), `scripts/dev/session-start.sh` in dev, and the API tests' `empty_db` fixture in dev and CI.

| Role | What it can do | Who connects as it |
| :-- | :-- | :-- |
| `wedding_migrator` | Owns schema `public` (and so every table it creates); `CREATE` on the database, so `reset-and-seed` can drop and recreate `public` | `wedding-ops` (`migrate`, `seed`, `reset-and-seed`, `ensure-super-admin`, `sign-out-person`): the ops function in staging and production (`MIGRATOR_DATABASE_URL` from `/wedding/<env>/ops/`), `MIGRATOR_DATABASE_URL` in dev |
| `wedding_app` | `USAGE` on `public`; `SELECT`, `INSERT`, `UPDATE`, `DELETE` on tables and `USAGE`, `SELECT` on sequences, only through the migrator's **default privileges**. No `CREATE`, no `TRUNCATE`, owns nothing | The API (`DATABASE_URL`) everywhere, and the API tests |

- The default privileges belong to the database, not the schema, so they survive `reset-and-seed` dropping and recreating `public`: every table a migration creates is open to the app for rows and nothing more. A migration needs no `GRANT`.
- The script is safe to run again and alongside another run in the same cluster: roles are cluster-wide, so it creates each only if missing (a concurrent creation is ignored); everything else is per database. It sets no passwords: in dev and CI the local cluster trusts `127.0.0.1`; in Supabase they're set by hand afterwards.
- `public` loses `CREATE` for `PUBLIC` (already so on PostgreSQL 15 and later).

**Dev:** `scripts/dev/common.sh` sets `DATABASE_URL` to `wedding_app` and `MIGRATOR_DATABASE_URL` to `wedding_migrator` on `wedding_dev`. A dev database made before the roles is adopted by `scripts/dev/adopt-dev-database.sql` (its tables are handed to the migrator and opened to the app; nothing is dropped). `scripts/dev/pg.sh url` still prints the superuser's URL, for looking around with `psql`.

**Tests:** `empty_db` (in `api/tests/conftest.py`) creates a database, runs the script in it and yields the superuser's URL, which tests use only to check from outside (`query`). They give the app its two URLs with `app_env(app_env="dev", **roles_env(empty_db))`, and `role_url(url, role)` connects as one role. A test that gives only `database_url=` gets migrations run as the app role, which fail with "permission denied for schema public".

### The start-up role check

Outside dev, `create_app` calls `check_app_role` (`api/src/wedding_api/db.py`) before it serves anything. It refuses, with `DatabaseRoleError`, a role that can create in `public` or owns anything in it (directly or through a role it belongs to; a superuser does both). It logs one error naming what the role can do, never the URL, and the API doesn't start: the function answers 502 and the deploy's smoke check fails. See [troubleshooting](../troubleshooting.md#api-refuses-to-start-its-database-role-can-change-the-schema).

- Dev skips the check, so tools can still connect as the superuser.
- An unreachable database is not a refusal: the check can't run, so it logs a warning and the API starts; `/api/health` then answers 503 `database: unreachable`, which the smoke check reports instead. A later cold start runs the check again.

### IAM policies

`infra/modules/app/tests/test_iam_policies.py` (run by `infra/check.sh`, so by `tofu-validate` and `scripts/dev/test-all.sh`) renders each function's inline policy offline with the bootstrap's IAM model (`infra/bootstrap/tests/iam_model.py`), using the inputs the stack passes for staging, and checks:

- the API reads `/wedding/<env>/` and is explicitly denied every action on `/wedding/<env>/ops/` (the migrator credential); the ops function reads only `ops/`;
- no function allows `*` or `<service>:*` on a data service (S3, SSM, KMS, SES, Secrets Manager, DynamoDB, RDS, logs), `NotAction`, `NotResource` or a `*` resource on one, and neither can change IAM, its own code or a key policy;
- the scheduler role can be assumed only by EventBridge Scheduler, its every Allow is `lambda:InvokeFunction` on a named `wedding-<env>-` function (it has none yet), and it can't read parameters, buckets or keys;
- every function role and the scheduler's carry the environment's permissions boundary.

### Tests

- `api/tests/test_database_roles.py`: as `wedding_app`, `CREATE TABLE`, `ALTER TABLE`, `DROP TABLE`, `TRUNCATE`, `CREATE SCHEMA` and `DROP SCHEMA` fail and row reads and writes succeed; the migrator owns every table and the schema; the roles survive `reset-and-seed`; the script runs again; the API tests' engine is `wedding_app`; the check accepts `wedding_app` and refuses `wedding_migrator`, the superuser and a table owner, and `create_app` refuses in staging and production and starts as `wedding_app`, in dev, and with an unreachable database.
- Every other API test (access tests included) runs the API as `wedding_app`.
- `infra/modules/app/tests/test_iam_policies.py`: above.

### Known issues

- **`api-image` and `release-compat` still connect as the superuser.** `api/image-check.sh` runs the image in dev mode against its own throwaway database, and `scripts/dev/release-compat.sh` runs a Release that predates the roles. Neither runs the start-up check (dev); the API tests prove the app role.
- **Backups don't have their read-only role yet** (ADR-024): `ops/db-backup` reads `/wedding/db/backup-url`, set up with the backup job.
- **The roles in Supabase are created by hand** (#68): this ticket only makes dev and CI match them and checks the API's role at start-up.
