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
    app/            API and ops functions, their roles, log groups, Function URL
    docs/           docs site: private bucket, CloudFront, Docs Pass edge function and key-value store ([docs site](docs-site.md#hosting))
    cdn/            CloudFront: web app from the public bucket, /api/* to the API
    email/          SES configuration set
    scheduler/      EventBridge Scheduler group and execution role
    parameters/     SSM parameter names under /wedding/<env>/
```

| | staging | production |
| :-- | :-- | :-- |
| Name prefix | `wedding-staging-` | `wedding-production-` |
| Releases kept in ECR | 10 | 50 |
| Reserved concurrency (API / ops) | 5 / 1 | 20 / 2 |
| `X-Robots-Tag: noindex, nofollow` | yes | no |

Every resource carries the tag `wedding-env = <environment>` (provider `default_tags`), and every role it creates carries the environment's permissions boundary from the bootstrap. Both are what the deploy roles' IAM policies match on.

## How it works

- **State:** each root uses the bootstrap's S3 bucket (`terraform { backend "s3" }`, key `<env>/terraform.tfstate`, native locking) and OpenTofu's client-side encryption with `alias/wedding-tofu-state`, so state is encrypted on the runner. The bucket name is not in the repo: pass it at init, `tofu -chdir=infra/staging init -backend-config="bucket=<TOFU_STATE_BUCKET>"`.
- **One image, two functions.** The API function (Lambda Web Adapter) and the **ops function** run the same container image. The ops function's image command is `wedding_api.ops_lambda.handler`, which the image's entrypoint serves to the adapter (see [the API image](deploys.md#the-api-image)); the workflows invoke it with `{"command": "migrate"}` or `{"command": "reset-and-seed"}`.
- **Credentials are split by SSM path.** The API reads `/wedding/<env>/` (non-recursive) and is explicitly denied `/wedding/<env>/ops/`; the ops function reads only `/wedding/<env>/ops/` (its `SSM_PREFIX`), where the migrator URL lives. OpenTofu creates the non-secret parameters (`private-bucket`, `public-bucket`, later `email-from-domain`) and **never** a SecureString. The two database URLs are entered by hand, see [getting-started](../getting-started.md#stacks-and-the-ssm-parameters-you-enter-by-hand).
- **Deploys own the Release.** `image_uri` and the `RELEASE` environment variable are in `ignore_changes`, so an apply never reverts a Release; the deploy steps point the functions at each new image.
- **One address.** CloudFront serves the web app from the public bucket and sends `/api/*` to the API's Function URL through origin access control (the URL needs AWS_IAM auth, so only this distribution can call it). `/api/*` is never cached. HSTS is on everywhere.
- **Pull requests get a plan.** The `tofu-plan` job in `ci.yml` runs `tofu plan` for both roots through the read-only plan role (`-lock=false`, never `apply`) and keeps **one** comment, found by a `<!-- tofu-plan -->` marker and updated on every push. It runs only for pull requests from this repository and only once the repository variables `AWS_ROLE_PLAN` and `TOFU_STATE_BUCKET` exist. It is not a required check. `tofu-validate` (fmt and validate) is.

## Tests

No assertions on the OpenTofu code (the builder's choice, spec #5): `tofu fmt -check` and `validate` (the `tofu-validate` check) and the plan comment are the checks. `api/tests/test_ci_workflow.py` pins what would break quietly: only the plan job may ask for an AWS token or write to pull requests, it runs only for same-repository pull requests, never locks state and never applies. `api/tests/test_ops_lambda.py` pins the app side of the credential split (the API's path never returns the migrator URL).

## Known issues and gaps

- **Not yet run against AWS.** `tofu` is not installable in cloud sessions, so this code was checked for syntax and formatting only (`hclfmt`). Read the first `tofu-validate` result and the first plan comment before trusting it.
- **First apply needs an image.** Lambda can't be created without one, and ECR must exist first. `image_uri` defaults to `unset`; the first deploy applies the registry, pushes the image, then applies the rest with `-var image_uri=<registry>:<sha>` (#70).
- **Reserved concurrency can be refused.** A new AWS account's Lambda quota (10) leaves no room to reserve any. If an apply fails on `ReservedConcurrentExecutions`, request a quota increase, or set the variable to `null` for that stack.
- **POST and PUT through CloudFront OAC to a Lambda Function URL** need the client to send `x-amz-content-sha256` (the payload's SHA-256), because CloudFront can't sign a body it hasn't buffered. Nothing in this spec writes yet; the first write endpoint must send it from the web app.
- **No single-page-app fallback yet.** CloudFront `custom_error_response` would also rewrite `/api` errors, and the staging role can't create CloudFront Functions. Decide when the first client-side route exists.
- **SSM prefix is `production`**, not `prod` (ADR-020's text says `prod`; the code and the bootstrap guards say `production`). Amend the ADR.
