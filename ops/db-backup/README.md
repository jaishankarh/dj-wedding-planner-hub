# Database backups (ADR-013)

A scheduled Lambda in Mumbai (`ap-south-1`) runs `pg_dump` against the wedding database and uploads a gzipped, plain-SQL backup to a private S3 bucket in Mumbai. It runs **hourly by default**; the schedule, retention and lock period are template parameters.

Each backup leaves out owners, privileges and Supabase's own schemas (`auth`, `storage`, ...). That way it **restores into any PostgreSQL**: Supabase, RDS, Cloud SQL or a laptop.

Each run also queries the database, which counts as database activity for Supabase Free's inactivity pause. It is not a substitute for real use.

## What you get

- `s3://<bucket>/db-backups/YYYY/MM/DD/backup-<UTC timestamp>.sql.gz`, with a SHA-256 in its metadata.
- `s3://<bucket>/db-backups/latest.json`, pointing at the newest backup.
- **S3 Object Lock** (governance mode, default 7 days): a backup cannot be deleted or overwritten during that window, even by a mistaken script or a leaked key.
- Backups expire after `RetentionDays` (default 30).
- If `AlertEmail` is set, you get an email when a backup fails, or when none has run for 3 hours.

## One-time setup

1. **Backup role in Supabase.** In the SQL editor, create a read-only login so the backup can never change data:
   ```sql
   CREATE ROLE backup_reader LOGIN PASSWORD '<long random password>';
   GRANT pg_read_all_data TO backup_reader;
   ```
   If Supabase refuses the grant, grant `USAGE` on schema `public` plus `SELECT` on all its tables and sequences instead. Using the `postgres` role also works, but don't.
2. **Store the URL in SSM** (Mumbai). Copy the **Session pooler** connection string from Supabase's *Connect* panel: port 5432, not the transaction pooler on 6543, which breaks `pg_dump`. Then swap in the backup role:
   ```sh
   aws ssm put-parameter --region ap-south-1 --type SecureString \
     --name /wedding/db/backup-url \
     --value 'postgresql://backup_reader.<project-ref>:<password>@<pooler-host>:5432/postgres?sslmode=require'
   ```
3. **Deploy** (needs Docker and the AWS SAM CLI):
   ```sh
   cd ops/db-backup
   sam build
   sam deploy --guided --region ap-south-1 --resolve-image-repos \
     --parameter-overrides ScheduleExpression="rate(1 hour)" AlertEmail=you@example.com
   ```
   Confirm the SNS subscription email if you set `AlertEmail`.
4. **Run it once by hand** and check the bucket:
   ```sh
   aws lambda invoke --region ap-south-1 --function-name <BackupFunctionName> /dev/stdout
   ```

`PG_MAJOR` in `template.yaml` must be at least the server's PostgreSQL major version. Check it with `SHOW server_version;`.

## Restore

```sh
KEY=$(aws s3 cp s3://<bucket>/db-backups/latest.json - | python3 -c 'import json,sys;print(json.load(sys.stdin)["key"])')
aws s3 cp "s3://<bucket>/$KEY" backup.sql.gz
gunzip -c backup.sql.gz | psql "$TARGET_DATABASE_URL" -v ON_ERROR_STOP=1
```

Restore into an **empty** database, then point the API's `DATABASE_URL` at it. For a Supabase target, restore into a new project rather than over the live one.

**Practise once before invitations go out:** restore the latest backup into a scratch database and count Households.

## Test locally

```sh
pip install boto3 "moto[s3,ssm]" pytest
TEST_PG_URL=postgresql://postgres:pw@localhost/postgres python -m pytest ops/db-backup
```

The tests dump a real PostgreSQL into a mocked S3, then restore the dump into a second database. They also check that a failed dump uploads nothing and never shows the password.
