# Getting started

The app is built from a phone, so everything runs in the cloud (ADR-020). See AGENTS.md → Dev environment for the rules.

1. **Code:** start a Claude Code cloud session on this repo (Claude app → Code, or claude.ai/code on a desktop). The session runs Postgres 16, the API, the web app and the tests against the seed wedding.
2. **Review and merge:** GitHub app or github.com.
3. **Try it:** run **Deploy branch to staging** and open `staging.<domain>`.
4. **Go live:** **Deploy production** (see RUNBOOK.md).

## Setting up a cloud session

Once, in the Claude Code cloud environment's settings, set the setup script to:

```bash
scripts/dev/setup.sh
```

It installs PostgreSQL 16, uv, the API's Python dependencies, the docs site tooling (`docs-site/`, pinned MkDocs Material from PyPI), the web app's Node dependencies (`web/`) and Playwright with Chromium, and is cached between sessions. If Playwright's download host is blocked by the environment's network settings, it warns and carries on; Playwright then uses an installed Chrome or Chromium (or `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`). Allow `cdn.playwright.dev` to get Playwright's own Chromium.

Each session then starts itself: the SessionStart hook in `.claude/settings.json` runs `scripts/dev/session-start.sh`, which starts Postgres, creates the `wedding_dev` database and the two database roles in it (`api/sql/database-roles.sql`), migrates as `wedding_migrator` (writing the Environment Marker `dev`) and seeds. The API and the API tests connect as `wedding_app`, which can read and write rows but never change the schema, as in staging and production ([security baseline](features/security-baseline.md#least-privilege)). Running it again does nothing extra.

## Commands

From the repo root:

| Command | What it does |
| :-- | :-- |
| `scripts/dev/test-all.sh` | Every test CI runs (starts Postgres if needed): API, backup job, infrastructure checks, the strict docs builds, and the web app's type-check, lint, unit and Playwright tests |
| `scripts/dev/run.sh` | The API and web app together against the seed data: open `http://127.0.0.1:5173`; the API is under `/api` |
| `scripts/dev/screenshots.sh [--base-url URL] [out-dir] [route ...]` | 390 px phone screenshots of named routes (`web/e2e/routes.ts`) into `out-dir` (default `.dev/screenshots`); `--base-url` photographs a deployed stack (signed-out routes only) |
| `scripts/dev/scan.sh install\|dependency\|image\|secret` | The `dependency-scan`, `image-scan` and `secret-scan` checks locally: builds the pinned Trivy and gitleaks (`install`, needs Go; minutes the first time), then scans lock files, the API image (needs Docker) or the git history; reports in `.dev/scans` ([security baseline](features/security-baseline.md#scans)) |
| `scripts/dev/docs.sh preview` | Build the docs site and serve it at `http://127.0.0.1:8002` (manuals at `/manuals/`); `docs.sh build` only builds. See [features/docs-site.md](features/docs-site.md) |
| `scripts/dev/api.sh` | The API on `http://127.0.0.1:8000`; health at `/api/health`, emails the fake sender "sent" at `/api/dev/outbox`, where **Receive an email** files a Reply in the Triage Inbox (`POST /api/dev/inbound`, [triage-inbox](features/triage-inbox.md)) |
| `scripts/dev/session-start.sh` | Start Postgres, migrate and seed by hand |
| `scripts/dev/pg.sh start\|stop\|status\|url` | The local Postgres 16 (port 54316) |
| `uv run --project api wedding-ops migrate\|seed\|reset-and-seed\|ensure-super-admin\|sign-out-person --email <address>` | The ops entrypoint; the Seed Wedding, its sizes and staging's `FAMILY_MAILBOX` are in [seed-data.md](features/seed-data.md) |
| `uv run --project api wedding-ops issue-link --household <seed key> [--guest <seed key>]` | Dev only: prints a working Magic Link for a seed Household or Guest ([magic-links.md](features/magic-links.md)) |
| `IMAGE_CHECK_DATABASE_URL=<throwaway db url> api/image-check.sh` | Build the API container image and check it: the ops command migrates and seeds that database, the default command serves `/api/health` (the `api-image` CI job). In a cloud session, pass local base images (see [deploys](features/deploys.md#the-api-image)) |
| `python3 ops/db-backup/restore.py list\|needs\|restore\|drill --environment <env>` and `bash ops/db-backup/drill.sh staging\|production` | The restore tool and the Restore Drill, run in AWS CloudShell (Mumbai) with your own login, never in a session (no AWS credentials here); the target comes from `TARGET_DATABASE_URL`. See [backups](features/backups.md#the-restore-tool-opsdb-backuprestorepy-123) and the RUNBOOK |
| `uv run --project api wedding-deploy-plan [facts.json]` | The Deploy Plan: request and facts in as JSON, go or stop with steps out ([deploys](features/deploys.md)) |

How these work, and the rules for migrations: [features/dev-environment.md](features/dev-environment.md). The web app, `/config.json` and screenshots: [features/web-shell.md](features/web-shell.md). In a session, storage and email are fakes on local disk (`/tmp/wedding-fakes`): see [features/providers.md](features/providers.md).

**What CI runs.** On every pull request and push, GitHub Actions runs the same tests as `scripts/dev/test-all.sh` as five required jobs (plus `docs-build`, the two strict docs builds, and `api-image`, the API container image check, which are not yet required): `api-tests` (with the backup job tests), `migration-checks`, `web-tests`, `e2e-tests` and `tofu-validate`. If CI is red, run `scripts/dev/test-all.sh` in your session to reproduce it. The jobs are described in [Deploys](features/deploys.md#ci).

## On a computer (Codespaces)

Open the repo in GitHub Codespaces: `.devcontainer/devcontainer.json` runs the same `scripts/dev/setup.sh` when the codespace is created and `scripts/dev/session-start.sh` each time it starts. Then use the commands above; port 5173 is forwarded for `scripts/dev/run.sh`.

## First-time setup, in order

The steps only a person can do, in the order that unblocks the rest. Each has a phone checklist on its issue; the details stay in this page and the RUNBOOK.

| # | Step | Unblocks | Where |
| :-- | :-- | :-- | :-- |
| 1 | Bootstrap the AWS account (#65, done) | everything on AWS | [below](#bootstrap-the-aws-account) |
| 2 | Fix the AWS sign-in: OIDC subject claim (#80) | every deploy and the `tofu-plan` comment | [RUNBOOK](../RUNBOOK.md#fix-the-aws-sign-in-oidc-subject-claim) |
| 3 | Supabase projects, database roles and SSM values (#68), with the staging sign-in parameters | the first staging deploy | [below](#create-the-supabase-projects-and-database-roles) |
| 4 | Repository variables and the pinned Production deploy log (#71) | Deploy production's log and mentions; `release-compat` once production exists | [below](#repository-variables) |
| 5 | First staging deploy, tried on a phone (#106) | the first production deploy | [RUNBOOK](../RUNBOOK.md#try-a-branch-on-staging) |
| 6 | First production deploy and rollback drill (#111) | going Live | [RUNBOOK](../RUNBOOK.md#deploy-production) |

Steps 2, 3 and 4 don't depend on each other. The wedding domain `thedjwedding.com` (registered at GoDaddy, #225) can come later: until `WEDDING_DOMAIN` is set each stack answers on its `cloudfront.net` address. The bootstrap makes the Route 53 hosted zone, the CAA record and the SES domain identity (DKIM, custom MAIL FROM, DMARC), and prints three more outputs: `wedding_zone_id`, `nameservers` (the four to enter at GoDaddy) and `ses_identity`. The builder's steps are in [Move the domain's DNS to Route 53](../RUNBOOK.md#move-the-domains-dns-to-route-53). SES starts in the sandbox: request production access in **Mumbai (`ap-south-1`)**, and meanwhile verify the family mailbox as an SES email identity so staging's sign-in codes arrive.

## Check the infrastructure code

The OpenTofu code lives in `infra/` (ADR-027). The checks need no AWS credentials:

```bash
pip install -r infra/bootstrap/tests/requirements.txt
bash infra/check.sh
```

`check.sh` runs `tofu fmt -check`, `tofu init -backend=false` and `tofu validate` for each root (skipped with a warning where `tofu` isn't installed; CI always runs them). `scripts/dev/setup.sh` installs a pinned, checksum-verified OpenTofu (`TOFU_VERSION`), so cloud sessions run them too. `tofu init` fetches providers from `registry.opentofu.org`, so the cloud environment's network must allow that host. No AWS credentials are used or installed: `plan` and `apply` run only in GitHub Actions through OIDC, then the bootstrap's IAM tests. The tests read the HCL and check the trust and permission rules below, for example that only **Deploy production** on `main` can assume the production role.

## Bootstrap the AWS account

Done **once per AWS account**, by hand, by the builder or a Tech Deputy. It works from a phone browser, no laptop needed. It creates everything the deploy workflows need before they can run. Running it again is safe: it shows what would change and asks first.

**You need:**

- Your own AWS admin user (never the root login) for the wedding account.
- A GitHub fine-grained token for this repository only, with **Contents: Read-only** and **Actions: Read and write**, expiring in 1 day. Create it at GitHub → Settings → Developer settings → Fine-grained tokens. It lets the script clone the repo and set the repo's OIDC subject claim. Delete it when you're done.

**Steps:**

1. Open the AWS console, sign in with your own user, and switch the region (top right) to **Asia Pacific (Mumbai) ap-south-1**.
2. Open **CloudShell** (search "CloudShell" in the console search bar). On a phone, use the browser's "Desktop site" mode if the button is hidden.
3. Paste:

    ```bash
    git clone https://github.com/jaishankarh/dj-wedding-planner-hub.git
    cd dj-wedding-planner-hub/infra/bootstrap
    bash cloudshell.sh
    ```

    Paste one line at a time: a line pasted while Git is asking for a username is taken as the answer. Git asks for your GitHub username (for example `jaishankarh`, not your email) and a password: paste the token. If it doesn't ask, the repository is public and no token is needed to clone.

    If an older clone is already in CloudShell's home folder, update it instead: `cd dj-wedding-planner-hub && git checkout main && git pull`, then `cd infra/bootstrap && bash cloudshell.sh`.
4. The script installs OpenTofu into `/tmp` (CloudShell's home folder is too small for its plugins), then shows the AWS account number. Type `yes` if it is the wedding account.
5. Paste the token again when asked. The input is hidden and the token is not saved.
6. Read the plan. The first time, it only **creates** resources: 22 of them, and none to destroy. Type `yes` to apply. On a re-run (as for #80) it shows **0 to add, a few to change** (the roles' trust policies) **and 0 to destroy**; if it wants to destroy anything, type `no` and ask an agent.
7. The script copies its state to the bucket and prints the outputs (bucket, key, role ARNs). None of them are secret. Paste them into the bootstrap ticket and set them as repository variables (GitHub → Settings → Secrets and variables → Actions → Variables): `AWS_ROLE_PLAN`, `AWS_ROLE_DEPLOY_STAGING`, `AWS_ROLE_DEPLOY_PRODUCTION`, `TOFU_STATE_BUCKET`.
8. Check the subject claim while the token still works:

    ```bash
    curl -s -H "Authorization: Bearer $GITHUB_TOKEN" \
      https://api.github.com/repos/jaishankarh/dj-wedding-planner-hub/actions/oidc/customization/sub
    ```

    It must show `"use_default": false` and `["repo", "ref", "job_workflow_ref"]`.
9. Delete the token on GitHub.

**What it creates** (all in `ap-south-1`, tagged `wedding-env = shared`):

| Thing | Name | Notes |
| :-- | :-- | :-- |
| State bucket | `wedding-tofu-state-<account id>` | Versioned, public access blocked, TLS only, encrypted with the state key. State files: `staging/terraform.tfstate`, `production/terraform.tfstate`; the bootstrap's own copy is at `bootstrap/terraform.tfstate`. Never delete it while the app is Live |
| State key | KMS `alias/wedding-tofu-state` | OpenTofu encrypts state with it on the runner before upload. Losing it makes the state unreadable |
| GitHub OIDC provider | `token.actions.githubusercontent.com` | Workflows get short-lived AWS credentials; no AWS keys exist anywhere |
| Plan role | `wedding-github-plan` | `ci.yml` on pull requests only. Read-only: reads both state files (plans run with `-lock=false`; it may use the state key to decrypt and to make data keys, which `tofu` does on every plan) and cannot read data (objects, parameters, secrets, log lines) |
| Staging deploy role | `wedding-github-deploy-staging` | `deploy-staging.yml` on `main` and `deploy-branch-staging.yml` on any branch. Only `wedding-staging-*` resources, resources tagged `wedding-env = staging`, `staging.` DNS records, and the staging state file. Denied anything named or tagged production and the other state files |
| Production deploy role | `wedding-github-deploy-production` | `deploy-production.yml` on `refs/heads/main` only. Administrator of the account, but Mumbai only (plus `us-east-1` for CloudFront certificates), cannot change the bootstrap, other roles, or other state files, and cannot create users or access keys |
| Logs roles | `wedding-github-logs-staging`, `wedding-github-logs-production` | `read-logs.yml` on `refs/heads/main` only. CloudWatch Logs reads (`StartQuery`, `GetQueryResults`, `StopQuery`, `FilterLogEvents`) of that Environment's `/aws/lambda/wedding-<env>-*` log groups in Mumbai, and listing log group names there (`DescribeLogGroups`, which IAM can't limit by name); nothing else (#159, [logs](features/logs.md)) |
| Boundaries | `wedding-boundary-staging`, `wedding-boundary-production` | Every role a deploy creates must carry its environment's boundary, so it can never do more than the deploy |
| Repo OIDC subject claim | `repo`, `ref`, `job_workflow_ref` | Lets each role's trust name the exact workflow file and branch. GitHub's `repo` claim carries the owner's and repository's ids (`repo:jaishankarh@7228666/dj-wedding-planner-hub@1495441903:…`), set by `github_owner_id` and `github_repository_id` in `infra/bootstrap/variables.tf` |

**Rules for the workflows and stacks that use these roles:**

- The job that signs in to AWS must be written in the trusted workflow file itself, not in a reusable workflow. `job_workflow_ref` names the file that defines the job. Renaming a workflow file means changing `infra/bootstrap/locals.tf` and its tests, then re-running the bootstrap first.
- Staging resources are named `wedding-staging-…` and tagged `wedding-env = staging`. Production resources are named `wedding-production-…` and tagged `wedding-env = production`. SSM parameters go under `/wedding/staging/` and `/wedding/production/`.
- Secret values are never managed by OpenTofu: it doesn't create `SecureString` parameters, so values never reach state.
- **Docs hosting (#95):** after pulling this change, **re-apply the bootstrap** (the staging role gains edge-function and key-value-store permissions, and `cloudfront-keyvaluestore` joins the region-free services). Also set the repository variables the deploy workflows read (`AWS_ROLE_DEPLOY_STAGING`, `AWS_ROLE_DEPLOY_PRODUCTION`).
- **SES delivery events (#192):** after pulling this change, **re-apply the bootstrap** from CloudShell (the staging role gains `events:*` on `wedding-staging-*` rules) **before the next staging deploy**, or `apply-infra` fails.
- **Unsubscribe and suppression (ADR-029):** after pulling this change, **re-apply the bootstrap** from CloudShell. It turns on SES's account suppression list, makes the account's contact list `wedding` and writes `ses-contact-list` and `ses-contact-topic` for both environments. Deploys work without it, but Bulk Invitations then carry no unsubscribe link. The functions read the parameters when they next start: deploy (or push) afterwards. If SES already has a contact list (it allows one), import it first: `tofu import aws_sesv2_contact_list.wedding <its name>` and check the plan before applying.
- **Receiving email (#289):** first let the change deploy (staging on push; production with Deploy production: deploys need no new permissions), then **re-apply the bootstrap** from CloudShell. It makes each environment's inbound bucket and key, SES's one active receipt rule set, and for each environment whose stack is deployed its receipt rule and `MX` record. Apply it only from an up-to-date `main`. Re-apply again after production's first deploy with it. If the account already has an active receipt rule set of its own, activating `wedding-inbound` switches it off: check SES → Email receiving (Mumbai) first. If the domain already has an `MX` record, check where that mail goes before replacing it.
- **Read logs (#159):** after pulling this change, **re-apply the bootstrap** from CloudShell so the two logs roles exist. No new repository variable: the workflow takes the account from `AWS_ROLE_DEPLOY_STAGING`. Until then Read logs fails at the sign-in with "Logs role missing or refused". Re-apply once more after the `DescribeLogGroups` fix, or it signs in and then stops with "AWS refused the read (AccessDeniedException)".
- **Deploy production (#107)** also reads `TECH_DEPUTIES` (GitHub handles, comma or space separated), `DEPLOY_LOG_ISSUE` (the number of the pinned Production deploy log issue) and `CHANGE_FREEZE_FROM` (a date, `YYYY-MM-DD`, or empty), all repository variables set in #71. Without `DEPLOY_LOG_ISSUE` its log comment step fails by name. See [deploys](features/deploys.md#deploy-production).
- **Migration compatibility (#110):** CI's required check `release-compat` reads the repository variable `PRODUCTION_BASE_URL`, production's address (`https://<domain>`, no trailing path). Leave it empty until production first answers; while empty the check passes with "no production stack yet". Set it right after the first production deploy, or the check keeps passing without checking anything. See [deploys](features/deploys.md#migration-compatibility-release-compat).
- **Known gap:** CloudFront key-value stores are named by id, so the staging role can edit any of them. CloudFront origin access controls, cache policies and response-headers policies have neither names nor tags that IAM can match, so the staging role can edit any of them. The production stack's `tofu plan` shows drift if one changes.
- **Known gap:** saved Logs Insights queries (`modules/alarms`) have no name or tag in any ARN, so the staging role may save or delete any saved query in Mumbai (`logs:PutQueryDefinition`, `logs:DeleteQueryDefinition` on the empty `log-group::log-stream:` ARN), including production's; the production stack's `tofu plan` shows drift if one changes. The Mumbai lock also lets `kms:DescribeKey` (read-only) reach us-east-1, because ACM looks up its own `aws/acm` key there when it issues a CloudFront certificate; it also lets ACM take its grant there (`kms:CreateGrant`, staging role only, only through `acm.us-east-1.amazonaws.com` and only for an AWS service's use); every other key action stays in Mumbai.

### Create the Supabase projects and database roles

One project per environment, both in **South Asia (Mumbai)**; production in **its own Supabase organisation** (ADR-020). Per project, in the Supabase dashboard (works in a phone browser):

1. **New project** (`wedding-staging` or `wedding-production`), region Mumbai, a generated database password kept in a password manager.
2. **Turn off the Data API** (Project Settings → Data API). The app talks plain Postgres only; nothing in `public` may be reachable over Supabase's REST API.
3. In the **SQL editor**, create the two roles with the repository's roles script, the same one dev and CI run: open [`api/sql/database-roles.sql`](https://github.com/jaishankarh/dj-wedding-planner-hub/blob/main/api/sql/database-roles.sql) on GitHub, copy it whole (the "Copy raw file" button), paste it and **Run**. It is safe to run again. Then give each role a new password of letters and digits only (symbols break URLs), run, and clear the editor without saving:

    ```sql
    ALTER ROLE wedding_migrator PASSWORD '<migrator password>';
    ALTER ROLE wedding_app PASSWORD '<app password>';
    ```

    Why this shape: the migrator owns `public`, so it can migrate and, in staging only, `reset-and-seed` (which drops and recreates the schema, then grants `USAGE` to everyone). The app gets rows only through the migrator's default privileges, which are not tied to the schema, so they survive that reset: every table the migrator creates is readable and writable by the app, which can't create, alter, drop or truncate. The API **refuses to start** in staging and production if its URL's role could change the schema ([troubleshooting](troubleshooting.md#api-refuses-to-start-its-database-role-can-change-the-schema)). Details: [security baseline](features/security-baseline.md#least-privilege).
4. **The backup role** (Spec 0.3, #124): a read-only login the hourly backup connects as, so a backup can never change or drop data. In the SQL editor, with a third password of letters and digits:

    ```sql
    CREATE ROLE wedding_backup LOGIN PASSWORD '<backup password>';
    GRANT pg_read_all_data TO wedding_backup;
    ```

    If Supabase refuses that grant, use this instead (the default privileges make every table the migrator creates later readable too):

    ```sql
    GRANT USAGE ON SCHEMA public TO wedding_backup;
    GRANT SELECT ON ALL TABLES IN SCHEMA public TO wedding_backup;
    GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO wedding_backup;
    ALTER DEFAULT PRIVILEGES FOR ROLE wedding_migrator GRANT SELECT ON TABLES TO wedding_backup;
    ALTER DEFAULT PRIVILEGES FOR ROLE wedding_migrator GRANT SELECT ON SEQUENCES TO wedding_backup;
    ```

    Check it can't write (once the first deploy has migrated): `SELECT has_table_privilege('wedding_backup', 'environment_marker', 'UPDATE');` must say `false`, and `... 'SELECT')` `true`. Check the server's major with `SHOW server_version;`: the backup image's PostgreSQL client (`PG_MAJOR` in `ops/db-backup/Dockerfile`) must be at least that.
5. **Connect** → URI: the **transaction pooler** (port 6543) with user `wedding_app.<project-ref>` is the app URL, the **session pooler** (port 5432) with `wedding_migrator.<project-ref>` is the migrator URL, and the session pooler with `wedding_backup.<project-ref>` is the backup URL, each with `?sslmode=require`. Enter them as the SecureStrings below.

### Stacks and the SSM parameters you enter by hand

The stacks (`infra/staging`, `infra/production`, both calling `infra/modules/stack`) create the parameters that aren't secret. The three database URLs are secrets, so OpenTofu never creates them: after a stack exists, enter each as a **SecureString** in SSM Parameter Store (Mumbai), with the same names in both environments (`<env>` is `staging` or `production`):

| Parameter | Who reads it | Value |
| :-- | :-- | :-- |
| `/wedding/<env>/database-url` | the API function | Supabase **transaction pooler** URL for the app role |
| `/wedding/<env>/ops/migrator-database-url` | the ops function only | Supabase **session pooler** URL for the migrator role |
| `/wedding/<env>/backup/database-url` | the backup function only | Supabase **session pooler** URL (port 5432) for the `wedding_backup` role ([backups](features/backups.md#the-credential)) |

Staff sign-in needs more parameters, and the app **refuses to start** in staging and production without them (the message names the setting and what is wrong, never a value). Under `/wedding/<env>/` (the API reads them):

| Parameter | Value |
| :-- | :-- |
| `/wedding/<env>/code-hash-key` | SecureString, at least 32 random characters, never reused: hashes One-Time Codes |
| `/wedding/<env>/link-hash-key` | SecureString, at least 32 random characters, a different value from the code hash key: hashes Magic Link tokens. Set it once and never change it after invitations go out: a new value breaks every link already sent ([Magic Links](features/magic-links.md)). The ops function reads this same parameter for Bulk emails: don't enter a second copy |
| `/wedding/<env>/docs-pass-key` | SecureString, at least 32 random characters, a different value: signs Docs Passes |
| `/wedding/<env>/super-admin-email` and `/wedding/<env>/super-admin-name` | the Super Admin's address and name |

**Written by the stack, never by hand:** `/wedding/<env>/email-from-domain` (the wedding domain; the placeholder `email.invalid` until `WEDDING_DOMAIN` is set, so the API starts but SES refuses every send, sign-in codes included), `/wedding/<env>/app-origin` (the public origin, so the cross-origin check compares against it, not the function's Host: `https://staging.<domain>` or `https://<domain>`, and the `cloudfront.net` address until the domain is set) and `/wedding/<env>/docs-origin` (`https://docs.<site host>`, the placeholder `https://docs.invalid` until the domain is set), and `/wedding/<env>/id-proofs-key-arn` and `/wedding/<env>/health-notes-key-arn` (the ID Proofs and Health Notes KMS keys, [security baseline](features/security-baseline.md#keys)). If any was created by hand before the stack's first apply, delete it in Parameter Store, or the apply fails with `ParameterAlreadyExists`.

**The public pages' contact:** `/wedding/<env>/family-mailbox` (both Environments), the family mailbox address shown on the home and privacy pages ([public pages](features/public-pages.md)) and in the [Privacy Notice](features/privacy-and-consent.md) on every link. Without it the pages give no address and the notice says to ask the family member who invited you.

**Staging only:** `/wedding/staging/email-allow-list` (the mailboxes staging may email, comma-separated, e.g. the family mailbox) and, on staging, the same `family-mailbox` is the one real inbox every staging seed address is a `+tag` of. The API **refuses to start in staging** without `email-allow-list`; staging sends to those mailboxes (any `+tag`) and refuses everyone else, with `[TEST]` on every subject ([staging-safety.md](features/staging-safety.md)). Enter both again under `/wedding/staging/ops/` for the ops function (the seed reads them). Production has no allow-list; it needs `family-mailbox` only for the public pages and the Privacy Notice.

Enter `super-admin-email` and `super-admin-name` again under `/wedding/<env>/ops/` too: the ops function reads only that path, and its `ensure-super-admin` command (run by every deploy right after the database step) creates the account from them. If a Super Admin with a different email already exists the command refuses, so changing the value never hands the wedding over by accident; moving the Super Admin is a deliberate act. Dev needs none of this: it uses fixed invented values and never calls SSM.

The docs site's Docs Pass needs `/wedding/<env>/docs-pass-key` (SecureString, at least 32 random characters, different in each environment), `/wedding/<env>/docs-origin` (the docs host's origin, written by the stack, see above) and, so the pass reaches the docs host, `/wedding/<env>/docs-cookie-domain` (the environment's site host: `thedjwedding.com` in production, `staging.thedjwedding.com` in staging). In staging and production the API refuses to start without the key and the origin (in dev they have fixed values); `docs-cookie-domain` is not checked, but without it the pass never reaches the docs host. The stack writes `docs-origin` (and, once it has a `domain`, `docs-cookie-domain`) itself; only `docs-pass-key` (and `docs-pass-previous-key` during a rotation) is entered by hand. Pushing to `main` (staging) or running **Deploy production** copies the key into the docs site's key-value store ([hosting](features/docs-site.md#hosting)). See [Docs Pass](features/docs-pass.md), including key rotation.

The migrator and backup URLs sit one level down on purpose: the API reads only `/wedding/<env>/` (not its `ops/` or `backup/` children), and its IAM role is explicitly denied both paths, so the API can never hold either credential; the ops role is denied `backup/` too. Never paste either value into chat, an issue or the repo. The production prefix is `production`, not `prod` (the code and the bootstrap guards say `production`; ADR-020's wording is the outlier).

### Alert recipients

The Error Alarms (see [logging and alarms](features/logging-and-alarms.md#error-alarms)) and the backup alarms share one alerts topic per Environment, which emails whoever is in the **`ALERT_EMAILS` repository variable** (GitHub → Settings → Secrets and variables → Actions → **Variables**; it keeps addresses out of the repo's files. It is a variable, not a secret, because the deploy workflows may not use `secrets.`: `test_deploy_*_workflow.py` pins that. Anyone who can read the repository's settings can see it). Do this once, after the stacks exist:

1. Add `ALERT_EMAILS`: your address and each Tech Deputy's, separated by commas (`a@x.org,b@y.org`). It is one variable for both Environments, so staging's alarms reach the same people (staging holds seed data only, so the emails carry nothing private).
2. Deploy: push to `main` (staging) or run **Deploy production**. The deploy runner's `apply-infra` step creates one SNS email subscription per address and prints a warning when the variable is empty.
3. Each person opens "AWS Notification - Subscription Confirmation" (from `no-reply@sns.amazonaws.com`, check spam) and taps **Confirm subscription**. Check AWS → SNS → Topics → `wedding-<env>-alerts` → Subscriptions: every address *Confirmed*.
4. Test staging's alarm with the steps in [RUNBOOK → Error Alarms](../RUNBOOK.md#error-alarms).

To change recipients edit the variable and deploy again. The `tofu-plan` job on pull requests reads the same variable.
### Google Cloud Translation

Guest pages and messages are machine-translated into Kannada, Tamil and Hindi by Google Cloud Translation (Spec 4.2, #166). Until this is done the API still starts (the stack writes the placeholder project id `unset`), every catalogue sync leaves strings pending, and Guests see English. Someone with the wedding's Google account, once per wedding (one project serves staging and production, or make one per Environment):

1. In the [Google Cloud console](https://console.cloud.google.com/), create a project (e.g. `wedding-translation`) and note its **project id**. Attach a billing account (the Translation API needs one; this wedding's few hundred strings cost a few rupees).
2. **APIs & Services → Library → Cloud Translation API → Enable.**
3. **IAM & Admin → Service accounts → Create service account** (e.g. `wedding-translator`), and give it **only** the role **Cloud Translation API User** (`roles/cloudtranslate.user`). No other role.
4. On that account, **Keys → Add key → Create new key → JSON**. The file downloads once: it is the secret. Never paste it into chat, an issue or the repo; delete the download when step 5 is done.
5. In AWS SSM Parameter Store (Mumbai), for each Environment (`<env>` is `staging` or `production`):

    | Parameter | Type | Value |
    | :-- | :-- | :-- |
    | `/wedding/<env>/google-project-id` | String (the stack created it with `unset`) | the project id; **Edit**, replace `unset` |
    | `/wedding/<env>/google-translation-key` | **SecureString** | the whole JSON key file's contents |
    | `/wedding/<env>/ops/google-project-id` | String (created by the stack) | the same project id |
    | `/wedding/<env>/ops/google-translation-key` | **SecureString** | the same JSON key |

    The ops function reads only `ops/` and runs the catalogue sync on every deploy, so both copies are needed. OpenTofu never overwrites the project id once set, and never declares the key (`infra/modules/parameters`).
6. Deploy (push to `main` for staging, or run Deploy branch to staging): the deploy's `translate-catalogue` step translates every string. Open a Guest page with `?lang=kn` on staging to check. If strings stay English, see the [RUNBOOK](../RUNBOOK.md#guest-pages-stay-in-english).

Once the project id is a real one, the API **refuses to start** without `google-translation-key` (or with a value that isn't a service account JSON key), naming the setting, never the value. Dev never calls Google: it uses the fake translator.

### Gmail OAuth client

Only when the Gmail account is to be a Sending Account (Spec 4.5, ADR-029; optional, the Wedding domain works without it). A human step ([#194](https://github.com/jaishankarh/dj-wedding-planner-hub/issues/194)); the code never creates it.

1. In the Google Cloud console (a project of your own; the Translation one works), **APIs & Services → Library → Gmail API → Enable.**
2. **OAuth consent screen:** External, app name "Wedding planner", the Super Admin's address as test user (Testing mode is enough for one wedding; add the wedding Gmail address as a test user too). Scope: `https://www.googleapis.com/auth/gmail.send` only.
3. **Credentials → Create credentials → OAuth client ID → Web application.** Authorised redirect URI, one per Environment: `https://<app origin>/api/settings/sending-account/gmail/callback` (staging: `https://staging.<domain>/...`).
4. In SSM Parameter Store (Mumbai), for each Environment:

    | Parameter | Type | Value |
    | :-- | :-- | :-- |
    | `/wedding/<env>/google-oauth-client-id` | String | the client id |
    | `/wedding/<env>/google-oauth-client-secret` | **SecureString** | the client secret |
    | `/wedding/<env>/ops/google-oauth-client-id` | String | the same client id |
    | `/wedding/<env>/ops/google-oauth-client-secret` | **SecureString** | the same client secret |

    The ops function runs the queue worker, so it needs both copies. Both parameters or neither: the API **refuses to start** with one of them (naming the setting, never the value). Never enter the refresh token: Connect Gmail on Settings → Email writes it (`/wedding/<env>/gmail/refresh-token`).
5. Open Settings → Email as the Super Admin, type the wedding Gmail address and tap **Connect Gmail**. A Testing-mode grant expires after 7 days (`invalid_grant`): publish the consent screen to Production (no verification is needed for a send-only app used by one account) before relying on it, or reconnect weekly.

Dev never calls Google: `GET /api/dev/google/authorize` is a fake consent screen and `fake-gmail` the sender.

### Google Maps Platform (place search)

Staff and Guests pick stations, airports, hotels and venues from Google place search (Spec 6.1, #301; the one human step is its own ticket, #302). Until the key exists the API still starts: the stack writes `/wedding/<env>/google-maps-key` as a plain String with the placeholder `unset`, and every place search raises `place_search_unavailable` (`not_set_up`), so a screen can say search isn't set up and offer typing the address. Dev never calls Google: it uses the fake place search (a fixed list of the seed cities' places).

To set it up, once per wedding (one key per Environment is cleaner): in the Google Cloud console create or pick a project with billing, **enable Places API (New)**, create an **API key**, restrict it to that one API (and, once the API's egress address is known, to that), and set a daily quota cap. Then in AWS SSM Parameter Store (Mumbai), for each `<env>`, **edit `/wedding/<env>/google-maps-key`**, change its type to **SecureString** and replace `unset` with the key. OpenTofu never overwrites its value or type. Only the API path holds it: the ops function never searches places. The key is never pasted into chat, an issue or the repo, and is never logged. A search sends Google only the typed text and a session token, never a Guest or Household identity.

### Bill Reading (Bedrock India profile)

Bills are read by Claude on Amazon Bedrock's India inference profile, never anywhere else (Spec 7.2, [ADR-025](../adr/025-bill-reading-by-ai-inside-india-only.md)). Until this is done the API still starts (the stack writes the placeholder profile id `unset`) and every bill waits for entry by hand. A person with the wedding's AWS login, once per account (ticket #258 tracks it):

1. Apply the bootstrap from CloudShell in Mumbai, as in [Bootstrap the AWS account](#bootstrap-the-aws-account), so the region guard allows model calls in Hyderabad (`ModelCallsOnlyInIndia`, [bill-reading](features/bill-reading.md#iam-opentofu)).
2. **Amazon Bedrock (Mumbai) → Model access**: request access to the Anthropic Claude model to use (Anthropic asks for a short use-case form once per account).
3. **Amazon Bedrock → Cross-region inference**: copy the **India** profile's id for that model. It starts with `in.anthropic.`; never use an `apac.` or `global.` one (the API refuses to start with them).
4. In SSM Parameter Store (Mumbai), edit `/wedding/<env>/bill-reader-profile-id` (String, created by the stack with `unset`) and replace `unset` with that id, for each Environment. OpenTofu never overwrites it.
5. Deploy. Check with a seed bill on staging once submitting bills exists (#267); a refusal shows in Read logs as a `bill reading` line with `error_kind`.

### Headcount suggestions (Bedrock)

The AI suggestion beside each Headcount (Spec 6c.1, [ADR-018](../adr/018-headcount-proposals-rules-plus-india-ai.md)) is optional: until this is done only the rules baseline shows. A person with the wedding's AWS login, once (ticket #312):

1. **Amazon Bedrock (Mumbai) → Model access**: request access to a Claude model offered on the **India** inference profile. Prefer a fast one: the app waits 10 seconds.
2. In SSM Parameter Store (Mumbai), for each `<env>`, replace `unset` in `/wedding/<env>/headcount-model-id` (`anthropic.…`) and `/wedding/<env>/headcount-profile-id` (`in.` followed by that model id).
3. Deploy, open a Headcount Item's proposal on staging and check **AI suggestion** shows. Read logs shows a `headcount estimate` line with `outcome` `ok`, else its `error_kind`.
4. **Fallback outside India (leave unset unless the builder decides otherwise).** Apply the bootstrap from CloudShell, enter the model's **global** profile id (`global.anthropic.…`) in `headcount-fallback-profile-id`, deploy again (the deploy grants the permission), then the Super Admin switches it on in Settings → Headcounts.

### Repository variables

GitHub → Settings → Secrets and variables → Actions → **Variables** (GitHub mobile can't edit them; use the browser in "Desktop site" mode). None of them is secret; secrets live in SSM.

| Variable | Set by | Value | Read by |
| :-- | :-- | :-- | :-- |
| `AWS_ROLE_PLAN`, `AWS_ROLE_DEPLOY_STAGING`, `AWS_ROLE_DEPLOY_PRODUCTION`, `TOFU_STATE_BUCKET` | the bootstrap's outputs (#65) | role ARNs, bucket name | CI's `tofu-plan`, every deploy |
| `TECH_DEPUTIES` | #71 | GitHub usernames, comma-separated, no `@` | Deploy production (mentions, forced-deploy issue) |
| `DEPLOY_LOG_ISSUE` | #71 | the Production deploy log issue's number (`77`) | Deploy production's log comment |
| `CHANGE_FREEZE_FROM` | #71, once Ceremony dates are known | `YYYY-MM-DD` (C − 7), else empty or unset | Deploy production ([Change freeze](../RUNBOOK.md#change-freeze)) |
| `PRODUCTION_BASE_URL` | right after the first production deploy (#111) | production's address, e.g. `https://<domain>` | CI's `release-compat` |
| `WEDDING_DOMAIN` | the domain, after the nameservers are delegated ([steps](../RUNBOOK.md#move-the-domains-dns-to-route-53)) | `thedjwedding.com`; empty or unset: no domain | every deploy's `apply-infra` and CI's `tofu-plan`, as `TF_VAR_domain` |
| `WEDDING_ZONE_ID` | the bootstrap's `wedding_zone_id` output | the hosted zone's id; empty: the stack writes no DNS records and the certificate's validation records are added by hand | the same steps, as `TF_VAR_zone_id` |
| `ALERT_EMAILS` | #124 and #151, before backups or alarms matter | the builder's and every Tech Deputy's email addresses, comma-separated (never in the repo) | every deploy's `apply-infra`, as `TF_VAR_alert_emails`: the alerts topic's email subscriptions, which the Error Alarms and the backup alarms share ([Alert recipients](#alert-recipients), [backups](features/backups.md#the-alerts-topic-inframodulesalerts)). Empty: nobody is emailed and the run says so. Each new address must confirm AWS's subscription email |
