# Wedding-Day Runbook

For the builder and the **Tech Deputies** (ADR-017). Everything runs in AWS **Mumbai (`ap-south-1`)** unless noted. Log in with **your own** admin user, never the root login. Terms follow [GLOSSARY.md](GLOSSARY.md).

## Who to call

| Who | When |
| :-- | :-- |
| Builder | First, unless it's a Ceremony day |
| Tech Deputy (Bride's Side) | Builder unreachable |
| Tech Deputy (Groom's Side) | Builder unreachable |

*Fill in names and numbers in the family mailbox's notes, not in this repo.*

## Guests say the site is slow or blank

1. Open the site yourself. If it loads after a few seconds, it was a cold start. Turn on a **Hot Period** for the next few hours (below).
2. If it still fails, open **Supabase → project → status**. If the project is **paused**, press **Restore**.
3. If Supabase can't restore (region out of capacity), **restore the latest backup elsewhere** (below).

## Something is failing: read the logs

All logs are in **CloudWatch → Logs Insights**, Mumbai (ADR-021). Use the saved queries ("errors in the last hour by page", "one request ID across components"). Names and numbers are masked in logs; look a Guest up in the app, not in the logs. An error alarm email links to the matching query.

## Turn a Hot Period on or off

In the app, as an Admin: **Settings → Hot Periods → Add**. Set start and end; the app keeps itself ready during that window. Delete or shorten it to turn it off. Ceremony days are offered by default.

## Restore the latest backup into a new database

Full details: [`ops/db-backup/README.md`](../ops/db-backup/README.md).

1. Create an empty PostgreSQL, e.g. a new Supabase project in Mumbai, or AWS RDS in `ap-south-1` with *Publicly accessible* on.
2. Fetch and restore the newest backup:
   ```sh
   KEY=$(aws s3 cp s3://<backup-bucket>/db-backups/latest.json - | python3 -c 'import json,sys;print(json.load(sys.stdin)["key"])')
   aws s3 cp "s3://<backup-bucket>/$KEY" backup.sql.gz
   gunzip -c backup.sql.gz | psql "<new database URL>" -v ON_ERROR_STOP=1
   ```
3. Put the new URL in SSM (`/wedding/db/url` for the API, `/wedding/db/backup-url` for backups). The API picks it up on its next cold start; to force that, redeploy the API Lambda or bump one of its settings.
4. Open the app and check the Household count.

You lose at most the changes since the last hourly backup.

## Email isn't going out

1. **SES → Account dashboard:** check that the account is **out of the sandbox** and not paused, and check bounce and complaint rates.
2. **SES → Verified identities:** the wedding domain must show *Verified*, with DKIM *Successful*.
3. In the app, **Invitation Dispatch** rows show per-email status (sent, delivered, bounced).
4. If SES is paused for complaints, stop Bulk sends. Personal mode (each sender's own mail or WhatsApp) still works.

## Suspected data breach

1. **Contain:** turn off the affected path (e.g. revoke Magic Links for affected Households, disable the leaked staff login, or take the API down by setting its reserved concurrency to 0).
2. **Rotate** any key involved (below) and **tell the builder** at once, even on a Ceremony day.
3. Use the access logs (ID Proof and Health Note views, exports) and CloudWatch to find what was reached and whose.
4. The Super Admin notifies the affected Households and, as the law requires, the Data Protection Board (ADR-024). Do not post about it anywhere else.

## A key or password leaked

1. Rotate it at the provider (AWS access key, Supabase password, Google Maps key).
2. Update the value in **SSM Parameter Store**. Never paste it into chat or the repo.
3. Redeploy the API so it reads the new value.

## Budget alert email arrived

**AWS → Billing → Cost Explorer**, grouped by service. A cost spike usually means a runaway schedule or a large media file being served repeatedly. Tell the builder before changing anything.

## Roll back a bad release

GitHub (web or the GitHub mobile app) → Actions → **Deploy production** → **Run workflow**, entering the previous good commit on `main`. Only the builder and Tech Deputies can run it; the builder can also tell Claude in chat to "roll back prod" (ADR-020). Migrations are written so the previous version still works (ADR-020); never roll back the database by hand. Staging is only for testing and never holds real Guests.

## Forced deploy (checks failing, fix is urgent)

GitHub → Actions → **Deploy production** → **Run workflow** with **force** ticked, or tell Claude "force prod". It deploys even if tests or security scans fail, marks the run FORCED, notifies the Tech Deputies and opens a `forced-deploy` issue. Use it only when guests are blocked and the failure is unrelated to the fix; fix the checks the same day.

## Infrastructure changes

AWS is defined as OpenTofu code in `infra/` (ADR-027). Change it through a pull request: read the `tofu plan` comment, merge, and let the deploy workflow apply it. If you had to fix something by hand in the AWS console in an emergency, tell the builder so it goes into code, or the next apply will undo it.

## Change freeze

From 7 days before the first Ceremony, deploy only fixes a Tech Deputy can roll back (redeploy the previous version).
