# Infrastructure (the stacks)

**What it does:** defines the staging and production stacks as OpenTofu code from shared modules, so they differ only in variables and a Tech Deputy can rebuild either from the repo. Spec 0.1, ticket #66, on top of the [bootstrap](../getting-started.md) (#64). Decisions: [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md) (OpenTofu, encrypted state), [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (staging holds no real data; deploys by workflow only), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) and [ADR-013](../../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md) (Mumbai only).

**Status:** first increment. Still to come in #66: the optional domain (Route 53, ACM in `us-east-1`, SES domain identity, CloudFront aliases). The backup job is #67.

## Layout

```
infra/
  bootstrap/        applied once by hand (state bucket, KMS key, OIDC, roles, boundaries)
  staging/          backend + provider + one `module "stack"` call
  production/       the same call with production's values
  modules/
    stack/          wires the modules below for one environment
    registry/       ECR repository: immutable tags, lifecycle keeps recent Releases
    storage/        private bucket (own KMS key) and public bucket (CloudFront only)
    alarms/         Error Alarms: SNS topic, metric filters, alarms, saved Logs Insights queries (#151)
    keys/           the ID Proofs and Health Notes KMS keys and their key policies (#158)
    app/            API and ops functions, their roles, log groups, Function URL
    docs/           docs site: private bucket, CloudFront, Docs Pass edge function and key-value store ([docs site](docs-site.md#hosting))
    cdn/            CloudFront: web app from the public bucket, /api/* to the API; edge/app-routes.js (SPA fallback)
    email/          SES configuration set
    scheduler/      EventBridge Scheduler group and execution role
    parameters/     SSM parameter names under /wedding/<env>/
```

| | staging | production |
| :-- | :-- | :-- |
| Name prefix | `wedding-staging-` | `wedding-production-` |
| Releases kept in ECR | 10 | 50 |
| Reserved concurrency (API / ops) | none (`null`) | 20 / 2 |
| `X-Robots-Tag: noindex, nofollow` | yes | no |

Every resource carries the tag `wedding-env = <environment>` (provider `default_tags`), and every role it creates carries the environment's permissions boundary from the bootstrap. Both are what the deploy roles' IAM policies match on.

## How it works

- **State:** each root uses the bootstrap's S3 bucket (`terraform { backend "s3" }`, key `<env>/terraform.tfstate`, native locking) and OpenTofu's client-side encryption with `alias/wedding-tofu-state`, so state is encrypted on the runner. The bucket name is not in the repo: pass it at init, `tofu -chdir=infra/staging init -backend-config="bucket=<TOFU_STATE_BUCKET>"`.
- **One image, two functions.** The API function (Lambda Web Adapter) and the **ops function** run the same container image. The ops function's image command is `wedding_api.ops_lambda.handler`, which the image's entrypoint serves to the adapter (see [the API image](deploys.md#the-api-image)); the workflows invoke it with `{"command": "migrate"}` or `{"command": "reset-and-seed"}`.
- **Credentials are split by SSM path.** The API reads `/wedding/<env>/` (non-recursive) and is explicitly denied `/wedding/<env>/ops/`; the ops function reads only `/wedding/<env>/ops/` (its `SSM_PREFIX`), where the migrator URL lives. OpenTofu creates the non-secret parameters (`private-bucket`, `public-bucket`, `app-origin`, `docs-origin`, `email-from-domain`, `id-proofs-key-arn`, `health-notes-key-arn`, and `docs-cookie-domain` once the domain exists) and **never** a SecureString. `app-origin` and `docs-origin` are written by the stack because only it knows them before the domain exists (the `cloudfront.net` address and the `https://docs.invalid` placeholder), and the API refuses to start without them; `infra/modules/parameters/tests/` pins this (#106). The two database URLs are entered by hand, see [getting-started](../getting-started.md#stacks-and-the-ssm-parameters-you-enter-by-hand).
- **ID Proofs and Health Notes have their own keys (#158).** The `keys` module creates `alias/wedding-<env>-id-proofs` and `alias/wedding-<env>-health-notes` with rotation on. Their key policies name only the API role (encrypt, decrypt, generate data keys, and only with the key's own `purpose` in the encryption context), the environment's deploy role and the account root (administer, never use: no IAM policy can grant use) and the plan role (reads). The ops role is also denied both keys in its own policy. The stack passes the deploy and plan role ARNs by their bootstrap names and writes both key ARNs to SSM (`id-proofs-key-arn`, `health-notes-key-arn`). Details and who can do what: [security baseline → Keys](security-baseline.md#keys).
- **Error Alarms (#151).** The `alarms` module creates the Environment's SNS topic (`wedding-<env>-alarms`, output `alarm_topic_arn`), metric filters on the API log group (patterns in `infra/modules/alarms/filters.json`), alarms for API error lines (5 in 5 minutes), Lambda errors and throttles on the API and ops functions (1), failed email sends (1) and client errors (10), and four saved Logs Insights queries. Recipients are the sensitive variable `alarm_recipients` (comma-separated, empty applies with no subscriptions), passed as `TF_VAR_alarm_recipients` from the repository variables `ALARM_RECIPIENTS_STAGING` and `ALARM_RECIPIENTS_PRODUCTION`; no address is ever in the repo. Details: [logging and alarms](logging-and-alarms.md#error-alarms).
- **Deploys own the Release.** `image_uri` and the `RELEASE` environment variable are in `ignore_changes`, so an apply never reverts a Release; the deploy steps point the functions at each new image.
- **One address.** CloudFront serves the web app from the public bucket and sends `/api/*` to the API's Function URL through origin access control (the URL needs AWS_IAM auth, so only this distribution can call it). `/api/*` is never cached. HSTS is on everywhere.
- **Deep links and refreshes get the app (#101).** A viewer-request CloudFront Function, `wedding-<env>-app-routes` (code in `infra/modules/cdn/edge/app-routes.js`, created by the `cdn` module, runtime `cloudfront-js-2.0`), runs on the web app's default behaviour only. A path whose last segment has no `.` (`/people`, `/sign-in`, `/people/`) is fetched from the bucket as `/index.html`, and the app's router draws the screen. Paths with an extension (`/assets/…`, `/config.json`) and `/api`, `/api/*` keep their path, so a missing asset still answers the bucket's own error (403, as the bucket can't be listed) and an API error keeps its status. `custom_error_response` was not used because it would also replace `/api` errors. The staging deploy role may already manage `wedding-staging-*` functions (`StagingEdgeFunctions` in `infra/bootstrap/staging.tf`); production's role is not limited by name.
- **Writes through CloudFront carry the body's hash (#101).** Origin access control signs requests to the Lambda Function URL, but it cannot sign a body it hasn't buffered, so every POST, PUT, PATCH and DELETE must send `x-amz-content-sha256` (the hex SHA-256 of the body; of the empty string when there is none). The web app's one fetch wrapper adds it ([web shell](web-shell.md#api-calls-the-one-fetch-wrapper)); without it Lambda refuses the write with 403 before it reaches the API.
- **Pull requests get a plan.** The `tofu-plan` job in `ci.yml` runs `tofu plan` for both roots through the read-only plan role (`-lock=false`, never `apply`) and keeps **one** comment, found by a `<!-- tofu-plan -->` marker and updated on every push. It runs only for pull requests from this repository and only once the repository variables `AWS_ROLE_PLAN` and `TOFU_STATE_BUCKET` exist. It is not a required check. `tofu-validate` (fmt and validate) is.

- **Browser security headers come from one file (#152).** `infra/modules/cdn` and `infra/modules/docs` build their CloudFront response headers policy (the Content Security Policy, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, plus HSTS and the rest) from `security/headers.json` with `jsondecode(file(...))`, so the files outside `infra/` are part of the OpenTofu input: change them with an infrastructure change, and expect the plan to show the response headers policies. The app policy is on both the web behaviour and `/api/*`. How to read, test and widen it: [security-baseline.md](security-baseline.md#browser-policy-and-api-headers).

## Tests

`tofu fmt -check` and `validate` (the `tofu-validate` check) and the plan comment check the OpenTofu code; `infra/check.sh` (run by `tofu-validate` and `scripts/dev/test-all.sh`) also runs `infra/modules/cdn/tests/test_security_headers.py` (the policy file and both modules' use of it, #152), the bootstrap IAM tests, the modules' HCL tests and the app edge function's tests. The app distribution's promises are in `infra/modules/cdn/tests/test_cdn_module.py` (the function is named `${var.prefix}app-routes`, runs `cloudfront-js-2.0` from `edge/app-routes.js`, on viewer-request of the default behaviour and never on `/api/*`); `infra/bootstrap/tests/test_bootstrap.py` proves the staging role may create, publish and delete `wedding-staging-app-routes` and none of production's; `infra/modules/cdn/edge/app-routes.test.mjs` (`node --test`) checks the rewrite against a table of paths (screens to `/index.html`; assets, `/config.json` and `/api/...` unchanged; query, headers and cookies untouched) and that the file stays within CloudFront Functions' limits. The data keys' policies are pinned by `infra/modules/keys/tests/test_keys_module.py`, the app roles' use of them by `infra/modules/app/tests/test_app_policies.py` (both evaluate the policies with the bootstrap's IAM model, `infra/bootstrap/tests/iam_model.py`), and the key ARN parameters by `infra/modules/parameters/tests/` ([security baseline](security-baseline.md#tests)). `api/tests/test_ci_workflow.py` pins what would break quietly: only the plan job may ask for an AWS token or write to pull requests, it runs only for same-repository pull requests, never locks state and never applies. `api/tests/test_ops_lambda.py` pins the app side of the credential split (the API's path never returns the migrator URL). `infra/modules/alarms/tests/test_alarms_module.py` pins the alarms (thresholds, the topic, recipients from configuration, no address in the repo), and `api/tests/test_alarm_filters.py` the metric filters against real log lines. `infra/modules/app/tests/test_iam_policies.py` renders the API, ops and scheduler roles' policies with the bootstrap's IAM model (`Root(directory, variables)` takes a module's inputs) and checks least privilege: the API denied `ops/`, no wildcard actions or resources on data, the scheduler only invoking named functions ([security baseline](security-baseline.md#iam-policies), #157).

## Known issues and gaps

- **Not yet run against AWS.** `tofu` is not installable in cloud sessions, so this code was checked for syntax and formatting only (`hclfmt`). Read the first `tofu-validate` result and the first plan comment before trusting it.
- **First apply needs an image.** Lambda can't be created without one, and ECR must exist first. `image_uri` defaults to `unset`; the first deploy applies the registry, pushes the image, then applies the rest with `-var image_uri=<registry>:<sha>`: the deploy runner's `build-image` and `apply-infra` steps do this by themselves ([deploys](deploys.md#build-image), #103).
- **Reserved concurrency can be refused.** A new AWS account's Lambda quota (10) leaves no room to reserve any. If an apply fails on `ReservedConcurrentExecutions`, request a quota increase, or set the variable to `null` for that stack.
- **A write from outside the web app needs the hash too.** Any client calling `/api` through CloudFront with a body (a script, `curl`, a future Android build that doesn't use the web wrapper) must send `x-amz-content-sha256` itself, or Lambda answers 403. Calls straight to the Function URL are refused anyway (AWS_IAM auth).
- **A screen path with a dot** (say `/people/a.b`) is not rewritten and gets the bucket's 403. No screen uses one; keep it that way, or change `app-routes.js` and its table.
- **SSM prefix is `production`**, not `prod` (ADR-020's text says `prod`; the code and the bootstrap guards say `production`). Amend the ADR.
