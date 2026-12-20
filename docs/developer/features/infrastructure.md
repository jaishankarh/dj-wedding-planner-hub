# Infrastructure (the stacks)

**What it does:** defines the staging and production stacks as OpenTofu code from shared modules, so they differ only in variables and a Tech Deputy can rebuild either from the repo. Spec 0.1, ticket #66, on top of the [bootstrap](../getting-started.md) (#64). Decisions: [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md) (OpenTofu, encrypted state), [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (staging holds no real data; deploys by workflow only), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) and [ADR-013](../../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md) (Mumbai only).

**Status:** first increment. Still to come in #66: the optional domain (Route 53, ACM in `us-east-1`, SES domain identity, CloudFront aliases). The backup job and the alerts topic are modules here since Spec 0.3 (#121, [backups](backups.md)).

## Layout

```
infra/
  bootstrap/        applied once by hand (state bucket, KMS key, OIDC, roles, boundaries)
  staging/          backend + provider + one `module "stack"` call
  production/       the same call with production's values
  modules/
    stack/          wires the modules below for one environment
    registry/       ECR repository: immutable tags, lifecycle keeps recent Releases
    storage/        private bucket (own KMS key) and public bucket (CloudFront only; CORS for uploads)
    app/            API and ops functions, their roles, log groups, Function URL
    docs/           docs site: private bucket, CloudFront, Docs Pass edge function and key-value store ([docs site](docs-site.md#hosting))
    cdn/            CloudFront: web app from the public bucket, /ceremony-assets/*, /api/* to the API; edge/app-routes.js (SPA fallback)
    email/          SES configuration set
    scheduler/      EventBridge Scheduler group and execution role
    alerts/         SNS alerts topic, email subscriptions from ALERT_EMAILS ([backups](backups.md#the-alerts-topic-inframodulesalerts))
    backup/         backup bucket (Object Lock), backup function, its schedule and two alarms ([backups](backups.md))
    parameters/     SSM parameter names under /wedding/<env>/
```

| | staging | production |
| :-- | :-- | :-- |
| Name prefix | `wedding-staging-` | `wedding-production-` |
| Releases kept in ECR | 10 | 50 |
| Reserved concurrency (API / ops) | none (`null`) | 20 / 2 |
| `X-Robots-Tag: noindex, nofollow` | yes | no |
| Backups kept / locked (days) | 7 / 1 | 30 / 7 |
| Reserved concurrency (backup) | none | 1 |

Every resource carries the tag `wedding-env = <environment>` (provider `default_tags`), and every role it creates carries the environment's permissions boundary from the bootstrap. Both are what the deploy roles' IAM policies match on.

## How it works

- **State:** each root uses the bootstrap's S3 bucket (`terraform { backend "s3" }`, key `<env>/terraform.tfstate`, native locking) and OpenTofu's client-side encryption with `alias/wedding-tofu-state`, so state is encrypted on the runner. The bucket name is not in the repo: pass it at init, `tofu -chdir=infra/staging init -backend-config="bucket=<TOFU_STATE_BUCKET>"`.
- **One image, two functions.** The API function (Lambda Web Adapter) and the **ops function** run the same container image. The ops function's image command is `wedding_api.ops_lambda.handler`, which the image's entrypoint serves to the adapter (see [the API image](deploys.md#the-api-image)); the workflows invoke it with `{"command": "migrate"}` or `{"command": "reset-and-seed"}`.
- **Credentials are split by SSM path.** The API reads `/wedding/<env>/` (non-recursive) and is explicitly denied `/wedding/<env>/ops/`; the ops function reads only `/wedding/<env>/ops/` (its `SSM_PREFIX`), where the migrator URL lives. The backup function reads only `/wedding/<env>/backup/database-url`, and the API and ops roles are explicitly denied `/wedding/<env>/backup/` ([backups](backups.md#the-credential)). OpenTofu creates the non-secret parameters (`private-bucket`, `public-bucket`, `app-origin`, `docs-origin`, later `email-from-domain` and `docs-cookie-domain`, and `google-project-id` under both `/wedding/<env>/` and `/wedding/<env>/ops/` with the placeholder `unset` and `ignore_changes` on its value, so the value set by hand stays) and **never** a SecureString: the Google service account key (`google-translation-key`) is entered by hand ([getting-started](../getting-started.md#google-cloud-translation)). The existing path-wide read grants already let the API and ops functions read them. `app-origin` and `docs-origin` are written by the stack because only it knows them before the domain exists (the `cloudfront.net` address and the `https://docs.invalid` placeholder), and the API refuses to start without them; `infra/modules/parameters/tests/` pins this (#106). The database URLs (app, migrator, backup) are entered by hand, see [getting-started](../getting-started.md#stacks-and-the-ssm-parameters-you-enter-by-hand).
- **Deploys own the Release.** `image_uri` and the `RELEASE` environment variable are in `ignore_changes`, so an apply never reverts a Release; the deploy steps point the functions at each new image.
- **One address.** CloudFront serves the web app from the public bucket and sends `/api/*` to the API's Function URL through origin access control (the URL needs AWS_IAM auth, so only this distribution can call it). `/api/*` is never cached. HSTS is on everywhere.
- **Deep links and refreshes get the app (#101).** A viewer-request CloudFront Function, `wedding-<env>-app-routes` (code in `infra/modules/cdn/edge/app-routes.js`, created by the `cdn` module, runtime `cloudfront-js-2.0`), runs on the web app's default behaviour only. A path whose last segment has no `.` (`/people`, `/sign-in`, `/people/`) is fetched from the bucket as `/index.html`, and the app's router draws the screen. Paths with an extension (`/assets/…`, `/config.json`) and `/api`, `/api/*` keep their path, so a missing asset still answers the bucket's own error (403, as the bucket can't be listed) and an API error keeps its status. `custom_error_response` was not used because it would also replace `/api` errors. The staging deploy role may already manage `wedding-staging-*` functions (`StagingEdgeFunctions` in `infra/bootstrap/staging.tf`); production's role is not limited by name.
- **Ceremony Assets (Spec 3.2, #177).** The same distribution serves `/ceremony-assets/*` from the public bucket with its own cache behaviour: `GET`/`HEAD` only, no viewer-request function (an asset is never answered with the app shell; `app-routes.js` also passes the path through), a cache policy `wedding-<env>-ceremony-assets` of **at most one hour** (`max_ttl` and `default_ttl` 3600, nothing in the cache key but the path) and a response headers policy `wedding-<env>-ceremony-assets` with the app's security headers plus `X-Robots-Tag: noindex` (in production too) and `Content-Security-Policy: sandbox`. The hour is the promise behind the Super Admin's **Delete file**: a deleted asset stops being served within the hour with no invalidation from the app, while a normal asset is still cached close to Guests' phones. Staff upload assets from the browser **straight to the public bucket** with a presigned POST (Lambda Function URLs cap a request at about 6 MB), so the public bucket has a CORS rule allowing `POST` from the app's own origin (`app_origin`) only, and nothing else. The bucket's regional endpoint is the stack output `upload_endpoint` (`https://<bucket>.s3.ap-south-1.amazonaws.com`), the one host the app's Content Security Policy (#152) must allow in `connect-src` for uploads. The API's role already reaches the public bucket.
- **Writes through CloudFront carry the body's hash (#101).** Origin access control signs requests to the Lambda Function URL, but it cannot sign a body it hasn't buffered, so every POST, PUT, PATCH and DELETE must send `x-amz-content-sha256` (the hex SHA-256 of the body; of the empty string when there is none). The web app's one fetch wrapper adds it ([web shell](web-shell.md#api-calls-the-one-fetch-wrapper)); without it Lambda refuses the write with 403 before it reaches the API.
- **Pull requests get a plan.** The `tofu-plan` job in `ci.yml` runs `tofu plan` for both roots through the read-only plan role (`-lock=false`, never `apply`) and keeps **one** comment, found by a `<!-- tofu-plan -->` marker and updated on every push. It runs only for pull requests from this repository and only once the repository variables `AWS_ROLE_PLAN` and `TOFU_STATE_BUCKET` exist. It is not a required check. `tofu-validate` (fmt and validate) is.

## Tests

`tofu fmt -check` and `validate` (the `tofu-validate` check) and the plan comment check the OpenTofu code; `infra/check.sh` (run by `tofu-validate` and `scripts/dev/test-all.sh`) also runs the bootstrap IAM tests, the modules' HCL tests and the app edge function's tests. The app distribution's promises are in `infra/modules/cdn/tests/test_cdn_module.py` (the function is named `${var.prefix}app-routes`, runs `cloudfront-js-2.0` from `edge/app-routes.js`, on viewer-request of the default behaviour and never on `/api/*` or `/ceremony-assets/*`; the asset behaviour reads the public bucket with `GET`/`HEAD`, caches at most an hour by path only and adds noindex and the sandbox CSP; the public bucket's CORS allows `POST` from `var.app_origin` only and the stack passes it and outputs the upload endpoint); `infra/bootstrap/tests/test_bootstrap.py` proves the staging role may create, publish and delete `wedding-staging-app-routes` and none of production's; `infra/modules/cdn/edge/app-routes.test.mjs` (`node --test`) checks the rewrite against a table of paths (screens to `/index.html`; assets, `/config.json`, `/ceremony-assets/...` and `/api/...` unchanged; query, headers and cookies untouched) and that the file stays within CloudFront Functions' limits. `api/tests/test_ci_workflow.py` pins what would break quietly: only the plan job may ask for an AWS token or write to pull requests, it runs only for same-repository pull requests, never locks state and never applies. `api/tests/test_ops_lambda.py` pins the app side of the credential split (the API's path never returns the migrator URL).

## Read logs roles (#159)

`infra/bootstrap/logs.tf` creates `wedding-github-logs-staging` and `wedding-github-logs-production`, used only by the Read logs workflow ([logs](logs.md)). Each trusts `read-logs.yml` on `refs/heads/main` (`local.sub_read_logs`, `StringEquals`), carries its Environment's permissions boundary and the shared guards (`guard_common`: Mumbai only, bootstrap kept), and allows only `logs:StartQuery`, `logs:FilterLogEvents` and `logs:DescribeLogGroups` on `arn:aws:logs:ap-south-1:<account>:log-group:/aws/lambda/wedding-<env>-*`, plus `logs:GetQueryResults` and `logs:StopQuery`, which IAM can't limit by resource (a query id is not an ARN), so they take `*`. A `NothingElse` statement denies every other action. `infra/bootstrap/tests/test_bootstrap.py` (`LogsTrust`, `LogsPermissions`) proves: trusted only from that file on `main` (no other branch, workflow, repository or audience), no deploy or plan role trusts it, each reads only its own Environment's log groups, no action beyond the five (no `GetLogEvents`, live tail, export, writes, SSM, S3, KMS, Lambda), Mumbai only, and the boundary. The outputs `role_arns` and `trusted_workflows` list them.

## Known issues and gaps

- **Logs roles: `GetQueryResults` and `StopQuery` take `*`.** A role could read another query's results if it knew the query id (a random id, never printed elsewhere). `DescribeLogGroups` may need `log-group:*` in real AWS; the tool only uses it to find the groups by prefix, and if AWS refuses it the run says so. Neither was tried against AWS before the first run.

- **Not yet run against AWS.** `tofu` is not installable in cloud sessions, so this code was checked for syntax and formatting only (`hclfmt`). Read the first `tofu-validate` result and the first plan comment before trusting it.
- **First apply needs an image.** Lambda can't be created without one, and ECR must exist first. `image_uri` defaults to `unset`; the first deploy applies the registry, pushes the image, then applies the rest with `-var image_uri=<registry>:<sha>`: the deploy runner's `build-image` and `apply-infra` steps do this by themselves ([deploys](deploys.md#build-image), #103).
- **Reserved concurrency can be refused.** A new AWS account's Lambda quota (10) leaves no room to reserve any. If an apply fails on `ReservedConcurrentExecutions`, request a quota increase, or set the variable to `null` for that stack.
- **A write from outside the web app needs the hash too.** Any client calling `/api` through CloudFront with a body (a script, `curl`, a future Android build, if one is added (ADR-003), that doesn't use the web wrapper) must send `x-amz-content-sha256` itself, or Lambda answers 403. Calls straight to the Function URL are refused anyway (AWS_IAM auth).
- **A screen path with a dot** (say `/people/a.b`) is not rewritten and gets the bucket's 403. No screen uses one; keep it that way, or change `app-routes.js` and its table.
- **SSM prefix is `production`**, not `prod` (ADR-020's text says `prod`; the code and the bootstrap guards say `production`). Amend the ADR.
