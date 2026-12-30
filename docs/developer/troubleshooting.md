# Troubleshooting

Problems met while building and running the app, with what fixed them. Add an entry for every bug fix that a future developer might hit again.

## A deploy fails with "Not authorized to perform sts:AssumeRoleWithWebIdentity"

The AWS deploy roles (`infra/bootstrap`, ADR-027) trust a workflow only if its OIDC subject claim matches exactly, for example, for production:

```text
repo:jaishankarh@7228666/dj-wedding-planner-hub@1495441903:ref:refs/heads/main:job_workflow_ref:jaishankarh/dj-wedding-planner-hub/.github/workflows/deploy-production.yml@refs/heads/main
```

**First, read what GitHub sent.** Every job that signs in to AWS has a step **Show the OIDC subject** right before the sign-in (`scripts/ci/oidc-subject.py`, #80). It prints the `sub` claim and the subject the role trusts, never the token, and says whether they match:

- *"DOES NOT MATCH … default format"* (e.g. `sub: repo:<owner>/<repo>:pull_request`, with no `job_workflow_ref`): the repository's subject claim template isn't applied. Set it (RUNBOOK → [Fix the AWS sign-in](../RUNBOOK.md#fix-the-aws-sign-in-oidc-subject-claim)) or re-run the bootstrap.
- *"DOES NOT MATCH … ids in the `repo` claim"* (`sub: repo:<owner>@<id>/<repo>@<id>:…`): GitHub names the owner and repository by their immutable ids, and the roles trust something else. **Fixed (#80):** on 2026-12-20 the roles trusted `repo:<owner>/<repo>` while GitHub sent the ids, so every AWS sign-in was refused; `infra/bootstrap` now builds the `repo` part from `github_owner_id` and `github_repository_id` (`gh api repos/<owner>/<repo> --jq '.owner.id, .id'`). If the ids ever change (the repository moved, or was recreated), update those variables and re-run the bootstrap.
- *"matches"* yet the sign-in fails: the AWS side differs from `infra/bootstrap/`: the role's trust policy or the identity provider. Re-run the bootstrap.

Usual causes:

- **The workflow ran from the wrong branch.** Production runs only from `main`; Deploy to staging only from `main`.
- **A workflow file was renamed,** or the AWS sign-in moved into a reusable workflow. `job_workflow_ref` then names a different file. Update `infra/bootstrap/locals.tf` and its tests, and re-run the bootstrap ([getting-started](getting-started.md#bootstrap-the-aws-account)).
- **The repo's subject claim template changed.** Someone reset it, or GitHub changed how subject-claim customisation works. Check it with the `curl` in getting-started, step 8: it must show `"use_default": false` and `["repo", "ref", "job_workflow_ref"]`. Re-running the bootstrap sets it back.

**If GitHub changes subject-claim customisation** (a changelog notice, or the format above changes), **re-check the production role's trust before the next production run.** Go to AWS console → IAM → Roles → `wedding-github-deploy-production` → Trust relationships. The `sub` condition must still name `deploy-production.yml` and `refs/heads/main` exactly, with `StringEquals` and no wildcards. Fix it in `infra/bootstrap/locals.tf` (and the tests) and re-apply the bootstrap. Never widen it to a wildcard to make a deploy pass.

## API refuses to start: its database role can change the schema

**Symptom:** a staging or production deploy fails at smoke with `FAIL api/health: HTTP 502, not JSON`, and the API's log (`aws logs tail /aws/lambda/wedding-<env>-api --since 1h`) shows `the API's database role can change the schema (it can create in schema public; it owns N object(s) in schema public) … Refusing to start` and `DatabaseRoleError`. The same error with `the API's database role could not be verified (the database is unreachable)` means the check could not reach the database at all and, outside dev, refuses rather than start unverified: fix the database URL parameter in SSM or Supabase's availability, then re-run the deploy.

**Why:** outside dev the API checks at start-up that the role in `/wedding/<env>/database-url` can't change the schema (#157, [security baseline](features/security-baseline.md#the-start-up-role-check)). It refuses when that URL connects as `wedding_migrator`, `postgres` or any role that owns a table or can create in `public`. The usual causes: the migrator URL was pasted into `database-url`, the Supabase URL's user is `postgres.<project-ref>` instead of `wedding_app.<project-ref>`, or `wedding_app` was granted another role or a privilege by hand.

**Fix:** put the transaction pooler URL for `wedding_app.<project-ref>` in `/wedding/<env>/database-url` ([getting-started](getting-started.md#create-the-supabase-projects-and-database-roles)); if the roles were never created in that project, run `api/sql/database-roles.sql` in its SQL editor first. Then re-run the deploy. Never grant `wedding_app` more to make the check pass; undo a hand grant with `REVOKE`.

**In dev** the check doesn't run. If `wedding-ops migrate` fails with `permission denied for schema public`, it ran as the app role: `MIGRATOR_DATABASE_URL` is unset (dev then falls back to `DATABASE_URL`). Open a new shell or run `scripts/dev/session-start.sh`, which sets it. In a test, pass `**roles_env(empty_db)` to `app_env`, not `database_url=empty_db`.

## `publish-docs-staging` fails with `ParameterNotFound`

`scripts/docs/publish.sh` reads `/wedding/<env>/docs/bucket`, `docs/distribution-id` and `docs/key-value-store-arn` (written by the stack) and `/wedding/<env>/docs-pass-key` (entered by hand). The step names the parameter it couldn't read.

- **A `docs/…` parameter:** the stack doesn't exist yet, or its apply failed. **Fixed (2026-12-20):** on the first staging deploy the docs job ran *alongside* the deploy and looked before the stack was created; it now waits for the deploy job (`needs: deploy`, still publishing whatever the deploy's result). If it still fails, read the deploy job's `apply-infra` line.
- **`docs-pass-key`:** enter it as a SecureString ([getting-started](getting-started.md#stacks-and-the-ssm-parameters-you-enter-by-hand)).

## A screen is blank or half-drawn: check for a CSP violation

**Symptom:** a screen of the web app (or a docs page) is blank, unstyled or a part of it does nothing, while the API is fine. In Playwright, a test fails with "Content Security Policy violations".

**Cause:** the browser blocked something under the strict Content Security Policy ([security baseline](features/security-baseline.md#browser-policy-and-api-headers)): an inline `<script>` or `style="…"`, a script, font or image from another host, a request to another origin, `eval`. The page's own code never ran or loaded it.

**Fix:**
1. Open the browser's console (or read the failed Playwright message): `Refused to … because it violates the following Content Security Policy directive: "script-src 'self'"` names the directive and the blocked source. In production a phone also reports it: Logs Insights, "client errors by screen and Release", `kind` `csp_violation`, `message` "blocked inline" or the blocked origin, the directive in the exception type ([RUNBOOK](../RUNBOOK.md)).
2. Remove the cause: move inline script to a file, use classes not `style="…"`, install a package instead of loading it from a CDN, call only `/api`.
3. Do not loosen `app.csp` to make it pass. A screen that really needs another origin gets a named, ADR-referenced widening ([how](features/security-baseline.md#widening-the-policy-for-one-screen)).
4. A docs page that broke after a `mkdocs-material` upgrade: the theme added an inline script or style; `docs-site/tests` and `web/e2e/docs-csp.e2e.ts` say which page.
5. `vite` dev allows more than production, so a screen can work in dev and break on the build: run `WEB_MODE=preview scripts/dev/run.sh`.

## The app doesn't open offline

**Symptom:** the app installed on a phone shows the browser's "no internet" page with no signal, or This phone says **Opens without signal: Not yet**.

**Cause:** the service worker isn't active yet on that phone (it installs on the first visit with signal and controls the app from the next load), the browser has no service worker for the site (a private tab, or storage cleared), or `/sw.js` wasn't published or is served stale.

**Fix:**
1. On the phone: open the app with signal, keep it open a minute, close and reopen it, then check This phone again.
2. Check the deployed stack: `curl -sI https://<host>/sw.js` answers 200, `content-type: text/javascript`, `cache-control: no-cache`; `curl -s https://<host>/sw.js | grep -o 'index.html",revision:"[0-9a-f]*'` names a revision. If 403 or missing, the `publish-web` step didn't upload it (see the step's lines in the deploy log) or the build had no `sw.js` (check `vite-plugin-pwa` in `web/vite.config.ts`).
3. Locally: `npm --prefix web run e2e -- e2e/install.e2e.ts` proves the build opens offline under the CSP.
4. A phone stuck on an old version: it shows the Update banner once it checks (hourly, or when the app comes back to the screen); tapping **Update** reloads it. Removing and re-adding the home-screen icon clears everything, including anything waiting to send, so don't suggest it to a Coordinator with waiting actions.

## Refreshing a screen shows a blank page or an XML error

**Symptom:** on staging or production, opening a link such as `/people` or refreshing `/sign-in` shows a blank page, or an XML `AccessDenied` error from S3, instead of the app.

**Cause:** the screen's path was sent to the bucket as a file. The `wedding-<env>-app-routes` CloudFront Function rewrites screen paths (no file extension) to `/index.html`; if it is missing, not published or not associated with the distribution's default behaviour, S3 answers 403 for a file that doesn't exist.

**Fix:** check the stack applied the `cdn` module (`aws_cloudfront_function.app_routes` with `publish = true`, and the `function_association` on `default_cache_behavior`), then invalidate `/*`. Test the rules offline with `node --test infra/modules/cdn/edge/app-routes.test.mjs`. An XML error for a path *with* an extension (`/assets/x.js`) is the real answer for a missing file: the build or upload is incomplete. A 403 on a write (`POST /api/...`) with the app otherwise working is different: the request lacked `x-amz-content-sha256`; see the fetch wrapper in [web-shell](features/web-shell.md#api-calls-the-one-fetch-wrapper).

## A deploy fails at the smoke check

**Symptom:** the last step of a deploy prints `FAIL <check>: <why>` lines and `smoke check FAILED`; the step exits 1. Every failing check is listed, so read all the lines before acting.

| Line | Meaning and what to do |
| :-- | :-- |
| `FAIL config.json: release is 'X', expected 'Y'` | The web app serving the page is an older (or newer) build than the deploy. Check that the `publish-web` step wrote `/config.json` with this commit and that CloudFront was invalidated; a cached `/config.json` is the usual cause. |
| `FAIL api/health: release is 'X', expected 'Y'` | The API still runs the old image: `switch-api` did not point at the new image, or the Lambda alias was not updated. If only this line fails, the web side is fine. |
| `… environment is 'production', expected 'staging'` | Wrong `--base-url` for the environment, or a stack deployed to the wrong place. Stop and check which workflow ran. |
| `FAIL api/health: database is unreachable (HTTP 503)` | The API is up but can't reach Supabase: check the database URL parameter in SSM and Supabase's status. Don't re-run the deploy blindly; migrations may already have run. |
| `FAIL api/health: HTTP 502, not JSON: Internal Server Error` | The API function crashed, usually at start-up because a setting it needs is missing from SSM (it refuses to start without `code-hash-key`, `link-hash-key` (since #155: a first deploy after it fails here until the key is entered), `docs-pass-key`, `super-admin-email`, `super-admin-name` under `/wedding/<env>/`, in staging `email-allow-list`, and the stack-written `app-origin`, `docs-origin`, `email-from-domain`, `id-proofs-key-arn` and `health-notes-key-arn`). A traceback through `check_choices` is a provider setting (`EMAIL_FROM_DOMAIN`, the buckets, the key ARNs); one through `check_sign_in_secrets` is a sign-in setting. One through `check_app_role` (`DatabaseRoleError`) is the database URL's role: see [API refuses to start: its database role can change the schema](#api-refuses-to-start-its-database-role-can-change-the-schema). The ops steps can pass meanwhile: the ops function reads `/wedding/<env>/ops/`. In CloudShell (Mumbai): `aws logs tail /aws/lambda/wedding-<env>-api --since 1h \| grep -i settings` shows the refusal, naming the setting and never a value; `aws ssm get-parameters-by-path --path /wedding/<env>/ --query 'Parameters[].Name'` lists the names present. Add what's missing ([getting-started](getting-started.md)), then re-run the deploy; the stack output `parameters_entered_by_hand` lists them all. |
| `FAIL noindex: …` | Staging only. The CloudFront response-headers policy must add `X-Robots-Tag: noindex`. Staging must never be indexed. |
| `FAIL page shell: / did not return the app` | The bucket or CloudFront is serving an error page instead of the built `index.html`. |
| `could not reach …` | DNS, CloudFront or the Lambda URL is not answering yet or at all. Wait a minute and run the smoke check again by hand (`uv run --project api wedding-smoke-check …`). |

Re-running the smoke check by hand is always safe: it only reads.

## CI: `release-compat` fails

**What it means:** the Release now in production would break on this commit's schema. Deploying it would break production during the deploy (the old API runs on the new schema until `switch-api`) and make a rollback impossible. The job log names the failing checks, e.g. `FAIL GET /api/people: HTTP 500`; the traceback above it names the column or table.

**How to fix:** split the change into expand, then contract (ADR-020). Ship an **expand** migration now (add the new column or table, keep the old one; the new code writes both or reads the new one with a fallback). Only once a Release that no longer uses the old column is in production, ship the **contract** migration (drop it) in a later pull request. Rename = add the new name, copy, switch the code, and drop the old name later. Check locally with `scripts/dev/release-compat.sh --release-dir <checkout of production's Release>` ([deploys](features/deploys.md#migration-compatibility-release-compat)).

Other failures:

| Line | Meaning and what to do |
| :-- | :-- |
| `FAIL migrate: … not in this branch's migrations; merge main …` | Production has a migration this branch doesn't. Merge `main` into the branch. |
| `… gave no answer` / `HTTP …, not the API's health` | `PRODUCTION_BASE_URL` is wrong, or production is down (RUNBOOK). The check never guesses a Release. |
| `… is 'staging', not production` | `PRODUCTION_BASE_URL` points at staging: set it to production's address. |
| `… gave no release` / `… which is not a commit` | Production's `/api/health` doesn't name a commit: it isn't a deployed Release. Check what is serving production. |
| `Passed without checking: … predates #110` (job summary, job green) | Production runs a Release from before #110, which has no smoke of its own. Nothing to fix: the check starts protecting production once a Release from #110 on is deployed. (**Fixed:** before, this failed every pull request with `has no wedding-release-compat smoke`.) |

## Deploy production stops at the live facts

**What you see:** "Gather facts (the live production stack)" fails with `production's /api/health gave no schema revision (…)`.

**Why:** the deploy can't tell which migrations are pending, and won't guess: production's `/api/health` gave no answer, not HTTP 200 (503 = the database is unreachable), or no `database: ok`.

**How to fix:** bring production's database back first ([RUNBOOK → read the logs](../RUNBOOK.md#something-is-failing-read-the-logs)), then run Deploy production again.

**Fixed (#109 review):** a database that answers but was never migrated (`database: ok`, `schema_revision: null`, e.g. the first deploy failed before `migrate`) used to stop here for good. It now counts as empty: every migration is pending and the deploy migrates it. See [deploys](features/deploys.md#production-facts).

## A forced-deploy issue has no assignees

**What you see:** a FORCED run opened **Fix checks bypassed on `<date>`**, but nobody is assigned; the "Open the forced-deploy issue" step (and the run summary) says `warning: GitHub refused assigning …: HTTP 422 …; the issue is open and mentions them`.

**Why:** a handle in the `TECH_DEPUTIES` repository variable isn't a GitHub login that can be assigned here (misspelt, or not a collaborator). GitHub refuses the whole assignment.

**How to fix:** correct `TECH_DEPUTIES` (Settings → Secrets and variables → Actions → Variables) and assign the issue by hand. The issue's body already @-mentions every deputy, so they were notified.

**Fixed (#108 review):** the issue used to be created with its assignees in one call, so a single bad handle (422) meant no issue at all. It is now created first and assigned separately. See [deploys](features/deploys.md#the-forced-deploy-and-its-issue).

## Deploy branch to staging can't be started (not listed, or the dispatch answers 404)

**Symptom:** the workflow is missing from Actions, or `gh api -X POST .../actions/workflows/deploy-branch-staging.yml/dispatches` answers `404 Not Found` (or `422 Workflow does not have 'workflow_dispatch' trigger`).

**Why:** GitHub only lists and dispatches manual workflows that exist on the default branch, and runs the copy on the branch given as `ref`. Before #104 is merged to `main` it can't be started at all; afterwards, a branch cut before that merge doesn't have the file.

**Fix:** merge the workflow to `main`; for an older branch, merge `main` into it and push, or dispatch on `main` with the `ref` input set to the branch (the deploy then uses `main`'s tooling on the branch's code). See [deploys](features/deploys.md#deploy-branch-to-staging).

## A deploy run shows green but its log says FAIL

**What you see:** a Deploy branch to staging run is green, but the "Deploy runner" section of its summary has a `FAIL <step>: …` line, `not run: …`, or a failed smoke check.

**Why:** a step that pipes (`wedding-deploy-run … | tee`) takes the exit code of the last command in the pipe unless `pipefail` is on, and GitHub's default shell (`bash -e {0}`) doesn't set it.

**Fixed:** the workflow sets `defaults.run.shell: bash`, which GitHub runs as `bash --noprofile --norc -eo pipefail {0}`; `api/tests/test_deploy_branch_staging_workflow.py` fails if a step pipes without `pipefail`. In a new workflow, set the same default, or `set -o pipefail` in the step.

## A deploy run also fails at "Add the run to the summary"

**What you see:** a deploy run failed early (for example at "Assume role" or "Gather facts"), and "Add the run to the summary" is red too with `cat: …/run.txt: No such file or directory`.

**Why:** the summary step runs on `always()` and reads the runner's output, which only "Run the plan" wrote; when the runner never ran there was no file.

**Fixed (#107):** every deploy job's first step, "Start the runner log", creates an empty `run.txt`, so the summary step only shows an empty runner section. Read the first failed step instead. `api/tests/test_deploy_production_workflow.py` checks all three deploy workflows. See [deploys](features/deploys.md#known-issues).

## The API didn't start (smoke fails with HTTP 502, or `/api/health` answers 502)

**Read its logs first.** Run **Read logs** with preset `function-start` for that Environment and the last hour or two (RUNBOOK → [Read the logs](../RUNBOOK.md#read-the-logs); an agent can dispatch it itself, no AWS credentials needed). The lines show `INIT_START`/`INIT_REPORT`, the Web Adapter's readiness checks and any traceback, e.g. a provider refusing to start (`build_providers` → `check_choices`, see below). Preset `errors` covers requests that failed after start. If the run says the logs role is missing, the bootstrap needs re-applying from CloudShell.

## The API answers 502 through CloudFront

**What you see:** a request that makes the API answer 500 reaches the browser as CloudFront's 502 (an error page, not the API's JSON).

**Why:** the Web Adapter's `AWS_LWA_ERROR_STATUS_CODES=500` turns a 500 into a failed Lambda invocation. The ops function needs that (a failed command must fail the deploy); on the API function it turns every 500 into a Lambda error, which CloudFront reports as 502.

**Fixed:** the variable is set only in the ops function's environment (`infra/modules/app`), not in the image. If it reappears on the API function (console, image, module), remove it; `api/tests/test_api_image.py` and `infra/modules/app/tests/` pin both sides. A real 502 with this fixed means the function crashed or timed out: read its log group, `/aws/lambda/wedding-<env>-api`, with **Read logs** ([above](#the-api-didnt-start-smoke-fails-with-http-502-or-apihealth-answers-502)).

## CI: `tofu-validate` fails with `UnicodeDecodeError` in `test_no_secrets_in_code`

**Symptom:** `infra/check.sh` passes `tofu validate`, then the bootstrap IAM tests error with `UnicodeDecodeError: 'utf-8' codec can't decode byte …` (#60).

**Why:** `tofu init` unpacks binary provider plugins into `infra/bootstrap/.terraform/`, and the "no secrets in code" test read every file under the root as text. It never showed locally until `tofu init` had run there; CI always runs it first.

**Fixed:** the test skips `.terraform/` (git-ignored) and reads tolerantly. If you add another generated folder under an OpenTofu root, skip it there too.

## CI: the backup round-trip test fails with `unrecognized configuration parameter "transaction_timeout"`

**Symptom:** `api-tests` passes the API tests, then `ops/db-backup` `test_backup_round_trip` fails with `psql … exit status 3` (#60).

**Why:** the runner's `pg_dump` was newer than the PostgreSQL 16 server it restored into, and newer dumps contain `SET transaction_timeout`. The runner image (`ubuntu-latest`) had also moved to a release with no `postgresql-16` package, which broke `scripts/dev/setup.sh` in `e2e-tests`.

**Fixed:** CI pins `ubuntu-24.04` and puts PostgreSQL 16's client tools first on `PATH`. The backup function ships its own PostgreSQL client in its image (`PG_MAJOR` in `ops/db-backup/Dockerfile`, 17), so its dumps need a PostgreSQL 17 or newer target; the restore tool refuses an older one by name ([backups](features/backups.md)).

## `api/image-check.sh` fails in a cloud session with `CERTIFICATE_VERIFY_FAILED` or a blob download error

**Symptom:** building the API image in a Claude Code cloud session stops at `pip install uv` with `self-signed certificate in certificate chain`, or at the base or adapter image with a refused blob download from `public.ecr.aws`.

**Why:** the session's outbound proxy re-signs TLS with its own certificate, which a build container doesn't trust, and it blocks `public.ecr.aws` blobs. GitHub Actions has neither problem, so the `api-image` CI job is unaffected.

**Fix:** build the two local stand-ins and pass them as `PYTHON_IMAGE` and `ADAPTER_IMAGE`, as in [Deploys → Checking the image](features/deploys.md#checking-the-image). Never push those images or bake the proxy certificate into a real build.

## Bootstrap: "no space left on device" in CloudShell

**Symptom:** `bash cloudshell.sh` stops at `tofu init` with `Error while installing hashicorp/aws …: no space left on device`.

**Why:** CloudShell's home folder holds only about 1 GB, and the AWS provider plugin alone is several hundred MB. The first version of the script installed OpenTofu and its plugins there (#65).

**Fixed:** `cloudshell.sh` now keeps the tofu binary and plugins in `/tmp/wedding-tofu` (`TF_DATA_DIR`), deletes a half-installed `.terraform` folder left in the home folder, and checks for about 1.5 GB free before `tofu init`. `/tmp` is wiped when CloudShell ends, which is fine: the plugins are downloaded again, and the state file stays in the repo folder and in the state bucket. If you still hit it, free the home folder with `rm -rf ~/.local/bin/tofu ~/dj-wedding-planner-hub/infra/bootstrap/.terraform` and run the script again.

## Bootstrap: "Resource vendor must be fully qualified and cannot contain regexes"

**Symptom:** the first real `tofu apply` of the bootstrap created everything except the staging role's `staging-only` policy and the `wedding-boundary-staging` policy, both failing with `MalformedPolicyDocument: Resource vendor must be fully qualified and cannot contain regexes` (#65).

**Why:** the staging guard denied anything named `wedding-production-*` with one ARN, `arn:aws:*:*:*:*wedding-production-*`. IAM doesn't allow a wildcard in an ARN's service part. The offline tests in `infra/bootstrap/tests` model IAM matching and accepted it.

**Fixed:** `guards.tf` lists one ARN per service the stacks name resources in (acm, cloudfront, cloudwatch, ecr, events, kms, lambda, logs, scheduler, secretsmanager, ses, sns, sqs, ssm), plus IAM roles and policies. A new test fails on any ARN in the bootstrap whose service isn't spelled out. **A stack that starts using another such service adds a line to the `NoProductionByName` statement in `guards.tf`.** Re-running `cloudshell.sh` after a partly failed apply is safe: the state file in the repo folder remembers what was created, and the plan only adds what's missing.

## Bootstrap: "MalformedPolicyDocument: IAM resource path must either be \*, root, or start with user/, role/, policy/, ..."

**Symptom:** the bootstrap apply fails on the staging deploy role's policy and the staging boundary; other resources apply.

**Why:** an IAM ARN must name its kind of resource. To save characters, the role and policy ARNs of the production guard had been merged into `arn:aws:iam::<account>:*wedding-production-*`, which the offline IAM model accepted.

**Fixed:** `guards.tf` names `role/` and `policy/` separately again, and `PolicyArns` in `infra/bootstrap/tests` fails on any IAM ARN without its kind. Re-run `cloudshell.sh`: the plan only adds what's missing.

## Bootstrap: "LimitExceeded: Maximum policy size exceeded" (or "Cannot exceed quota for PolicySize")

**Symptom:** the bootstrap apply fails on a role's inline policy or a boundary with `LimitExceeded`.

**Why:** IAM caps one role's inline policies together at 10,240 characters, a managed policy (the boundaries) at 6,144 and a trust policy at 2,048, not counting spaces. The staging role and its boundary both carry the whole staging guard, so a new deny statement can push them over (caught before release: the SES statement took the staging role to 10,346).

**Fixed:** the outright denials with no condition are one statement, `BootstrapOnly`, and `PolicySizes` in `infra/bootstrap/tests` renders every policy and fails above 95% of its limit. When it fails, merge statements that have the same effect, condition and resources, or shorten lists with a wildcard that denies no less. Never drop a denial to make room.

## A stack apply fails on `ReservedConcurrentExecutions`

**What you see:** `tofu apply` for a stack fails creating a Lambda function with an error that reserved concurrency would leave too little unreserved.

**Why:** a new AWS account's Lambda concurrency quota is 10, and AWS keeps 10 unreserved, so nothing can be reserved. Production is to reserve 20 / 5 for the API and ops functions once the quota allows ([RUNBOOK](../RUNBOOK.md#a-burst-of-mail-to-rsvp-can-slow-the-site)); until then, and on staging, nothing is reserved.

**Fix:** request a Lambda concurrent-executions quota increase in Service Quotas (Mumbai), or set `api_reserved_concurrency` and `ops_reserved_concurrency` to `null` in that root until it arrives. Put the change in code, not the console ([infrastructure](features/infrastructure.md)).

**Seen (2026-12-20):** the first staging deploy failed here (5 / 1 then). Staging now reserves nothing (`infra/staging/main.tf`; `infra/modules/app/tests/test_roots_concurrency.py` pins both roots). **Before the first production deploy (#111), request the quota increase** (Service Quotas → AWS Lambda → *Concurrent executions*, Mumbai; [which number](../RUNBOOK.md#a-burst-of-mail-to-rsvp-can-slow-the-site)) before setting any reservation, or production fails the same way.

## The first staging deploy fails at smoke: the API refused to start without `EMAIL_FROM_DOMAIN`

**What you see:** every step passes up to `smoke`, which fails on `api/health` (HTTP 502); the API's log shows a traceback through `build_providers` → `check_choices`.

**Why:** with `EMAIL_PROVIDER=aws` the API refuses to start without `EMAIL_FROM_DOMAIN`, and the stack wrote `/wedding/<env>/email-from-domain` only once the wedding domain existed (since wired, #225). Before that, staging couldn't start.

**Fixed (2026-12-20):** the stack always writes it: the domain, else the placeholder `email.invalid`. While `WEDDING_DOMAIN` is unset, SES refuses every send, so **staff can't get sign-in codes on staging**; health, the seed and the app shell work. Never enter this parameter by hand: the stack owns it and the next apply would fail on a parameter that already exists.

## A staging deploy fails at `reset-and-seed`: "the environment marker says nothing"

**What you see:** the deploy log ends with `FAIL reset-and-seed` and `"reason": "the environment marker says nothing; APP_ENV is staging"`.

**Why:** the database has no Environment Marker. On a brand-new Supabase project that was the first deploy's normal state, and the safety check refused it (fixed 2026-12-20: a database with no marker and nothing in schema `public` is now migrated and seeded). If you see it now, `public` holds something (a table, function or type) but no marker: the database was touched by hand or is not the one you meant.

**Fix:** check that `/wedding/staging/ops/migrator-database-url` points at the **staging** Supabase project. If it does and the project holds nothing you need, empty it in the Supabase dashboard (SQL editor: `DROP SCHEMA public CASCADE; CREATE SCHEMA public; GRANT USAGE ON SCHEMA public TO PUBLIC;`, then re-grant the roles from [getting-started](getting-started.md)) and re-run the failed jobs. Never do this to production.

## `scripts/dev/setup.sh` exits 141 right after "OpenTofu v…"

**What you see:** the `e2e-tests` job (or a fresh session's setup) prints `setup: installing OpenTofu …` and the version, then stops with exit code 141 and no `setup: done`.

**Why:** the script runs with `set -o pipefail`, and `tofu version | head -1` can kill `tofu` with SIGPIPE when `head` closes the pipe first. It is a race, so it passed on some machines and failed on the CI runner.

**Fixed:** `setup.sh` captures `tofu version` in a variable instead of piping it. In any script with `pipefail`, don't pipe a command into `head -1` or `grep -q`; capture its output first.

## Staff sign-in: codes don't arrive, or nobody can sign in

**What you see:** a person asks for a code and nothing comes, or every sign-in is refused.

**Why:** (1) the address is unknown, deactivated, or (staging) not on `email-allow-list`: the app answers `200` for all of them on purpose, so look in the logs for `sign-in code sent`, `sign-in code not sent` or `staging email refused` (user id and stream only, never an address). (2) SES is in the sandbox or paused: [RUNBOOK](../RUNBOOK.md#email-isnt-going-out). (3) The rate limit (5 per address, 30 per client address, per hour) is exhausted; behind a shared network the client limit can be hit by several people. (4) The API won't start at all after a deploy: `check_sign_in_secrets` names the missing or short setting (`CODE_HASH_KEY`, `LINK_HASH_KEY`, `DOCS_PASS_KEY`, `APP_ORIGIN`, `SUPER_ADMIN_EMAIL`, `SUPER_ADMIN_NAME`) in the Lambda log. (5) Sign-in succeeds but the next request is `401`: the `__Host-session` cookie needs HTTPS and no `Domain`; over plain `http` outside localhost the browser drops it. (6) Every state-changing request is `403`: the `Origin` is not `APP_ORIGIN` (unset or wrong in staging or production).

**Fix:** check each in that order; the runbook has the wedding-day steps ([codes not arriving](../RUNBOOK.md#sign-in-codes-arent-arriving), [can't sign in](../RUNBOOK.md#a-staff-person-cant-sign-in)).

## Docs site: CloudFront 503, "function … is invalid or could not run"

**What you see:** every page of the docs site answers CloudFront's own `503 ERROR` page, while the app works and the deploy was green (publishing a function doesn't prove it runs).

**Why:** CloudFront's engine could not load or run `docs-site/edge/edge.js`. It accepts less JavaScript than Node: for example `await` inside a call's arguments is a syntax error there.

**Fix:** in the AWS console (CloudFront → Functions → `wedding-<env>-docs-pass` → Test) a test run names the error and line. Correct `edge.js`, add the rule to `docs-site/edge/edge.test.mjs`, and deploy. **Fixed (2026-12-30)** for the first case of this ([Docs Pass](features/docs-pass.md#known-issues)).

## Docs site: redirect loop, or "not open to you" for someone who should get in

**What you see:** opening a docs link bounces between the docs host and the app host, or a signed-in person gets the friendly "isn't open to you" page.

**Why:** (1) a loop means the edge function rejects every pass the app issues: the edge doesn't hold the key the app signs with (after a rotation or a first setup), the environments differ (`APP_ENV` vs the function's `environment`), or the cookie never reaches the docs host (`DOCS_COOKIE_DOMAIN` unset or not the environment's site host, `thedjwedding.com` or `staging.thedjwedding.com`; the browser drops it). (2) **Clock skew:** the app stamps the pass's expiry and CloudFront judges it, so a skew of a few minutes between the two shortens or lengthens a pass, and a larger one makes every pass look expired the moment it arrives, which loops. AWS keeps both clocks right; suspect it only after the key and cookie domain are ruled out, and compare the app's and the edge's view of the time in `docs-site/edge/edge.test.mjs` (expiry is judged to the second). A reader's own phone clock does not matter. (3) "Not open to you" is correct for a manuals pass on a page outside `/manuals/`; the Super Admin gives View Developer Docs (Spec 1.1).

**Fix:** check the key-value store holds the key the app signs with ([rotation](features/docs-pass.md#rotating-the-key)), the cookie domain, and `docs-origin`. Work out which side is wrong with `node --test docs-site/edge/edge.test.mjs` and the vectors, which prove the two agree.

## The tofu plan comment says "failed: Unable to fetch encryption key data"

**What you see:** the `tofu-plan` check is green, but its pull request comment says **staging: failed** and **production: failed**, with `wedding-github-plan … not authorized to perform: kms:GenerateDataKey`.

**Why:** the encrypted state's key provider makes a new data key whenever `tofu` opens the state, a plan included, and the plan role could only decrypt. The check stays green because a failed plan is only reported in the comment.

**Fix:** `infra/bootstrap/plan.tf` now allows `kms:GenerateDataKey` on the state key only; the role still can't write a state file. **Re-apply the bootstrap** from CloudShell ([getting-started](getting-started.md#bootstrap-the-aws-account)), then push to the pull request again.

## Read logs fails: AWS refused the read (AccessDeniedException)

**What you see:** the AWS sign-in step is green, then **Read the logs** ends with `Read logs: AWS refused the read (AccessDeniedException)`.

**Why:** the tool first lists the Environment's log groups with `DescribeLogGroups`. AWS checks that call against an empty log-group ARN (`log-group::log-stream:`), whatever prefix is asked for, and the logs roles allowed it only on `/aws/lambda/wedding-<env>-*` (staging, run 50887818620).

**Fix:** `infra/bootstrap/logs.tf` now allows the list call on `log-group:*` in Mumbai (`ListLogGroups`); reading lines stays limited to the Environment's own groups. Update the CloudShell checkout to `main` and **re-apply the bootstrap** ([getting-started](getting-started.md#bootstrap-the-aws-account)), then run Read logs again. If it is still refused, look the call up in CloudTrail (Mumbai, user name `GitHubActions`): the event names the refused action and resource.

## Deploy fails at apply-infra: `kms:DescribeKey` in us-east-1, `logs:PutQueryDefinition`, or `ParameterAlreadyExists`

**What you see:** `requesting ACM Certificate … not authorized to perform kms:DescribeKey on … us-east-1`; `putting CloudWatch Logs Query Definition … not authorized to perform logs:PutQueryDefinition`; `creating SSM Parameter (/wedding/<env>/…): ParameterAlreadyExists`, or `kms:CreateGrant` on the us-east-1 key (the same bootstrap fix, `AcmKeyGrant`).

**Why:** the first two are the deploy role lacking a permission the stack started needing: fixed in `infra/bootstrap` (`guards.tf`, `staging.tf`) and only live once the bootstrap is re-applied from CloudShell (`infra/bootstrap/cloudshell.sh`). The third happens when a resource changes from one parameter to `for_each` (as `email_from_domain` did): OpenTofu destroys the old address and creates the keyed ones in the same apply, and the create can reach SSM before the delete finishes. The old parameter is then deleted by that same apply, so look in SSM (Mumbai) before touching anything: if `/wedding/<env>/email-from-domain` is gone, just run the deploy again and the stack creates it. Only if it is still there, delete it in the console (its value is written by the stack, never by hand) and run the deploy again.

## Certificate stuck in Pending validation

**What you see:** a deploy's `apply-infra` runs for a long time and fails after 45 minutes waiting for the certificate; in the ACM console (region **us-east-1**) the certificate is *Pending validation*.

**Why:** ACM can't see its validation records. (1) The nameservers aren't delegated: GoDaddy still points somewhere else. (2) `WEDDING_ZONE_ID` is unset or wrong, so the stack wrote no records, or wrote them in another zone. (3) A CAA record elsewhere forbids Amazon (the bootstrap's apex CAA allows it).

**Fix:** run `dig NS thedjwedding.com +short`: it must show the four `awsdns` names from the bootstrap's `nameservers` output, otherwise fix them at GoDaddy and wait. Check `WEDDING_ZONE_ID` equals the `wedding_zone_id` output. With no zone id, add the records from the `certificate_validation_records` output by hand. Then run the deploy again ([steps](../RUNBOOK.md#move-the-domains-dns-to-route-53)).

## SES still in the sandbox

**What you see:** sign-in codes or invitations reach some addresses and not others; the logs show `sign-in code not sent`; SES → Account dashboard says the account is in the sandbox.

**Why:** a new SES account sends only to verified addresses, at most 200 a day. Production access is requested per region.

**Fix:** request production access in **Mumbai (`ap-south-1`)**: [steps](../RUNBOOK.md#move-the-domains-dns-to-route-53) (step 5). Meanwhile, for staging, verify the family mailbox as an SES email identity (SES → Verified identities → Create identity → Email address, click the link) so staging's codes arrive. See also [Email isn't going out](../RUNBOOK.md#email-isnt-going-out).

## Web tests fail now and then with `SyntaxError: "undefined" is not valid JSON`

**Symptom:** `scripts/dev/test-all.sh` (or CI) fails one web unit test that checks a request body after a click, and it passes when run alone.

**Cause:** the app's fetch wrapper hashes a write's body (`crypto.subtle`, async) before sending it, so the request can be recorded a moment after the click. A test that reads the recorded calls straight after the click finds nothing when the machine is busy.

**Fix:** wait for the request: `const put = await sent(calls, (c) => c.path === "/api/..." && c.init?.method === "PUT");` from `web/src/test-calls.ts` (#177). See [web shell](features/web-shell.md#known-issues).


## Web unit tests fail now and then: `"undefined" is not valid JSON`, or a value the test just changed is old

**Symptom:** `npm run test` (part of `scripts/dev/test-all.sh`) fails in a different Households test each run, e.g. `GuestDetails.test.tsx` with `SyntaxError: "undefined" is not valid JSON` or `expected 'veg' to be null`, or a `findBy…` times out; run alone, the file passes.

**Why:** test files run in parallel, and on a busy machine (a cloud session) a test read the recorded `fetch` calls right after clicking **Save**, before the click's async handler had sent the request, or `findBy…` gave up after testing-library's default 1 s.

**Fixed (2026-12-20):** tests wait for the request (`await vi.waitFor(() => calls.find(…) ?? Promise.reject(…))`) and for a changed field to show its new value before saving, and `web/src/test-setup.ts` raises the async wait to 5 s. Write new tests the same way: never read `calls` straight after a click.

**Fixed again (#141):** `Settings.test.tsx`, `IdProofs.test.tsx`, `Overrides.test.tsx`, `RsvpAccess.test.tsx` and `GuestAges.test.tsx` still did `calls.find(…)` straight after a click ("reads the sent request before the handler ran"); each now wraps it in `await vi.waitFor(() => calls.find(…) ?? Promise.reject(…))`.

## A file is refused as over 4 MB

**Symptom:** a Ceremony Asset upload says *"That file is over 4 MB…"* (the screen, before sending) or the API answers `413 {"error": "file_too_large"}`.

**Cause:** every browser upload goes through the API and is capped at 4 MB (`uploads.MAX_UPLOAD_BYTES`, ADR-033): Lambda's request limit is 6 MB after base64 encoding, so a bigger file can't pass. It is not a bug.

**Fix:** make the file smaller, or add a video or an album as an External Link (Photo Album or Live Stream). If bigger files are really needed, see ADR-033's next step (the bucket host in `connect-src`).

## A Hot Period says "Schedule not in place"

**Symptom:** a Hot Period is saved but shows *Schedule not in place* with **Retry**, and a `hot period schedule failed` warning (`code scheduler_refused`) is in the API's log.

**Cause:** the scheduler call failed after the row was saved. In dev the cause is the fake scheduler set to `failing`. In staging or production it is almost always IAM: the API role lacks `scheduler:CreateSchedule`/`UpdateSchedule`/`DeleteSchedule` on `schedule/<group>/hot-period-*` or `iam:PassRole` for the scheduler role, or the three SSM parameters (`schedule-group`, `scheduler-role-arn`, `warm-ping-target-arn`) hold the wrong values (the API refuses to start without them, so a wrong value shows as this).

**Fix:** correct it in `infra/modules/app` (never in the console), deploy, then press **Retry**. Steps: [RUNBOOK → Check a Hot Period's warm pings](../RUNBOOK.md#check-a-hot-periods-warm-pings). Design: [hot-periods.md](features/hot-periods.md).

## The dev stack won't start after merging main: `column … already exists`, or `skipped-unknown-revision`

**Symptom:** `scripts/dev/run.sh` (and so the Playwright run in `scripts/dev/test-all.sh`) exits with `DuplicateColumn: column "…" of relation "…" already exists`, or `session-start.sh` prints `"result": "skipped-unknown-revision"`.

**Why:** a branch's migrations were **re-parented** onto main's newer head (renumbered, as AGENTS.md asks before the final push), but the session's dev database `wedding_dev` had already run them under their old numbers. Its recorded revision now names a different migration, so the next one re-adds a column it already has. Only local dev databases see this: the API tests make a fresh database per test, CI and staging start from a fresh or reset database, and production only ever runs migrations from `main`.

**Fix:** recreate the dev database (seed data only): `source scripts/dev/common.sh && dropdb -h 127.0.0.1 -p "$WEDDING_PG_PORT" -U postgres --force wedding_dev && scripts/dev/session-start.sh`. Seen with Spec 2.3's imports migrations (re-parented twice, now `0039`–`0042`).

## A Bulk email shows Cancelled, or its link doesn't work

**Cancelled: a newer Household Link had been made** (or **revoked**) is deliberate: the link changed after Send and before the email went ([Bulk Runs](features/sending-account.md#bulk-runs-spec-45-191)). A Bulk email's link that stops working right after a rollback to a release from before migration `0047` works again once the newer release is deployed ([magic-links](features/magic-links.md#known-issues)).
