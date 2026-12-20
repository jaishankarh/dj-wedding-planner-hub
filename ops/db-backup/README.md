# Database backups (ADR-013)

The backup function (`handler.py`) runs `pg_dump` against a stack's database every hour and uploads a gzipped, plain-SQL backup to that stack's private S3 bucket in Mumbai (`ap-south-1`). It is deployed by the OpenTofu backup module (`infra/modules/backup`) in both stacks, by the same GitHub Actions workflows as everything else: nobody needs Docker, the SAM CLI or console clicks. How it is built, its alarms and tests: [docs/developer/features/backups.md](../../docs/developer/features/backups.md).

Each backup leaves out owners, privileges and Supabase's own schemas (`auth`, `storage`, ...). That way it **restores into any PostgreSQL**: Supabase, RDS, Cloud SQL or a laptop.

Each run also queries the database, which counts as database activity for Supabase Free's inactivity pause. It is not a substitute for real use.

## What you get

- `s3://wedding-<env>-backups-<account id>/db-backups/YYYY/MM/DD/backup-<UTC timestamp>.sql.gz`, with its SHA-256 in the object's metadata.
- `s3://…/db-backups/latest.json`, pointing at the newest backup (`key`, `bytes`, `sha256`, `taken_at`).
- **S3 Object Lock** (governance mode): a backup can't be deleted or overwritten for 7 days in production (1 in staging), even by a mistaken script or a leaked key.
- Backups expire after 30 days in production (7 in staging).
- An email to everyone in the `ALERT_EMAILS` repository variable (the stack's alerts topic) when a backup fails, or when none has run for 3 hours.

The schedule, retention and lock period are settings of the module (`backup_schedule`, `backup_retention_days`, `backup_lock_days` in `infra/<env>/main.tf`): changing the interval is a one-line change.

## One-time setup (per stack)

The steps are the ticket #124 checklist; details in [getting-started](../../docs/developer/getting-started.md#create-the-supabase-projects-and-database-roles).

1. **Backup role in Supabase:** create the read-only `wedding_backup` login (getting-started, step 4 of the database setup).
2. **Store its URL in SSM** (Mumbai) as `/wedding/<env>/backup/database-url`. Copy the **Session pooler** connection string from Supabase's *Connect* panel (port 5432; the transaction pooler on 6543 breaks `pg_dump`) and swap in the backup role. Type the command in CloudShell, never in chat:
   ```sh
   aws ssm put-parameter --region ap-south-1 --type SecureString \
     --name /wedding/<env>/backup/database-url \
     --value 'postgresql://wedding_backup.<project-ref>:<password>@<pooler-host>:5432/postgres?sslmode=require'
   ```
3. **Set `ALERT_EMAILS`** (GitHub repository variable): the builder's and every Tech Deputy's addresses, comma-separated. Then deploy; each address confirms the subscription email AWS sends.
4. **Run it once by hand** and check the bucket:
   ```sh
   aws lambda invoke --region ap-south-1 --function-name wedding-<env>-backup /dev/stdout
   ```

`PG_MAJOR` in `Dockerfile` must be at least the server's PostgreSQL major version. Check it with `SHOW server_version;`.

## Restore and the Restore Drill

`restore.py` restores a backup with one command (standard library and boto3; psql does the work), and `drill.sh` rehearses it in a throw-away PostgreSQL inside AWS CloudShell in Mumbai, deleting everything afterwards. Both are run from CloudShell with your own AWS login: [RUNBOOK → Rehearse a restore](../../docs/RUNBOOK.md#rehearse-a-restore-restore-drill) and [Restore the latest backup into a new database](../../docs/RUNBOOK.md#restore-the-latest-backup-into-a-new-database). How they work: [backups](../../docs/developer/features/backups.md#the-restore-tool-opsdb-backuprestorepy-123).

```sh
python3 restore.py list --environment production       # recent backups, newest first
bash drill.sh staging                                    # rehearse on seed data first
bash drill.sh production                                 # the Restore Drill
read -rs TARGET_DATABASE_URL && export TARGET_DATABASE_URL
python3 restore.py restore --environment production     # into a new, empty database only
```

It checks the backup's SHA-256, refuses a target that is older than the dump or not empty, restores in one transaction and prints a counts-only report. Exit 3 means refused (nothing restored), 4 means the restore failed (rolled back).

## Test locally

From the repository root (`scripts/dev/test-all.sh` runs these too, against the session's PostgreSQL 16):

```sh
TEST_PG_URL="$(scripts/dev/pg.sh url)" uv run --project api pytest ops/db-backup
```

The tests dump a real PostgreSQL into a mocked S3 and restore it into a second database, through the handler and through the restore tool (the seed database round trip, every refusal, a failure partway, the counts-only report); a failed dump uploads nothing and never shows the password. `test_drill_wrapper.py` runs `drill.sh` against a local throw-away cluster and checks it leaves nothing behind.
