# Infrastructure (the stacks)

**What it does:** defines the staging and production stacks as OpenTofu code from shared modules, so they differ only in variables and a Tech Deputy can rebuild either from the repo. Spec 0.1, ticket #66, on top of the [bootstrap](../getting-started.md) (#64). Decisions: [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md) (OpenTofu, encrypted state), [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (staging holds no real data; deploys by workflow only), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) and [ADR-013](../../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md) (Mumbai only).

**Status:** first increment, plus the wedding domain (#225: Route 53 zone and SES identity in the bootstrap, certificates, CloudFront aliases and DNS records in the stacks). The backup job and the alerts topic are modules here since Spec 0.3 (#121, [backups](backups.md)).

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
    app/            API and ops functions, their roles, log groups, Function URL
    docs/           docs site: private bucket, CloudFront, Docs Pass edge function and key-value store ([docs site](docs-site.md#hosting))
    cdn/            CloudFront: web app from the public bucket, /api/* to the API; edge/app-routes.js (SPA fallback)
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
- **Credentials are split by SSM path.** The API reads `/wedding/<env>/` (non-recursive) and is explicitly denied `/wedding/<env>/ops/`; the ops function reads only `/wedding/<env>/ops/` (its `SSM_PREFIX`), where the migrator URL lives. The backup function reads only `/wedding/<env>/backup/database-url`, and the API and ops roles are explicitly denied `/wedding/<env>/backup/` ([backups](backups.md#the-credential)). OpenTofu creates the non-secret parameters (`private-bucket`, `public-bucket`, `app-origin`, `docs-origin`, later `email-from-domain` and `docs-cookie-domain`) and **never** a SecureString. `app-origin` and `docs-origin` are written by the stack because only it knows them before the domain exists (the `cloudfront.net` address and the `https://docs.invalid` placeholder), and the API refuses to start without them; `infra/modules/parameters/tests/` pins this (#106). The database URLs (app, migrator, backup) are entered by hand, see [getting-started](../getting-started.md#stacks-and-the-ssm-parameters-you-enter-by-hand).
- **Deploys own the Release.** `image_uri` and the `RELEASE` environment variable are in `ignore_changes`, so an apply never reverts a Release; the deploy steps point the functions at each new image.
- **One address.** CloudFront serves the web app from the public bucket and sends `/api/*` to the API's Function URL through origin access control (the URL needs AWS_IAM auth, so only this distribution can call it). `/api/*` is never cached. HSTS is on everywhere.
- **Deep links and refreshes get the app (#101).** A viewer-request CloudFront Function, `wedding-<env>-app-routes` (code in `infra/modules/cdn/edge/app-routes.js`, created by the `cdn` module, runtime `cloudfront-js-2.0`), runs on the web app's default behaviour only. A path whose last segment has no `.` (`/people`, `/sign-in`, `/people/`) is fetched from the bucket as `/index.html`, and the app's router draws the screen. Paths with an extension (`/assets/…`, `/config.json`) and `/api`, `/api/*` keep their path, so a missing asset still answers the bucket's own error (403, as the bucket can't be listed) and an API error keeps its status. `custom_error_response` was not used because it would also replace `/api` errors. The staging deploy role may already manage `wedding-staging-*` functions (`StagingEdgeFunctions` in `infra/bootstrap/staging.tf`); production's role is not limited by name.
- **Writes through CloudFront carry the body's hash (#101).** Origin access control signs requests to the Lambda Function URL, but it cannot sign a body it hasn't buffered, so every POST, PUT, PATCH and DELETE must send `x-amz-content-sha256` (the hex SHA-256 of the body; of the empty string when there is none). The web app's one fetch wrapper adds it ([web shell](web-shell.md#api-calls-the-one-fetch-wrapper)); without it Lambda refuses the write with 403 before it reaches the API.
- **Pull requests get a plan.** The `tofu-plan` job in `ci.yml` runs `tofu plan` for both roots through the read-only plan role (`-lock=false`, never `apply`) and keeps **one** comment, found by a `<!-- tofu-plan -->` marker and updated on every push. It runs only for pull requests from this repository and only once the repository variables `AWS_ROLE_PLAN` and `TOFU_STATE_BUCKET` exist. It is not a required check. `tofu-validate` (fmt and validate) is.

## The wedding domain (#225)

`thedjwedding.com` is registered at GoDaddy; its DNS is a Route 53 hosted zone. Builder's steps: [Move the domain's DNS to Route 53](../../RUNBOOK.md#move-the-domains-dns-to-route-53).

- **Bootstrap** (`infra/bootstrap/dns.tf`, `email.tf`): `aws_route53_zone.wedding` for `var.domain` (`prevent_destroy`) and a CAA record at the apex that allows only Amazon's CAs (`amazon.com`, `amazontrust.com`, `awstrust.com`, `amazonaws.com`) and no wildcard certificates. The SES domain identity is made once in Mumbai and shared by both stacks: Easy DKIM (three CNAME records, 2048-bit), custom MAIL FROM `mail.<domain>` (MX to `feedback-smtp.ap-south-1.amazonses.com`, SPF TXT) and DMARC at `_dmarc.<domain>` (`p=none`, plus `rua=` when `dmarc_report_email` is given at apply: `TF_VAR_dmarc_report_email=<family mailbox> bash cloudshell.sh`; the address is never in the repo). Outputs: `wedding_zone_id` (the `WEDDING_ZONE_ID` repository variable), `nameservers`, `ses_identity`.
- **Certificates** (`infra/modules/certificate`): ACM, DNS-validated, `create_before_destroy`. It writes the validation records into the zone when there is one and waits up to 45 minutes for the certificate to issue. CloudFront needs certificates in `us-east-1`, so each root has a second provider `aws.us_east_1` (same default tags) and the certificate is the only thing made there. Production's covers `thedjwedding.com` and `docs.thedjwedding.com`; staging's `staging.thedjwedding.com` and `docs.staging.thedjwedding.com`. The old input `docs_certificate_arn` is gone.
- **Aliases and records** (`infra/modules/cdn`, `infra/modules/docs`): the app and docs distributions get the alias, the certificate (SNI, `TLSv1.2_2021`) and Route 53 A and AAAA alias records when a zone is set. `app-origin` is `https://<site host>`, `docs-origin` `https://docs.<site host>`, `email-from-domain` the domain, and **`docs-cookie-domain` the environment's site host** (see [Docs Pass](docs-pass.md)). The stack's `url` output is the domain address once set (the deploy's smoke check uses it); `cloudfront_url` and `certificate_validation_records` are new outputs.
- **Empty strings mean "none".** No `domain`: exactly the stack of before (cloudfront.net only, `https://docs.invalid`, `email.invalid`). A domain but no `zone_id`: the certificate and aliases are made, no DNS records, and the apply waits until someone adds the `certificate_validation_records` by hand.
- **IAM limits** (`guard_common` in `infra/bootstrap/guards.tf`, on every deploy and plan role and boundary): a deploy may change records only in the wedding zone, only A, AAAA and CNAME (CAA, MX, TXT, NS and SOA are refused), may never create or delete a hosted zone or touch DNSSEC, and may never touch `*._domainkey.<domain>`, `_dmarc.<domain>` or `mail.<domain>`. Staging may edit only `staging.*` names in that zone, and request or manage only certificates tagged `wedding-env=staging`. ACM stays Mumbai and `us-east-1` only.
- **Tests:** `infra/bootstrap/tests/test_bootstrap.py` (`WeddingDomain`, `DomainPermissions`), `infra/modules/stack/tests/test_domain.py` and `domain.tftest.hcl` (`tofu test` with mock providers: no domain, null, domain without zone, staging with zone, production with zone), `api/tests/test_wedding_domain_workflows.py` (every deploy workflow and CI pass `TF_VAR_domain` and `TF_VAR_zone_id`). `infra/check.sh` runs them.

## Tests

`tofu fmt -check` and `validate` (the `tofu-validate` check) and the plan comment check the OpenTofu code; `infra/check.sh` (run by `tofu-validate` and `scripts/dev/test-all.sh`) also runs the bootstrap IAM tests, the modules' HCL tests and the app edge function's tests. The app distribution's promises are in `infra/modules/cdn/tests/test_cdn_module.py` (the function is named `${var.prefix}app-routes`, runs `cloudfront-js-2.0` from `edge/app-routes.js`, on viewer-request of the default behaviour and never on `/api/*`); `infra/bootstrap/tests/test_bootstrap.py` proves the staging role may create, publish and delete `wedding-staging-app-routes` and none of production's; `infra/modules/cdn/edge/app-routes.test.mjs` (`node --test`) checks the rewrite against a table of paths (screens to `/index.html`; assets, `/config.json` and `/api/...` unchanged; query, headers and cookies untouched) and that the file stays within CloudFront Functions' limits. `api/tests/test_ci_workflow.py` pins what would break quietly: only the plan job may ask for an AWS token or write to pull requests, it runs only for same-repository pull requests, never locks state and never applies. `api/tests/test_ops_lambda.py` pins the app side of the credential split (the API's path never returns the migrator URL).

## Read logs roles (#159)

`infra/bootstrap/logs.tf` creates `wedding-github-logs-staging` and `wedding-github-logs-production`, used only by the Read logs workflow ([logs](logs.md)). Each trusts `read-logs.yml` on `refs/heads/main` (`local.sub_read_logs`, `StringEquals`), carries its Environment's permissions boundary and the shared guards (`guard_common`: Mumbai only, bootstrap kept), and allows only `logs:StartQuery`, `logs:FilterLogEvents` and `logs:DescribeLogGroups` on `arn:aws:logs:ap-south-1:<account>:log-group:/aws/lambda/wedding-<env>-*`, plus `logs:GetQueryResults` and `logs:StopQuery`, which IAM can't limit by resource (a query id is not an ARN), so they take `*`. A `NothingElse` statement denies every other action. `infra/bootstrap/tests/test_bootstrap.py` (`LogsTrust`, `LogsPermissions`) proves: trusted only from that file on `main` (no other branch, workflow, repository or audience), no deploy or plan role trusts it, each reads only its own Environment's log groups, no action beyond the five (no `GetLogEvents`, live tail, export, writes, SSM, S3, KMS, Lambda), Mumbai only, and the boundary. The outputs `role_arns` and `trusted_workflows` list them.

## Known issues and gaps

- **DMARC reports may be few.** Many receivers send reports to a mailbox on another domain (Gmail, say) only if that domain publishes an authorisation record, which Gmail does not.
- **Domain without a zone waits.** With `WEDDING_DOMAIN` set and `WEDDING_ZONE_ID` empty, the apply waits (up to 45 minutes) for validation records nobody has added. Add them by hand from `certificate_validation_records`, or set the zone id.
- **Production's cookie reaches staging's host, and is refused.** Production's Docs Pass cookie (`Domain=thedjwedding.com`) is sent to `staging.thedjwedding.com` too; its name and signed payload carry the environment, so staging refuses it. Staging's cookie is never sent to production.
- **The bootstrap must be re-applied** after #225 for the zone, the SES identity and the new IAM limits.

- **Logs roles: `GetQueryResults` and `StopQuery` take `*`.** A role could read another query's results if it knew the query id (a random id, never printed elsewhere). `DescribeLogGroups` may need `log-group:*` in real AWS; the tool only uses it to find the groups by prefix, and if AWS refuses it the run says so. Neither was tried against AWS before the first run.

- **Not yet run against AWS.** `tofu` is not installable in cloud sessions, so this code was checked for syntax and formatting only (`hclfmt`). Read the first `tofu-validate` result and the first plan comment before trusting it.
- **First apply needs an image.** Lambda can't be created without one, and ECR must exist first. `image_uri` defaults to `unset`; the first deploy applies the registry, pushes the image, then applies the rest with `-var image_uri=<registry>:<sha>`: the deploy runner's `build-image` and `apply-infra` steps do this by themselves ([deploys](deploys.md#build-image), #103).
- **Reserved concurrency can be refused.** A new AWS account's Lambda quota (10) leaves no room to reserve any. If an apply fails on `ReservedConcurrentExecutions`, request a quota increase, or set the variable to `null` for that stack.
- **A write from outside the web app needs the hash too.** Any client calling `/api` through CloudFront with a body (a script, `curl`, a future Android build, if one is added (ADR-003), that doesn't use the web wrapper) must send `x-amz-content-sha256` itself, or Lambda answers 403. Calls straight to the Function URL are refused anyway (AWS_IAM auth).
- **A screen path with a dot** (say `/people/a.b`) is not rewritten and gets the bucket's 403. No screen uses one; keep it that way, or change `app-routes.js` and its table.
- **SSM prefix is `production`**, not `prod` (ADR-020's text says `prod`; the code and the bootstrap guards say `production`). Amend the ADR.
