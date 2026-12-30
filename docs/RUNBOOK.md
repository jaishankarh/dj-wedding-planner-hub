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

All logs are in **CloudWatch → Logs Insights**, Mumbai (ADR-021). Use the saved queries (CloudWatch → Logs Insights → **Queries**; the next section names them). Names and numbers are masked in logs; look a Guest up in the app, not in the logs. An error alarm email links to the matching query.

Every line is one JSON object, so Logs Insights finds its fields by name:

- `level` (`info`, `warning`, `error`), `event` (a fixed name such as `request`, `permission refused`, `sign-in code not sent`, `ops command`, `unhandled error`), `environment` (`staging` or `production`), `component` (`api`, `ops`, or `web` for a browser's error report), `release` (the commit) and `request_id`.
- Then ids and other safe fields: `user`, `person`, `by`, `permission`, `route` (a template such as `/api/access/people/{person_id}`, never the real address), `status`, `duration_ms`, `command`, `result`. Anything else shows as `[masked]`; an error shows its `exception.type` and code locations, never its message.

**Follow one request.** Take its request ID: from the deploy run's output (`request ID <uuid>`), from a response's `X-Request-ID` header (browser developer tools → Network), or from an error line. Select both log groups (`/aws/lambda/wedding-<env>-api` and `…-ops`), the right time range, and run:

```
fields @timestamp, component, level, event, route, status, result, exception.type
| filter request_id = "<the uuid>"
| sort @timestamp asc
```

**Recent errors by route:** `filter level = "error" or status >= 500 | stats count(*) by event, route`.

## Error Alarms

An alarm email ("ALARM: wedding-production-… in Asia Pacific (Mumbai)") means a threshold was crossed in 5 minutes. One alerts topic per Environment sends them (the builder and the Tech Deputies, for staging too: one `ALERT_EMAILS` variable). The email names the saved query to open; the queries are prefixed `wedding-<env>-` in **CloudWatch → Logs Insights → Queries** (Mumbai). Run one, set the time range (1 hour unless the email says otherwise) and press **Run**.

| Alarm (`wedding-<env>-…`) | Threshold per 5 minutes | Saved query | First steps |
| :-- | :-- | :-- | :-- |
| `api-error-lines` | 5 error lines (component `api`) | "errors in the last hour by route" | One route, started at a deploy: [roll back](#roll-back-a-bad-release). A database error on every route: check Supabase status ([slow or blank](#guests-say-the-site-is-slow-or-blank)). Follow one failure with "one request ID across components" (paste a `request_id` from an error line over `REQUEST-ID-OR-REFERENCE`). |
| `api-lambda-errors`, `ops-lambda-errors` | 1 failed invocation | same | `ops` failing: the last deploy's run summary names the step. `api` failing: the function crashed before logging; read its log group's newest stream. |
| `api-lambda-throttles`, `ops-lambda-throttles` | 1 throttled invocation | "errors in the last hour by route" | More visitors than concurrency: [Hot Period](#turn-a-hot-period-on-or-off); raise reserved concurrency in `infra/production/main.tf` only through a deploy. Many `triage-inbound` runs at the time: [a burst of mail](#a-burst-of-mail-to-rsvp-can-slow-the-site). |
| `email-send-failed` | 1 `email send failed` line | none: filter `event = "email send failed"` in the API log group, and in the ops function's (the email queue worker and SES Rejects log there) | [Email isn't going out](#email-isnt-going-out). The line says the Email Stream and the error type (`ClientError`, `RecipientRefused`…). |
| `client-errors` | 10 `client error` lines (component `web`) | "client errors by screen and Release" | One screen and Release: a deploy broke it, roll back. Many screens: check the CSP violations (`kind` = `csp_violation`) and the CDN. Then [Find a reference](#find-a-something-went-wrong-reference). |

The fourth saved query, "refused Permission checks" (`event = "permission refused"` by `permission` and `route`), has no alarm: run it when staff say a button is missing or after a Permission change.

- **An alarm that never fires can't be told from a quiet system.** After the first deploy to a stack, test it: in staging, run `curl -s -X POST https://staging.<domain>/api/client-errors -H 'content-type: application/json' -d '{"kind":"error","app":"web","screen":"home","release":"local","error_type":"TypeError","frames":[]}'` ten times in a minute, and expect the `client-errors` alarm email in a few minutes.
- **No email came?** SNS → Subscriptions: every address must show *Confirmed*. A pending one never receives anything ([Super Admin manual → Error Alarms](manuals/super-admin.md#error-alarms)).
- **An alarm in `INSUFFICIENT_DATA`** has seen no data yet, which is normal until something logs.
- **Silence an alarm** you've acted on by fixing the cause; don't disable it. The backup alarms use the same topic.

## Find a "Something went wrong" reference

Someone sends an 8-character reference (such as `3f2b8f0e`) from a **Something went wrong** screen. It is the start of the request ID the browser's error report names: the last API call before the fault, or a fresh ID when there was none. The report itself is a `client error` line with `component` `web` in the API's log group (the browser can't write to CloudWatch, so `POST /api/client-errors` writes it for it).

1. **CloudWatch → Logs Insights**, Mumbai. Select `/aws/lambda/wedding-<env>-api` (and `…-ops` if a deploy or job might be involved), a time range around when it happened, and run:

   ```
   fields @timestamp, component, level, event, kind, screen, path, message, browser, os, release, route, status, exception.type
   | filter request_id like /^3f2b8f0e/
   | sort @timestamp asc
   ```

2. Read it: the `client error` line says what broke (`kind`: `error`, `unhandled_rejection` or `csp_violation`; `message`, scrubbed of emails, phones and tokens), on which `screen` and `path` (never the query string or `#` fragment), on which `browser` and `os`, in which `release` of the web app, and `exception.type` plus `exception.frames` (file, line, column and function; the app's own in the built bundle `assets/index-….js`, third-party ones as full addresses). Any lines before it with the same request ID are the API call the screen made just before (its `route` and `status`).
3. **Many people at once?** `filter event = "client error" | stats count(*) by screen, release, kind, exception.type` over the last hour. One screen and one Release failing for everyone points at a deploy: consider [Roll back a bad release](#roll-back-a-bad-release).
4. **No line found?** Reports are limited to 30 a minute per client address (more answer `429`, and a page sends at most 10), and a phone that was offline sends nothing. Ask for the time and the screen and look for `client error` lines then.

A frame's line and column point into the minified bundle of that Release: build the same commit with source maps (`npm --prefix web run build -- --sourcemap`) to read the code there. A message may happen to contain a name (the scrubber can't recognise names; ADR-021 amendment): don't copy it anywhere outside the logs, and look the person up in the app.

Without the AWS console (from a phone, or as an agent), use **Read logs** below.

### Read the logs

**Read logs** (`.github/workflows/read-logs.yml`, #159) prints at most 500 matching log lines of staging or production, newest first, in its run log and as the `logs` artifact. It signs in with that Environment's read-only logs role, which can only read logs. Logs are scrubbed at the source; anything that still looks like an email address or phone number shows as `[email]` or `[phone]`. It runs only from `main`.

| Input | What it does |
| :-- | :-- |
| `environment` | `staging` or `production` |
| `preset` | `errors` (errors, exceptions, tracebacks, timeouts), `request` (one request: needs `request_id`), `function-start` (why a function didn't start: `INIT_*`, runtime and Web Adapter lines, tracebacks), `job` (one scheduled job: needs `job`) |
| `minutes` | how far back, default 60, at most 10080 (7 days) |
| `request_id`, `text`, `job` | optional narrowing: a request ID, any text the line must contain, a scheduled job's name |

**From a phone (GitHub app or github.com):** Actions → **Read logs** → **Run workflow** → keep "Use workflow from" on `main` → pick the Environment and preset → Run. Open the run → job **read-logs** → step **Read the logs**. The first line says the window and how many events matched. The **logs** artifact (at the bottom of the run's summary) holds the same lines.

**By an agent**, when asked, or when debugging a deployed stack (e.g. "why didn't the API start?"). From the repository root in a cloud session:

```sh
R=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
SINCE=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh api -X POST "repos/$R/actions/workflows/read-logs.yml/dispatches" -f ref=main \
  -f 'inputs[environment]=staging' -f 'inputs[preset]=function-start' -f 'inputs[minutes]=120'
sleep 10                                      # the run takes a moment to appear
ID=$(gh api "repos/$R/actions/workflows/read-logs.yml/runs?branch=main&event=workflow_dispatch&created=%3E%3D$SINCE" \
  --jq '.workflow_runs[0].id')
gh run watch "$ID" --exit-status --interval 10
gh run view "$ID" --log | grep 'Read the logs' | cut -f3-
```

Add `-f 'inputs[request_id]=<id>'`, `-f 'inputs[text]=<text>'` or `-f 'inputs[job]=<name>'` to narrow it. Report what the lines show, with the run link; never paste more of the log than the question needs.

**If something goes wrong**

- *The run fails at the AWS sign-in with "Logs role missing or refused"*: the logs roles don't exist yet. **Re-apply the bootstrap from AWS CloudShell** ([getting-started](developer/getting-started.md#bootstrap-the-aws-account)); it creates `wedding-github-logs-staging` and `wedding-github-logs-production`. It also fails this way when started from a branch other than `main`.
- *The sign-in works, but "Read the logs" says "AWS refused the read (AccessDeniedException)"*: the logs role is older than the code. Re-apply the bootstrap from CloudShell, from an up-to-date checkout of `main` ([troubleshooting](developer/troubleshooting.md#read-logs-fails-aws-refused-the-read-accessdeniedexception)).
- *"Logs role" fails naming `AWS_ROLE_DEPLOY_STAGING`*: that repository variable is empty; the workflow takes the AWS account from it. Set it from the bootstrap's outputs.
- *"no log groups under /aws/lambda/wedding-<env>-"*: that Environment hasn't been deployed yet.
- *"Capped at 500 events"*: narrow the window, or add a request ID or text filter.
- *Not listed in Actions, or the dispatch answers 404*: the workflow isn't on `main` yet.

## Turn a Hot Period on or off

In the app, as an Admin (or the Super Admin): **Hot Periods** on the home screen. **Add** a name, a start and an end (India time); the app keeps itself ready during that window, with a warm ping every 5 minutes. **Switch off** or **Delete** one to turn it off; shorten it by editing its end. Ceremony days will be offered by default (Spec 4.5, #193). The Admin manual's *Hot Periods* section has the steps.

### Before a Bulk send evening

Follow the [Admin manual's checklist](manuals/admin.md#bulk-send-emailing-many-households-at-once). Emails that stay **Waiting** are covered by [The email queue isn't emptying](#the-email-queue-isnt-emptying); if only Bulk emails wait and the logs show `render_not_ready`, `link-hash-key` or `ops/app-origin` is missing. **Cancel the waiting emails** on the run stops a mistaken send.

A few hours before, open **Hot Periods** and check the evening's Hot Period says **Active now** or **Upcoming** and **Schedule in place**. If it says **Schedule not in place**, tap **Retry**; if that fails twice, look at the logs below.

### Check a Hot Period's warm pings

1. In the app, the Hot Period must say **Schedule in place**. (Under the hood: an EventBridge Scheduler schedule named `hot-period-<id>` in the group `wedding-<env>-schedules`, `rate(5 minutes)`.)
2. Run **Read logs** ([above](#read-the-logs)) for the Environment with `-f 'inputs[preset]=job' -f 'inputs[job]=warm ping' -f 'inputs[minutes]=15'` (the warm ping is a scheduled job) and look for `warm ping` lines (`result` `ok`) about every 5 minutes inside the window. The line has no other fields.
3. **No lines inside an active window:** the schedule may exist but not reach the API. Check in order: the API's SSM parameters `warm-ping-target-arn`, `scheduler-role-arn` and `schedule-group` exist (`/wedding/<env>/`); the scheduler role has `lambda:InvokeFunction` on the API function (`infra/modules/app`, `invoke-api`); the API function has `AWS_LWA_PASS_THROUGH_PATH=/events`. All of these are code in `infra/`: fix them there, not in the console.
4. **`warm ping` with `database-unreachable`:** the API can't reach the database: the same problem as a failing `/api/health`.
5. **`hot period schedule failed` warnings (`code scheduler_refused`):** the API's role was refused by Scheduler or IAM (`scheduler:CreateSchedule`, `iam:PassRole`). The Hot Period is saved *not in place*; fix the IAM in `infra/modules/app`, deploy, then **Retry** in the app.

## Switch the backups on (once per stack)

The builder's one-time setup (ticket #124), after the Supabase projects exist (#68). Do staging first, then production. Never paste a password or URL into chat, an issue or the repo.

1. **Re-apply the bootstrap** from CloudShell (`bash cloudshell.sh`, [getting-started](developer/getting-started.md#bootstrap-the-aws-account)): the staging deploy role gained the alerts topic and alarms. Its plan shows only changes to `wedding-github-deploy-staging`'s policy.
2. **The backup role:** in each Supabase project's SQL editor, create `wedding_backup` and check it can't write ([getting-started](developer/getting-started.md#create-the-supabase-projects-and-database-roles), step 4). Run `SHOW server_version;`: its major must be at most `PG_MAJOR` in `ops/db-backup/Dockerfile` (17); if higher, ask an agent to raise it first.
3. **The credential:** in SSM Parameter Store (Mumbai) create the SecureString `/wedding/<env>/backup/database-url`: the **session pooler** URL (port 5432) with user `wedding_backup.<project-ref>` and `?sslmode=require`.
4. **The recipients:** set the repository variable `ALERT_EMAILS` to the builder's and every Tech Deputy's email addresses, comma-separated (GitHub → Settings → Secrets and variables → Actions → Variables).
5. **Deploy:** staging by merging to `main` (or Deploy branch to staging on `main`); production with Deploy production, on the builder's word. The runner's `apply-infra` must not print `ALERT_EMAILS is empty`.
6. **Confirm the subscriptions:** each address receives "AWS Notification - Subscription Confirmation" per stack and presses **Confirm subscription**. In SNS → Topics → `wedding-<env>-alerts` every subscription then reads *Confirmed*.
7. **Run one backup by hand** per stack and see it: `aws lambda invoke --function-name wedding-<env>-backup /dev/stdout`, then [Check the backups are running](#check-the-backups-are-running). An hour later the scheduled one has run too.
8. **See the alarm work once:** EventBridge Scheduler → Schedules → `wedding-staging-backup` → **Disable**; about 3 hours later everyone gets the `wedding-staging-backup-missing` email. Then deploy staging again (it puts the schedule back as the code says) or re-enable it.
9. Anything that didn't match these steps: fix getting-started, `ops/db-backup/README.md` or this page, with a changelog line.

## Check the backups are running

Every stack backs its database up every hour into `wedding-<env>-backups-<account id>` ([backups](developer/features/backups.md)). To see the newest backup's time, open **AWS CloudShell** in Mumbai (phone browser, your own login) and run, with `<env>` `production` or `staging`:

```bash
B=$(aws s3api list-buckets --query "Buckets[?starts_with(Name,'wedding-<env>-backups-')].Name" --output text)
aws s3 cp "s3://$B/db-backups/latest.json" - | python3 -c 'import json,sys,datetime as d;l=json.load(sys.stdin);t=d.datetime.fromisoformat(l["taken_at"]);print(l["key"], l["bytes"], "bytes,", int((d.datetime.now(d.timezone.utc)-t).total_seconds()//60), "minutes ago")'
```

Under about 60 minutes ago is healthy. With the restore tool in CloudShell, `python3 restore.py list --environment <env>` lists the recent ones, newest first. Over 3 hours, the missing-backup alarm has emailed everyone in `ALERT_EMAILS`; read the backup function's log (CloudWatch → Log groups → `/aws/lambda/wedding-<env>-backup`) and run one by hand: `aws lambda invoke --function-name wedding-<env>-backup /dev/stdout`.

## The backup alarm fired

An email from AWS Notifications names the alarm: `wedding-<env>-backup-failed` (a backup failed this hour) or `wedding-<env>-backup-missing` (no backup has run for 3 hours). `staging` can wait; `production` is today's job, though nothing is lost yet (only the copies stopped). You need CloudShell in Mumbai with your own login.

1. **Read the function's log:** CloudWatch → Log groups → `/aws/lambda/wedding-<env>-backup` → the newest stream, or in CloudShell: `aws logs tail /aws/lambda/wedding-<env>-backup --since 3h`. A good run prints one line `{"backup": "ok", "key": …}`; a failed one ends with the error. The log never shows the database password.
2. **Usual causes:**
   - `could not translate host name` / `connection refused` / `password authentication failed`: the URL in `/wedding/<env>/backup/database-url` is wrong or the `wedding_backup` password changed. Re-enter it (session pooler, port 5432; getting-started).
   - `server version mismatch` / `aborting because of server version mismatch`: Supabase was upgraded past the image's client. Raise `PG_MAJOR` in `ops/db-backup/Dockerfile` and deploy.
   - `permission denied for table …`: a new table isn't readable by `wedding_backup` (only with the fallback grants): run the `ALTER DEFAULT PRIVILEGES … TO wedding_backup` lines and `GRANT SELECT ON ALL TABLES IN SCHEMA public TO wedding_backup` again.
   - `Task timed out after 600.00 seconds`: the database outgrew 10 minutes; raise the module's timeout (`infra/modules/backup`) and deploy.
   - **Only `backup-missing`, no errors:** the schedule isn't running. Check EventBridge Scheduler → Schedules → `wedding-<env>-backup` is enabled; a deploy puts it back as code says.
   - The project is paused (Supabase Free's inactivity pause, staging): resume it in the dashboard.
3. **Run one by hand** once fixed: `aws lambda invoke --function-name wedding-<env>-backup /dev/stdout` prints the backup's key; then [check the backups are running](#check-the-backups-are-running). The alarm clears by itself within the hour.

## Get the restore tool into CloudShell

The restore tool (`restore.py`) and the drill wrapper (`drill.sh`) live in `ops/db-backup/` in the repository, which is private. From a phone:

1. In the GitHub app or github.com (Desktop site): the repository → **Code** → **Download ZIP**. It saves `dj-wedding-planner-hub-main.zip`.
2. In the AWS console (your own login, region **Asia Pacific (Mumbai)**), open **CloudShell** (the `>_` icon). **Actions → Upload file** → pick the ZIP.
3. In CloudShell:

    ```bash
    unzip -q -o dj-wedding-planner-hub-main.zip && cd dj-wedding-planner-hub-main/ops/db-backup
    ```

The ZIP holds no secret and no wedding data. (With a GitHub token that can read the repository, `git clone https://github.com/jaishankarh/dj-wedding-planner-hub.git` works too.)

## Rehearse a restore (Restore Drill)

Every Tech Deputy and the builder rehearse a restore once before C − 65 (ADR-017), and post the report on the drill ticket (#125). The drill restores a backup into a **throw-away PostgreSQL inside CloudShell** in Mumbai, prints counts only, and then deletes that database and the downloaded backup, whatever happens. It never creates a database anywhere else and never touches staging. You need a phone browser, your own AWS login and about 15 minutes.

1. [Get the restore tool into CloudShell](#get-the-restore-tool-into-cloudshell).
2. **First on staging** (seed data only, so a mistake costs nothing):

    ```bash
    bash drill.sh staging
    ```

    The first time it installs the PostgreSQL server it needs (a minute). It prints the report and ends with `drill: removed the throw-away database and the downloaded backup`.
3. **Then the real one**, the latest production backup:

    ```bash
    bash drill.sh production
    ```

4. **Post the report:** copy the block that starts `## Restore Drill report` (and nothing else) into a comment on the drill ticket, adding "removed: yes" when you saw the last line. The report is counts and table names only; never paste anything else from the restored data, here or anywhere.
5. Check in the report: **Environment Marker** `production`, **Schema revision** the one production runs (`/api/health`), **Taken at** under 2 hours ago. **Restore took** is how long a real restore would take.

**If something goes wrong**

- *"refusing: the drill runs only in CloudShell in Mumbai"*: switch CloudShell's region to Asia Pacific (Mumbai) (top right) and run it again.
- *"SHA-256 doesn't match"*: that backup is damaged; name an earlier one: `python3 restore.py list --environment production`, then `bash drill.sh production <key>`. Tell the builder.
- *"no PostgreSQL … server found or installable"*: CloudShell couldn't install it with `dnf`. Copy the line and ask the builder.
- *`AccessDenied`*: your AWS login can't read the backup bucket. Ask the builder for access.
- *You closed the tab mid-drill*: CloudShell's `/tmp` is wiped when the session ends; to be sure, open CloudShell again and run `rm -rf /tmp/restore-drill.*`.
- Anything unclear or missing in these steps: say so on the drill ticket; it gets fixed in this runbook the same week.

## Restore the latest backup into a new database

The escape hatch (ADR-013): the database is lost or damaged and must come back from a backup. You lose at most the changes since the backup (the hourly one, or the one a deploy took right before migrating: its Production deploy log comment names it). Agree it with the builder (or, if unreachable, the other Tech Deputy) first. Never restore over the live database: always into a **new, empty** one.

1. **Make the new database** in Mumbai: a new Supabase project (South Asia (Mumbai), PostgreSQL 17 or newer), or RDS PostgreSQL in `ap-south-1`. Never the live project.
2. **Prepare it as a fresh project:** follow [getting-started → Create the Supabase projects and database roles](developer/getting-started.md#create-the-supabase-projects-and-database-roles) steps 2 to 4 (Data API off; `wedding_migrator`, `wedding_app` and `wedding_backup` with their grants and **default privileges**; new passwords). The restore runs as the migrator, so the restored tables are the migrator's and the app's default privileges apply to them.
3. [Get the restore tool into CloudShell](#get-the-restore-tool-into-cloudshell), then pick the backup (newest first) and see which PostgreSQL it needs:

    ```bash
    python3 restore.py list --environment production
    python3 restore.py needs --environment production            # add --key <key> for an older one
    sudo dnf install -y postgresql17                              # the psql client, that major or newer
    ```

4. **Restore**, typing the new database's **migrator** URL (session pooler, port 5432) at the hidden prompt, so it never lands in shell history or on screen:

    ```bash
    read -rs -p "migrator URL: " TARGET_DATABASE_URL && export TARGET_DATABASE_URL && echo
    python3 restore.py restore --environment production           # or --key <key>
    unset TARGET_DATABASE_URL
    ```

    It checks the backup's SHA-256, the target's version and that the target is empty, restores in one transaction (a failure leaves it empty, exit 4) and prints the report. Refusals (exit 3) say why; nothing was restored.
5. **Check the report:** Environment Marker `production`, the schema revision you expect, Households and the other counts plausible. Post it on the incident's issue (counts only).
6. **Repoint the stack** at the new database: in SSM Parameter Store (Mumbai) overwrite the three SecureStrings with the new project's URLs (typed in CloudShell or the console, never in chat): `/wedding/production/database-url` (app, transaction pooler), `/wedding/production/ops/migrator-database-url` (migrator, session pooler) and `/wedding/production/backup/database-url` (backup role, session pooler).
7. **Force a cold start** so the API and ops functions read the new URLs: `aws lambda update-function-configuration --function-name wedding-production-api --description "restored $(date -u +%FT%TZ)"`, and the same for `wedding-production-ops`. (The backup function reads its URL on every run.)
8. **Check:** open the app, sign in, check the Household count; run one backup by hand (`aws lambda invoke --function-name wedding-production-backup /dev/stdout`) and [check the backups are running](#check-the-backups-are-running). Leave the old project alone until the builder decides what to do with it.

## Handling a Deletion Request

A Household asked for its details to be deleted. Only the **Super Admin** acts on it.

1. Open **Deletion Requests** (home screen, or the link in the names-free email). Waiting requests come first, with their age.
2. A request that came by phone, the family mailbox or in person and isn't listed: log it under **Log a request** so it is on record.
3. Speak to the family if it may have been a mistake. They can **Cancel request** on their Household Link; if they withdraw it by phone, or only wanted one Guest removed, **Close without erasing** with a note.
4. Erasure itself is not built yet (#213): leave the request waiting. Don't delete rows by hand.

**The email didn't arrive:** it goes through the Email Queue, so see [Email isn't going out](#email-isnt-going-out) and [The email queue isn't emptying](#the-email-queue-isnt-emptying). The request is on the screen either way.

## A staff person lost a device

Use this when a phone is lost or stolen, or someone can't reach their own devices. Sessions are server-side, so signing out takes effect on the very next request from that device. (The docs site may keep working for up to 15 minutes more, because of the Docs Pass.)

1. If the person can still sign in on another device, they open the home screen and tap **Sign out other devices** (manual: *Your devices*). Done.
2. Otherwise a Tech Deputy runs the ops command for that person's email: `uv run --project api wedding-ops sign-out-person --email <address>` in a cloud session against dev, or for staging and production invoke the ops function with `{"command": "sign-out-person", "email": "<address>"}` (GitHub Actions' ops invoke step or the Lambda console). Never paste the address into chat or issues.
3. The report is `{"command": "sign-out-person", "result": "signed-out", "sessions_ended": N}`: a count only. `0` means they had no live session (or the address has no account). It is safe to run again.
4. Ask the person to sign in again with a new code. If the phone was stolen and the email app on it is unlocked, they should also secure their email account. If they are no longer to have access, the Super Admin deactivates them (Spec 1.1's People screen); the command also works on deactivated people.

## A staff person can't sign in

1. Ask what the screen says. *"That code isn't right"*, *"expired"*, *"already used"* or *"a newer code was sent"* mean they need one **Send a new code** and must use only the latest email. After 5 wrong tries a code is dead. *"Too many requests"* clears within an hour (5 requests per address and 30 per network address per hour).
2. No email at all: follow [Sign-in codes aren't arriving](#sign-in-codes-arent-arriving).
3. The app gives the same answer for every address, so it never says whether someone is known. Check the person is active (Spec 1.1's People screen; until then, ask a developer) and that they are using the address the families gave. Deactivated people are refused on purpose.
4. Their phone was lost: [A staff person lost a device](#a-staff-person-lost-a-device).
5. The Super Admin's address is fixed by the deployment settings (`super-admin-email`). There is no break-glass sign-in that skips email: if the Super Admin can't read that mailbox, recover the mailbox first.

## Sign-in codes aren't arriving

People already signed in are **not** affected: a Session lasts 30 days and keeps working even if email is down. Only new sign-ins fail.

1. Check the logs for `sign-in code sent` (mail handed to SES) or `sign-in code not sent` (the send failed; the caller never sees this). Lines carry a user id, never an address. Nothing at all means the request never got past the rate limit or the address is unknown or deactivated.
2. If sends fail, follow [Email isn't going out](#email-isnt-going-out): SES out of the sandbox, not paused, `codes@` sending from the verified domain, bounce and complaint rates.
3. In **staging** only the family mailbox (any `+tag`) is mailed; everything else is refused and logged as `staging email refused` with no address. Check `email-allow-list` in SSM, and look for `[TEST]` in the subject.
4. Tell the person to ask for one new code and wait: asking again voids the earlier code, so the newest email is the only one that works.

## Email isn't going out

1. **SES → Account dashboard:** check that the account is **out of the sandbox** and not paused, and check bounce and complaint rates. In the sandbox, SES sends only to verified addresses (200 a day): request production access in Mumbai, and meanwhile verify the family mailbox as an email identity so staging's codes arrive ([steps](#move-the-domains-dns-to-route-53), step 5).
2. **SES → Verified identities:** the wedding domain must show *Verified*, with DKIM *Successful*.
3. In the app, **Invitation Dispatch** rows show per-email status (sent, delivered, bounced). If Wedding domain emails stay **Handed over**, delivery reports aren't arriving: in SES (Mumbai) the configuration set `wedding-<env>-ses` needs its event destination, EventBridge needs the rule `wedding-<env>-ses-events` (both from OpenTofu), and Read logs shows an `email event` line for each report (`result` `unknown` means no such email).
4. An `email send failed` line (and the `email-send-failed` alarm) is a send SES or the sender rejected: the line holds the Email Stream and the error type, never the address. `MessageRejected` or `AccountSuspended` point at SES; `RecipientRefused` is staging's allow-list working as designed (it logs `staging email refused` instead and is not an alarm).
5. If SES is paused for complaints, stop Bulk sends. Personal mode (each sender's own mail or WhatsApp) still works.
6. **One person gets nothing, sign-in codes included:** their address is probably on SES's account suppression list after a bounce or a spam report (SES → Configuration → Suppression list, Mumbai). Once the address is known to be good and they want our mail, remove it there. This is the one change made by hand in the console.

## Turn on unsubscribe for Bulk invitations

Once, after the change merges: re-apply the bootstrap from CloudShell (Mumbai), `cd infra/bootstrap && TF_VAR_dmarc_report_email=<family mailbox> bash cloudshell.sh` (details: [getting-started](developer/getting-started.md#bootstrap-the-aws-account)), then deploy. Check on staging before production: send a Bulk run to one allow-listed address, confirm the email ends with an unsubscribe link, use it, and confirm the address shows **Unsubscribed** and the next preview leaves it out. Staging and production share the contact list but use separate topics; on SES's page don't choose "unsubscribe from all" unless you mean to stop both. The open checks are under Known issues in [sending account](developer/features/sending-account.md#known-issues).

## Replies aren't arriving in the Triage Inbox

1. **Sending Account:** Settings → Email must be the Wedding domain. On Gmail, replies sit in the Gmail inbox.
2. **MX:** `dig MX thedjwedding.com +short` (staging: `dig MX staging.thedjwedding.com +short`) shows `10 inbound-smtp.ap-south-1.amazonaws.com.` If not, re-apply the bootstrap ([getting started](developer/getting-started.md#bootstrap-the-aws-account)).
3. **SES → Email receiving (Mumbai):** the rule set `wedding-inbound` is **Active** and holds `wedding-production-inbound` (and `wedding-staging-inbound`). A missing rule means the bootstrap was applied before that stack was deployed: apply it again.
4. **Bucket:** `wedding-<env>-inbound-mail-<account>` holds an `inbound-mail/` object for the message (raw mail is kept 30 days; don't open or download it, it is personal data).
5. **Job,** in two reads ([Read the logs](#read-the-logs)):
   1. Preset `job`, job `triage-inbound`, `minutes` long enough to reach back to when the mail was sent. Each run shows one `ops command` line with `result` `filed` or `refused` (it failed) and a `request_id`. No line at all: the job never ran, so go back to steps 2 to 4.
   2. Preset `request` with that `request_id` shows what the run did. `reply filed` is success (`reply refiled`: it was filed already); `reply dropped` (`virus`), `staging inbound mail refused` (sender off staging's allow-list) and `inbound mail failed` say why not.

   After a failure Lambda tries twice more (about 1 and then 2 minutes later) and the ops error alarm fires. A retry finishes a filing that stopped half way and sends an Auto-Reply that couldn't be queued, without doing anything twice. If all three fail, nothing tries again by itself. Fix the cause, then:
   - `reply filed` was logged but the run failed (`auto reply failed`): the words are in the Triage Inbox and no Auto-Reply went. Open that Reply (its id is on the log line) and answer them yourself.
   - No `reply filed` at all: the message is not in the Inbox (its raw mail stays in the bucket for 30 days). Ask the family to send it again.
6. Mail to `codes@` is refused on purpose.
7. **After the first bootstrap re-apply,** from an allow-listed address send `rsvp@staging.thedjwedding.com` one short email and one with a photo over 5 MB, and check both appear in the Triage Inbox: the bucket and key permissions can only be proven against AWS.
8. **Filed but no Auto-Reply?** Normal for a second message from an address within 24 hours, an automatic email, spam, and past the day's limit (100 in all, 30 to senders who matched no Household). A sudden run of Unmatched Replies means someone may be writing with forged addresses: tell the builder.

## A burst of mail to rsvp@ can slow the site

SES starts the ops function once for each message it receives, and nothing limits how many run at once: **the account's Lambda concurrency is the only ceiling, and the API shares it.** On a new account that ceiling is 10, so a flood of mail (or a large Bulk run's delivery events) can leave guests and staff with errors until it passes. No mail is lost by the throttling: Lambda keeps retrying a throttled event for up to 6 hours, and the raw mail stays in the bucket for 30 days.

**You see:** `ops-lambda-throttles` and `api-lambda-throttles` alarms together, with many `triage-inbound` runs ([Read the logs](#read-the-logs), preset `job`). To stop a flood at once, set the rule set `wedding-inbound`'s `wedding-production-inbound` rule to disabled in **SES → Email receiving** (Mumbai; an emergency console change: mail sent meanwhile is refused), then enable it again.

**Fix it for good (once, before the Invitations go out):**
1. **Check the quota.** CloudShell (Mumbai): `aws lambda get-account-settings --query AccountLimit.ConcurrentExecutions`.
2. **Raise it** if it is under 1000: **Service Quotas** (Mumbai, `ap-south-1`) → **AWS services → AWS Lambda → Concurrent executions** (`L-B99A9384`) → **Request increase at account level** → **1000**. AWS may take a day or more.
3. **Once step 1 shows the new number,** ask for a change (a pull request) that sets, in `infra/production/main.tf`, `api_reserved_concurrency = 20`, `ops_reserved_concurrency = 2` and `backup_reserved_concurrency = 1`, and updates `infra/modules/app/tests/test_roots_concurrency.py`, which pins them to `null`; then deploy. Reserving needs at least 100 left unreserved, so the quota must be at least 123: with less, the deploy's `apply-infra` step fails.

A reservation both caps the ops function and keeps that much for it. The numbers are [ADR-013](adr/013-aws-mumbai-and-supabase-with-hourly-backups.md)'s (amended 2026-12-23), which also keep a burst from using up the database connections. The ops function's 2 are shared with the deploy's database steps, the email queue worker and delivery events, so during a burst of mail a deploy step can fail as throttled: run the deploy again once it has passed.

## Gmail grant refused

**You see:** Settings → Email says "Google refused the grant" on the Gmail account (and "the queue is held"), the Error Alarm "failed email sends" fired with `error_code=grant_refused` (at most once an hour), or Read logs shows `email send failed` with `account=gmail`.

**Why:** Google answered `invalid_grant`: the app was removed in the Gmail account's Google security settings, the password was changed, the grant went unused for six months, or (Testing-mode OAuth client) seven days passed. Nothing is lost: queued emails wait; sign-in codes go from the Wedding domain meanwhile.

1. As the Super Admin open **Settings → Email**, type the wedding Gmail address and tap **Reconnect Gmail**. Sign in on Google's page and allow "send email". The queue releases within 5 minutes.
2. Declined or refused again? Check the OAuth consent screen is **In production** (not Testing) and the redirect URI matches `https://<app origin>/api/settings/sending-account/gmail/callback` exactly.
3. Can't fix it now? Tap **Disconnect Gmail** (it switches to the Wedding domain) once the domain's email works; waiting emails go from there.
4. Still stuck: Read logs, preset `text`, text `gmail connect`, for `gmail connect failed` / `refused` lines (error codes only, never an address or code).

## The email queue isn't emptying

Emails other than sign-in codes wait in the Email Queue; a worker hands them over every 5 minutes. On **Settings → Email** the **Email queue** card shows how many are waiting and since when (the Super Admin, Bulk Send and Manage Hot Periods holders can see counts).

1. **Is the Gmail budget the limit?** On Gmail, "Gmail used in 24 hours" equal to the budget, and an "Expected empty" time in the future, is normal: emails go in order as the 24 hours free. Raise the **Daily budget** if the Gmail account allows, or switch the Sending Account to the Wedding domain (no budget; everything waiting goes from there).
2. **"Google refused the grant, so the queue is held":** follow [Gmail grant refused](#gmail-grant-refused). Nothing is lost.
3. **Is the worker running?** Run **Read logs** (see [Read the logs](#read-the-logs)) on the right environment with preset `job` and job `send-queue`, or `text` "email queue run": one line should appear every 5 minutes with `count`, `failed_count` and `waiting_count`. No lines: in AWS (Scheduler → schedule group `wedding-<env>-schedules` → `wedding-<env>-email-queue`) check it is enabled; the code is in `infra/modules/email_queue`.
4. **Lines say `held` with `gmail_not_ready`:** Gmail isn't connected here or has no sender in this environment; switch to the Wedding domain.
5. **The ops function fails at start ("refusing to start"):** the ops parameter path is missing `email-from-domain` (or, on staging, `EMAIL_ALLOW_LIST`). Enter it under `/wedding/<env>/ops/` (SSM) and wait for the next run.
6. **Rows `failed` with `no_renderer` or `render_failed`:** a message kind has no renderer in this Release; the email won't go. Ask the builder; it is a bug.
7. **Run it now:** the Super Admin can start a pass with `POST /api/email-queue/run` (Bulk Send, Manage Settings and Manage Hot Periods holders may too), or invoke the ops function with `{"command": "send-queue"}`. Running twice is safe: an overlapping run answers `busy`.

## Suspected data breach

1. **Contain:** turn off the affected path (e.g. revoke Magic Links for affected Households, disable the leaked staff login, or take the API down by setting its reserved concurrency to 0).
   - **Magic Links:** a revoked link stops working on the next request, and a reissued one works at once ([Magic Links](developer/features/magic-links.md)). To revoke, someone with Manage Households opens the Household and, under **Links**, taps **Stop this link** on every live row (the Household Link and each Guest Link); **New link** replaces one instead ([Admin manual](manuals/admin.md#copying-revoking-and-reissuing-a-link)). Only if the app is unusable or the affected Households are many, revoke in the Supabase SQL editor (production project): `UPDATE magic_links SET revoked_at = now() WHERE household_id = '<household id>' AND revoked_at IS NULL;` (this writes no Household history, so note who did it).
   - **If the link hash key (`/wedding/<env>/link-hash-key`) or the database with it may have leaked:** set a new random key of 32+ characters in SSM and redeploy. Every link already sent stops working at once (the stored hashes no longer match), so every Household needs a new link: only do this when the key itself is at risk.
2. **Rotate** any key involved (below) and **tell the builder** at once, even on a Ceremony day.
3. Use the access logs (ID Proof and Health Note views, exports) and CloudWatch to find what was reached and whose.
4. The Super Admin notifies the affected Households and, as the law requires, the Data Protection Board (ADR-024). Do not post about it anywhere else.

## A key or password leaked

1. Rotate it at the provider (AWS access key, Supabase password, Google Maps key).
2. Update the value in **SSM Parameter Store**. Never paste it into chat or the repo.
3. Redeploy the API so it reads the new value.
4. If it was committed (a red `secret-scan` names the rule, file, line and commit, never the secret): after rotating, remove it from the code in a pull request. The old value stays in the git history, which is why rotating comes first; `secret-scan` stays red on the history until the builder decides with the Tech Deputies how to clean it (rewriting `main`'s history needs everyone to re-clone, so it's a builder decision). Never add it to `.gitleaksignore`, an allow comment or the Accepted Findings: a secret is rotated, never accepted. Until then, production deploys need "force prod".

## A scan failed

`dependency-scan`, `image-scan` or `secret-scan` is red on a pull request, on `main`, or in the daily "Scans daily" run, and Deploy production stops naming it. Nothing was deployed.

1. Open the run's summary (GitHub → Actions → the run → the scan job): it lists each finding with its package, installed and fixed versions and where, or the Accepted Findings file's problem.
2. **A finding with a fix:** upgrade the package (`uv lock --project <dir> --upgrade-package <name>`, `npm --prefix web update <name>`) or the base image, run `scripts/dev/scan.sh dependency` (or `image`) and `scripts/dev/test-all.sh`, merge.
3. **No fix yet:** decide whether it can hurt the site until a fix exists. If not, add an **Accepted Finding** to `security/accepted-findings.yaml` (id, package, reason, who accepts it, `expires` at most 30 days ahead) in a pull request the builder or a Tech Deputy reviews. If it can hurt, remove or replace the package.
4. **"expired" or "malformed" in the summary:** an Accepted Finding ran out or is wrong. Fix the finding and delete the entry, or renew it (new date and reason) with review.
5. **A secret:** go to "A key or password leaked" above. Never accept it.
6. **The canary failed** ("the scanner missed the planted …"): the scanner itself is broken or its database didn't download; re-run the job. If it fails again, ask the builder: do not remove the canary.
7. If guests are blocked and the fix can't wait, the builder can "force prod" (Forced deploy, below); the scan still has to be fixed.

Details: [security baseline → Scans](developer/features/security-baseline.md#scans).

## Rotate the Docs Pass key

Do this when the key may have leaked, or on a schedule. Nobody is signed out of the app; docs readers may be sent back through the app once (a second).

1. Set `/wedding/<env>/docs-pass-previous-key` to the **current** key's value, then set `/wedding/<env>/docs-pass-key` to a new random key of 32+ characters (SSM Parameter Store, SecureString).
2. Redeploy that environment (staging: push to `main`; production: run **Deploy production**; either one also copies both keys into the docs site's key-value store): the API reads the new key and the edge function's key-value store is filled with both.
3. After 15 minutes (every old pass has expired) delete `docs-pass-previous-key` and redeploy (this removes it from the key-value store too). Details and the reasons for the order: [Docs Pass](developer/features/docs-pass.md#rotating-the-key).

## Guest pages stay in English

Guest pages show English for any string that isn't translated yet; that is safe, never broken. If a whole language stays English after a deploy:

1. **Was the Google Cloud setup done?** In SSM (Mumbai), `/wedding/<env>/google-project-id` must be the real project id, not `unset`, and `/wedding/<env>/google-translation-key` must exist; both again under `/wedding/<env>/ops/` ([getting-started → Google Cloud Translation](developer/getting-started.md#google-cloud-translation)).
2. **What did the sync say?** Run **Read logs** with preset `errors`, or look at the deploy run's `translate-catalogue` step: its report counts `pending` (Google failed or was unreachable: `translation failed language=… error=ProviderError` in the logs) and `failed` (a translation lost a placeholder).
3. **Key problems:** `could not get a Google access token` means the key is wrong, deleted in Google Cloud, or its account lacks **Cloud Translation API User**: make a new key and replace both SecureStrings. `HTTP 403`: the Cloud Translation API isn't enabled or billing is off. `rate limit (HTTP 429)`: wait and deploy again.
4. **Retry:** the next deploy retries every pending string by itself; a staff member with Edit Translations can also retry one string from the translation edit screen.

Never paste the key into chat or an issue.

## Budget alert email arrived

**AWS → Billing → Cost Explorer**, grouped by service. A cost spike usually means a runaway schedule or a large media file being served repeatedly. Tell the builder before changing anything.

## Staging after a push to main

Every push to `main` deploys to staging by itself once CI has finished on that commit (**Deploy to staging** in Actions, titled `Deploy main <commit> to staging`). Nobody starts it. It resets staging to the seed wedding, like a branch deploy.

- *The run failed and its summary says `CI did not pass on main: <checks>`*: CI was red, so nothing was deployed. Fix the named checks on a branch and merge; the next push deploys.
- *A step failed* (`FAIL <step>: <why>` in the runner's output): read [Try a branch on staging](#try-a-branch-on-staging) below, the same steps run. Until the human setup (#96, #68, #80) is done every run fails at its first AWS step: expected.
- *No run appeared*: a push whose CI was cancelled by a newer push deploys nothing (the newer one does). Pull requests never deploy. If the role variable `AWS_ROLE_DEPLOY_STAGING` isn't set, the jobs are skipped.
- To put `main` on staging again without a push, run **Deploy branch to staging** on `main`.
- **Before the merge of the SES delivery events work (#192):** re-apply the bootstrap from CloudShell before the next staging deploy (`bash cloudshell.sh`, [getting-started](developer/getting-started.md#bootstrap-the-aws-account)). The staging deploy role gained `events:*` on `wedding-staging-*` rules; without it `apply-infra` fails.

## Move the domain's DNS to Route 53

The wedding domain `thedjwedding.com` is registered at GoDaddy. Its DNS lives in a Route 53 hosted zone that the bootstrap makes ([infrastructure](developer/features/infrastructure.md#the-wedding-domain-225)). Do this once, in this order. **Set the repository variables only after the nameservers are delegated**: otherwise the certificate stays *Pending validation* and the deploy times out.

1. **Re-apply the bootstrap** in CloudShell (Mumbai): `cd infra/bootstrap && TF_VAR_dmarc_report_email=<family mailbox> bash cloudshell.sh`. The address is never written in the repo; leave the variable out to get no DMARC reports. Note the outputs `nameservers` (four names) and `wedding_zone_id`.
2. **At GoDaddy:** My Products → thedjwedding.com → DNS → Nameservers → Change → "I'll use my own nameservers", and enter the four. Also turn on privacy protection (Domain privacy), auto-renew and the transfer lock (Domain lock). Turn **DNSSEC off** at GoDaddy if it is on (with it on, the move breaks the domain), and skip GoDaddy's add-ons (email, SSL, hosting): its parking page and any email forwarding stop once the nameservers move. Wait for the change: `dig NS thedjwedding.com +short` shows the `awsdns` names (minutes, at most 48 hours).
3. **Set two repository variables** (GitHub → Settings → Secrets and variables → Actions → Variables): `WEDDING_DOMAIN` = `thedjwedding.com` and `WEDDING_ZONE_ID` = the `wedding_zone_id` output.
4. **Deploy.** Push to `main` or run Deploy branch to staging for staging, and Deploy production on the builder's command. The first apply waits for the certificate (a few minutes, at most 45). Then check `https://staging.thedjwedding.com/api/health`.
5. **SES:** in SES → Verified identities (Mumbai) the domain must show *Verified* with DKIM *Successful*. Request production access (SES → Account dashboard → Request production access; mail type Transactional, website `https://thedjwedding.com`; say it sends sign-in codes and invitations to family guests who asked for them, and that bounces and complaints are handled through the configuration set). Meanwhile, for staging, verify the family mailbox: SES → Verified identities → Create identity → Email address, then click the link in the mail.

**If something goes wrong:** a certificate stuck in *Pending validation* or a deploy that times out: [troubleshooting](developer/troubleshooting.md#certificate-stuck-in-pending-validation). Codes not arriving: [Email isn't going out](#email-isnt-going-out).

## Try a branch on staging

**Deploy branch to staging** resets staging's database to the invented seed wedding, migrates, reseeds and deploys one branch, so it can be tried on a phone at `staging.<domain>`. Staging never holds real data (ADR-020). It deploys even when the branch's tests fail: the run's summary lists every check as pass, **fail** or **missing**. Staging deploys wait for each other and are never cancelled mid-run; if a third is started while one is already waiting, GitHub replaces the waiting one with it.

**By hand (GitHub web or mobile):** Actions → **Deploy branch to staging** → **Run workflow** → pick the branch under "Use workflow from" (leave **ref** empty to deploy that branch, or type another branch, tag or commit) → Run. Open the run: the summary shows the plan and the checks; when it ends green, the last line of the runner's output names the staging address and the Release.

**By an agent** (when asked; the agent never deploys production this way). From the repository root in a cloud session:

```sh
R=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
BRANCH=$(git branch --show-current)          # must be pushed; the workflow file must be on it
SINCE=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh api -X POST "repos/$R/actions/workflows/deploy-branch-staging.yml/dispatches" \
  -f ref="$BRANCH" -f 'inputs[reason]=Try the RSVP screen'
sleep 10                                      # the run takes a moment to appear
ID=$(gh api "repos/$R/actions/workflows/deploy-branch-staging.yml/runs?branch=$BRANCH&event=workflow_dispatch&created=%3E%3D$SINCE" \
  --jq '.workflow_runs[0].id')
gh run watch "$ID" --exit-status --interval 30 # waits; queued behind another staging deploy is normal
gh run view "$ID" --log | grep -E 'Deploy Plan|Run the plan' | cut -f3- | tail -80
URL=$(gh run view "$ID" --log | grep -oE 'https://[^ ]+ is staging at Release' | cut -d' ' -f1)
```

- The **Deploy Plan** step prints the plan as JSON (its `checks` and `failed_checks`); **Run the plan** prints each step (`ok <step>` or `FAIL <step>: <why>`) and, at the end, `<url> is staging at Release <commit>`.
- Then check it and take phone screenshots of the screens that changed (signed-out screens only: staging has no dev outbox to sign in with):

```sh
uv run --project api wedding-smoke-check --base-url "$URL" --environment staging --release "$(git rev-parse HEAD)"
scripts/dev/screenshots.sh --base-url "$URL" .dev/staging-shots status sign-in
```

- Report back: the run's link, the check results, the smoke check and the screenshots.

**If something goes wrong**

- *The workflow isn't listed, or the dispatch answers 404*: GitHub only offers manual workflows that are on the default branch; until this one is merged to `main` it can't be started. A dispatch to a branch that doesn't have the file fails too: merge `main` into the branch first.
- *The run fails at "Assume role"*: the repository variable `AWS_ROLE_DEPLOY_STAGING` is missing, or the bootstrap wasn't re-applied after a workflow rename ([getting-started](developer/getting-started.md#bootstrap-the-aws-account)).
- *A step fails*: the runner's line names it. `FAIL reset-and-seed ... refused` means staging's Environment Marker isn't `staging`: stop and tell the builder. A smoke failure: [troubleshooting](developer/troubleshooting.md#a-deploy-fails-at-the-smoke-check).

## Deploy production

**Deploy production** puts a commit on `main` on the real site. Only the builder and the Tech Deputies (write access) can run it, and an agent only on the builder's own command in chat naming production (ADR-020). Production deploys wait for each other and are never cancelled mid-run.

**By hand (GitHub web or mobile):** Actions → **Deploy production** → **Run workflow** → leave "Use workflow from" on `main` → leave **commit** empty for the tip of `main` (or a commit on `main`), fill in **requested_by** and **reason** → Run. The run summary shows the Deploy Plan (Go or Stop, with reasons and every check), then the runner's steps; the last line names the address and Release. Every run, whatever its result, comments on the pinned **Production deploy log** issue and mentions the Tech Deputies.

**By an agent** (only on the builder's command; first post one line in chat: what changes and which commit):

```sh
R=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
SINCE=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh api -X POST "repos/$R/actions/workflows/deploy-production.yml/dispatches" -f ref=main \
  -f 'inputs[commit]=<full sha on main, or leave out for the tip>' \
  -f 'inputs[requested_by]=Jaishankar in chat via Claude' -f 'inputs[reason]=<what the builder asked for>'
sleep 10
ID=$(gh api "repos/$R/actions/workflows/deploy-production.yml/runs?branch=main&event=workflow_dispatch&created=%3E%3D$SINCE" --jq '.workflow_runs[0].id')
gh run watch "$ID" --exit-status --interval 30
gh run view "$ID" --log | grep -E 'Deploy Plan|Run the plan' | cut -f3- | tail -80
```

Report back with the run link, the plan's decision and the deploy-log comment.

**If something goes wrong**

- *Stopped: "production deploys only from a commit on main"*: the commit isn't on `main`. Merge it first, then deploy the commit on `main`.
- *Stopped: "required checks did not pass: …"*: fix those checks on `main` first. Only if guests are blocked and the failures are unrelated to the fix: [Forced deploy](#forced-deploy-checks-failing-fix-is-urgent).
- *Stopped: "Change Freeze since …: contract migration … can't ship"*: see [Change freeze](#change-freeze). Forcing doesn't help.
- *Fails at "Assume role"*: the run wasn't started from `main`, or `AWS_ROLE_DEPLOY_PRODUCTION` isn't set (getting-started).
- *Fails at "Gather facts (the live production stack)" saying /api/health gave no schema revision*: production's database is unreachable (a reachable database that was never migrated doesn't stop it: every migration is pending). Fix that first ([read the logs](#something-is-failing-read-the-logs)); the deploy won't guess which migrations are pending.
- *Fails at `backup`*: a deploy that migrates production first takes a fresh backup and waits for it; that backup failed, so **no migration ran** and the old Release is still live. Fix the backup first ([The backup alarm fired](#the-backup-alarm-fired) has the usual causes), then deploy again. Forcing doesn't skip it.
- *Fails at `migrate`*: the log comment's **Backup before migrating** names the backup taken a minute before. The previous Release still works on a partly migrated database (expand then contract), so usually fix forward. Only if the data itself must go back to before the deploy, [restore that backup into a new database](#restore-the-latest-backup-into-a-new-database) (name it instead of the latest) with the builder's agreement.
- *A step fails* (`FAIL <step>: <why>`): the run is red. The old Release keeps running unless the failure came at `switch-api` or after (`publish-web`, `smoke`); then the log comment has a ready-to-run **Roll back?** section. Fix forward, or [roll back](#roll-back-a-bad-release).
- *After the first production deploy*: set the repository variable `PRODUCTION_BASE_URL` to production's address (GitHub → Settings → Secrets and variables → Actions → Variables), so CI's `release-compat` check starts protecting the live Release; until then it passes saying "no production stack yet". If `release-compat` fails on a pull request, see [troubleshooting](developer/troubleshooting.md#ci-release-compat-fails).
- *The deploy-log step fails with "DEPLOY_LOG_ISSUE is not set"*: set the repository variable to the Production deploy log issue's number (#71). The comment is in that run's summary; paste it onto the issue by hand.

## Roll back a bad release

Rolling back is a [Deploy production](#deploy-production) run with an earlier commit on `main`. It reuses that Release's production image (and its backup image) if it still exists (else builds it), skips migrations when the database is newer than that code (`skip-migrations-rollback`, no `ensure-super-admin`) and never touches the database. Rolling back the code never needs a backup. If a migration damaged data, that is a restore, not a roll back: the Production deploy log comment of the bad deploy names its **Backup before migrating**, the backup to restore ([Restore the latest backup into a new database](#restore-the-latest-backup-into-a-new-database), naming that backup). Migrations are written so the previous Release still works (ADR-020); never roll back the database by hand. Nothing rolls back by itself: a person always starts it.

**Which commit:** when a run fails at `switch-api`, `publish-web` or `smoke`, its Production deploy log comment has a **Roll back?** section naming the Release that was live before, with the full commit and the commands below filled in. Otherwise read the log's earlier comments: the last **Deployed to production** before the bad one.

**The builder:** tell Claude in chat "roll back prod". Claude posts one line (what goes back, which commit) and runs the dispatch below.

**A Tech Deputy, from GitHub mobile:**

1. The GitHub app → the repository → **Actions** → **Deploy production** → **Run workflow**.
2. Leave "Use workflow from" on `main`. In **commit**, paste the full commit from the log comment. **requested_by** and **reason** are optional (e.g. `Roll back: smoke check failed on abc1234`); **force** stays off.
3. Press **Run workflow**, open the run and wait for green (about 10 to 20 minutes). Its summary's plan says `skip-migrations-rollback` when the database is newer than that code, and lists no `build-image` when the image was reused.
4. Check: open the site; the run's last line and the new log comment name the old Release.

**An agent:** the [Deploy production](#deploy-production) dispatch with `inputs[commit]=<previous good commit>` and a reason saying it is a roll back.

**If something goes wrong**

- *Stopped: "production deploys only from a commit on main"*: the commit isn't on `main` (e.g. a branch commit). Pick one from the log.
- *Stopped: "required checks did not pass"*: the old commit's checks failed, or are missing and its production image no longer exists. Checks that are only missing because they were added after that commit (`docs-build`, `api-image`, `release-compat`) don't stop a rollback while the old Release's production image still exists: the run summary lists them as **Waived** and the run is not FORCED. Otherwise, only with the builder's "force prod", tick **force**.
- *The log comment says there is nothing to roll back to*: it was the first Release, or the same commit was redeployed. Fix forward.
- *The rollback's smoke check fails too*: the fault is probably outside the code (database, AWS, CloudFront): [read the logs](#something-is-failing-read-the-logs) and [troubleshooting](developer/troubleshooting.md#a-deploy-fails-at-the-smoke-check).

### Roll back to a Release from before email receiving

This also covers deploying an older branch to staging. No stored mail is lost: the bucket and its key are the bootstrap's, which no deploy changes. The deploy removes the permission SES needs to invoke the ops function, so until a newer Release is deployed again:

- mail to `rsvp@`, `invites@` and `updates@` is still stored (raw, for 30 days) but **not filed** in the Triage Inbox and gets no Auto-Reply;
- it is **not filed later** either: there is no replay. After rolling forward, ask anyone who wrote in the meantime to send it again;
- **don't re-apply the bootstrap** while rolled back: it would remove that environment's receipt rule and `MX` record, and mail would no longer reach us at all. (If you did, re-apply it after rolling forward.)

Rolling forward is a normal deploy and needs nothing else. None of this has been tried against AWS yet; in particular, whether SES tells the sender anything when it can't invoke the function is unchecked. After rolling forward on staging, send one test email and check it appears ([Replies aren't arriving](#replies-arent-arriving-in-the-triage-inbox)).

Staging is only for testing and never holds real Guests.

## Forced deploy (checks failing, fix is urgent)

GitHub → Actions → **Deploy production** → **Run workflow** with **force** ticked (and **requested_by**, **reason** filled in), or the builder tells Claude "force prod" (or "bypass checks"): an agent sets `inputs[force]=true` in the [Deploy production](#deploy-production) dispatch only on those words. Use it only when guests are blocked and the failure is unrelated to the fix.

What happens:

1. The checks still run and are all listed in the run summary. Failed or missing required checks don't stop the plan; it goes **FORCED**.
2. The Production deploy log comment says **Deployed to production (FORCED)**, who asked and which checks were bypassed, mentioning the Tech Deputies.
3. An issue **Fix checks bypassed on `<date>`** (label `forced-deploy`) is opened, mentioning the Tech Deputies, listing the failed checks and the run link, and then assigned to them.
4. Fix the checks on `main` the same day. The first CI run on `main` where every required check passes closes that issue by itself, with a comment linking the run (Deploy to staging's `close-forced-deploy-issues` job).

Forcing never overrides the Change Freeze or the rule that only commits on `main` deploy; such a run stops and is not FORCED. Forcing with every check passing is a normal deploy (not FORCED, no issue).

**If something goes wrong:** *no issue appeared after a FORCED run*: read the run's "Open the forced-deploy issue" step; if GitHub refused the label, create the `forced-deploy` label once by hand (Issues → Labels) and open the issue by hand from the run. *The issue has no assignees*: a `TECH_DEPUTIES` handle can't be assigned (misspelt, or not a collaborator); the step's warning names it. Fix the variable and assign by hand ([troubleshooting](developer/troubleshooting.md#a-forced-deploy-issue-has-no-assignees)). *The issue stays open*: some required check is still not green on `main`; it closes after the next fully green run.

## Infrastructure changes

AWS is defined as OpenTofu code in `infra/` (ADR-027). Change it through a pull request: read the `tofu plan` comment, merge, and let the deploy workflow apply it. If you had to fix something by hand in the AWS console in an emergency, tell the builder so it goes into code, or the next apply will undo it.

## Fix the AWS sign-in (OIDC subject claim)

Every job that signs in to AWS fails with `Not authorized to perform sts:AssumeRoleWithWebIdentity` (`tofu-plan` on pull requests, the staging and production deploys).

1. **See what GitHub sent** (GitHub mobile): open the failed job → step **Show the OIDC subject**. It prints `sub: …` and either *matches* or *DOES NOT MATCH* the role's trust.
2. **DOES NOT MATCH, "ids in the `repo` claim"**: the bootstrap's `github_owner_id` / `github_repository_id` (in `infra/bootstrap/variables.tf`) don't match what GitHub sends. Correct them in code, merge, then re-run the bootstrap from CloudShell ([getting-started](developer/getting-started.md#bootstrap-the-aws-account)).
3. **DOES NOT MATCH, "default format"**: the repository's subject claim template isn't set. GitHub has no screen for it, so from AWS CloudShell (Mumbai), with a fine-grained GitHub token for this repository only, **Actions: Read and write**, expiring in 1 day:

    ```bash
    read -rs GITHUB_TOKEN; export GITHUB_TOKEN
    curl -sS -X PUT -H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/vnd.github+json" \
      https://api.github.com/repos/jaishankarh/dj-wedding-planner-hub/actions/oidc/customization/sub \
      -d '{"use_default":false,"include_claim_keys":["repo","ref","job_workflow_ref"]}'
    curl -sS -H "Authorization: Bearer $GITHUB_TOKEN" \
      https://api.github.com/repos/jaishankarh/dj-wedding-planner-hub/actions/oidc/customization/sub
    ```

    The second command must show `"use_default": false` and `["repo", "ref", "job_workflow_ref"]`. Delete the token afterwards. Re-running the bootstrap (`bash cloudshell.sh`) sets the same template.
4. **Matches, yet refused**: AWS differs from `infra/bootstrap/`. Check IAM → Identity providers (`token.actions.githubusercontent.com`, audience `sts.amazonaws.com`) and each role's Trust relationships against `infra/bootstrap/locals.tf`, then re-run the bootstrap. Never widen a trust policy by hand to make a run pass.
5. **Check:** re-run the failed job (⋯ → Re-run failed jobs). *Show the OIDC subject* says *matches* and the sign-in step is green.

Details: [troubleshooting](developer/troubleshooting.md#a-deploy-fails-with-not-authorized-to-perform-stsassumerolewithwebidentity).

## Rebuild the AWS account from code

Use this if the AWS account is lost or compromised, or the app must move to a new account. Everything in AWS is code (ADR-027). The database is in Supabase and is not affected; if it is, see [Restore the latest backup into a new database](#restore-the-latest-backup-into-a-new-database). You need a phone browser, your own admin user in the (new) account, and the builder or another Tech Deputy on the phone.

1. **Bootstrap** the account from AWS CloudShell, in Mumbai: follow [getting-started → Bootstrap the AWS account](developer/getting-started.md#bootstrap-the-aws-account). It takes about 10 minutes.
2. **Point GitHub at the new account:** set the repository variables `AWS_ROLE_PLAN`, `AWS_ROLE_DEPLOY_STAGING`, `AWS_ROLE_DEPLOY_PRODUCTION` and `TOFU_STATE_BUCKET` to the values the bootstrap printed.
3. **Re-enter the secrets** in SSM Parameter Store under `/wedding/staging/` and `/wedding/production/` (including `ops/migrator-database-url` and `backup/database-url`), from the family password manager. Never paste them into chat or the repo. Check the repository variable `ALERT_EMAILS` is still set (the builder and every Tech Deputy).
4. **Deploy:** GitHub → Actions → **Deploy production** → Run workflow on `main`. It creates the whole production stack, then deploys. Then put `main` on staging: run **Deploy branch to staging** on `main` (Deploy to staging itself runs only after CI on a push).
   On an empty account the first run does three things in order, by itself: it creates the container registry alone, builds and pushes the image into it, then creates everything else with that image. Expect it to take longer than a normal deploy (creating CloudFront takes a while). If it fails part-way, run it again: each step picks up what exists. If it fails at `reset-and-seed` or `migrate` with `not-configured`, the database secrets in step 3 are missing.
5. **Confirm the alert emails:** the new account's alerts topics send every address in `ALERT_EMAILS` a "Subscription Confirmation" email; each person presses its link, or they get no backup alarms.
6. **Check** the site on a phone and that a backup has run ([Check the backups are running](#check-the-backups-are-running)), then tell the builder. The backup job, its bucket, schedule and alarms come back with the stack: no separate step. Backups in the lost account's bucket are gone with it; the database itself (Supabase) still has everything.

**The account is fine but the bootstrap state is gone** (the script fails with "already exists"): don't delete anything. Bring each existing resource back into the state from CloudShell in `infra/bootstrap`, with `<id>` being the account number. Then run `bash cloudshell.sh` again. Its plan should show no changes except the GitHub subject claim.

```bash
tofu init
B=wedding-tofu-state-<id>
tofu import aws_s3_bucket.state $B
for r in ownership_controls public_access_block versioning server_side_encryption_configuration lifecycle_configuration policy; do
  tofu import aws_s3_bucket_$r.state $B
done
tofu import aws_kms_key.state "$(aws kms describe-key --key-id alias/wedding-tofu-state --query KeyMetadata.KeyId --output text)"
tofu import aws_kms_alias.state alias/wedding-tofu-state
tofu import aws_iam_openid_connect_provider.github arn:aws:iam::<id>:oidc-provider/token.actions.githubusercontent.com
tofu import aws_iam_role.plan wedding-github-plan
tofu import aws_iam_role.deploy_staging wedding-github-deploy-staging
tofu import aws_iam_role.deploy_production wedding-github-deploy-production
tofu import aws_iam_policy.staging_boundary arn:aws:iam::<id>:policy/wedding-boundary-staging
tofu import aws_iam_policy.production_boundary arn:aws:iam::<id>:policy/wedding-boundary-production
```

(The role policies and attachments are simply re-created.)

**Changing the bootstrap later** (a renamed workflow, a new permission): merge the change, then re-run `bash cloudshell.sh` from CloudShell. It fetches the saved state and shows the plan before applying.

**Closing (ADR-016):** destroy the production and staging stacks first. Their backup buckets hold backups locked for up to 7 days (production) or 1 day (staging): the destroy fails on them until the lock has passed, by design. Then remove the `prevent_destroy` lines in `infra/bootstrap/state.tf` and `oidc.tf` and run `tofu destroy` in CloudShell. The state bucket must be emptied (all versions) before it can go.

## Change freeze

From 7 days before the first Ceremony, deploy only fixes a Tech Deputy can roll back (redeploy the previous version).

**Setting its date:** GitHub → Settings → Secrets and variables → Actions → Variables → `CHANGE_FREEZE_FROM` = the first day of the freeze, `YYYY-MM-DD` (C − 7, a date in India). Empty or unset means no freeze. Only the builder (Super Admin) sets it, once Ceremony dates are known.

**What it does:** from that day on (inclusive), Deploy production stops with `Change Freeze since <date>: contract migration <revision> can't ship` when the commit brings any pending migration that isn't `phase = "expand"`, **even with force**. Commits with no migrations or only expand migrations, and rollbacks, still go. Staging is never frozen. To ship a contract migration anyway, it must wait until after the wedding, or the builder clears the variable deliberately.

**If something goes wrong:** *the run fails before a plan was made right after the date was set*: the variable isn't a valid date; fix it to `YYYY-MM-DD`.
