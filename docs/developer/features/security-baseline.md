# Security baseline

**What it does:** gathers the security controls of Spec 0.2 (#6) that aren't a feature of their own, so a Tech Deputy can see in one place what protects the families' data and who can reach it. Decisions: [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (security baseline), [ADR-005](../../adr/005-guest-uploads-and-id-security.md) (ID Proofs), [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md) (Health Notes), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) (provider-neutral interfaces), [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (the migrator credential stays with the ops function), [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md) (all of it is OpenTofu code).

Other Spec 0.2 tickets add their own sections to this page: [Keys](#keys), [Browser policy and API headers](#browser-policy-and-api-headers), [Scans](#scans), [Least privilege](#least-privilege).

## Keys

Ticket #158. ID Proofs and Health Notes each have their **own KMS key** per Environment, so use of either can be controlled and audited (CloudTrail) apart from everything else, and a backup of the database holds Health Notes only as sealed bytes.

| Key (alias) | Purpose (encryption context `purpose`) | Used by |
| :-- | :-- | :-- |
| `alias/wedding-<env>-id-proofs` | `id_proofs` | ID Proof files in the private bucket (S3 SSE-KMS through the storage purpose), and sealed bytes (Spec 9.1) |
| `alias/wedding-<env>-health-notes` | `health_notes` | Health Notes sealed in the database (Spec 2.4) |

Both keys rotate their material yearly (`enable_key_rotation`) and wait 30 days before deletion. The private bucket keeps its own, separate key for everything else stored there.

### Who can use the keys

The key policies (`infra/modules/keys/main.tf`) are the only grant of use. The account root is named for administration only, so IAM policies can manage the keys but no IAM policy anywhere can grant use of one:

| Principal | On each key |
| :-- | :-- |
| API role (`wedding-<env>-api`) | `kms:Encrypt`, `kms:Decrypt`, `kms:GenerateDataKey`, and only when the encryption context's `purpose` is the key's own (`id_proofs` on the ID Proofs key, `health_notes` on the Health Notes key). Its IAM policy says the same (`IdProofsKey`, `HealthNotesKey`). |
| Deploy role (`wedding-github-deploy-<env>`) | Administers: create, describe, tag, rotate, update the policy, enable, disable, schedule deletion. Never encrypt, decrypt, generate data keys, re-encrypt or create grants. |
| Account root (`arn:aws:iam::<account>:root`), so any IAM principal whose IAM policy allows it | Administers only (the same actions as the deploy role), so a lost deploy role can't leave a key unmanageable. Never encrypt, decrypt, generate data keys, re-encrypt or create grants. |
| Plan role (`wedding-github-plan`) | Reads the configuration (`Describe*`, `Get*`, `List*`) so `tofu plan` works. |
| Ops role (`wedding-<env>-ops`), database backup job, everyone else | No use. (Administration only if an IAM policy granted it through the root statement; none does.) The ops role's IAM policy also denies `kms:*` on both keys (`NeverTheDataKeys`). |

Because the ops function and the backup job can't open sealed bytes, a database dump holds Health Notes only sealed; a restored database still works, because only the API, which holds the keys, opens them.

### How code uses them

Through the providers only, never the KMS SDK ([providers](providers.md#sealed-data)):

- **Sealed data:** `app.state.providers.sealed_data.seal(purpose, context, plaintext)` and `.open(purpose, context, sealed)`. Each seal asks KMS for a fresh data key under the purpose's key, with `{"purpose": <purpose>, **context}` as the encryption context, so a sealed Health Note opens only with the same record id it was sealed for.
- **Storage purpose:** `storage.put("private", key, data, purpose="id_proofs")` writes the file with the ID Proofs key (SSE-KMS, `purpose` in the encryption context, no bucket key so every object is its own audited KMS call).

### Settings

The stack writes the keys' ARNs to SSM (`/wedding/<env>/id-proofs-key-arn`, `/wedding/<env>/health-notes-key-arn`; ARNs are not secret). With the AWS storage or sealed data provider the API refuses to start without them.

### Tests

- `infra/modules/keys/tests/test_keys_module.py` (in `tofu-validate`): one key per purpose with rotation on and per-environment aliases; each key policy, evaluated per principal: the API uses a key only with its own purpose, the deploy role and the account root administer but never use, the plan role only reads, and the ops role, a backup role and `*` get nothing; only the API is ever allowed a use action.
- `infra/modules/app/tests/test_app_policies.py`: the API role's IAM policy uses each key only with its purpose and can't manage them; the ops role gets no use of either key.
- `infra/modules/parameters/tests/test_parameters_module.py`: both ARNs are always written, from the keys module.
- `api/tests/test_sealed_data_contract.py` and the storage purpose tests in `api/tests/test_storage_contract.py`: against the fake and KMS/S3 under moto ([providers](providers.md#tests)).

### Known issues

- **Administration goes through IAM too (decided 2026-12-20, #158).** The key policies name the account root for administration only (`AccountAdministersOnly`), so if the deploy role were deleted or renamed, an account administrator could still change a key policy. The cost: anyone with IAM rights to `kms:PutKeyPolicy` on a key could rewrite the policy to give themselves use; CloudTrail records every policy change. Keep key-policy administration out of every role's IAM policy except the deploy roles'.
- **Not yet applied to AWS.** Checked by `tofu validate` and the HCL tests only; read the first plan comment and the first staging apply.
- Nothing uses the keys yet: Health Notes (Spec 2.4) and ID Proof uploads (Spec 9.1) do.

## Browser policy and API headers

**What it does:** keeps every script, style, font and request of the app on its own origin, so a compromised outside script can never read a relative's page (ticket #152; [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md)), and marks every API answer as never to be cached. The policy is written **once**, in `security/headers.json`, and read by CloudFront, the web app's dev and preview servers and the tests, so a screen that breaks under it fails a test before it reaches a phone.

### The policy file

`security/headers.json` holds:

| Entry | What it is |
| :-- | :-- |
| `app.csp` | The app's Content Security Policy: `default-src 'self'`; `script-src 'self'`; `style-src 'self'`; `img-src 'self' data: blob:`; `font-src 'self'`; `connect-src 'self'`; `object-src 'none'`; `base-uri 'none'`; `form-action 'self'`; `frame-ancestors 'none'`; `upgrade-insecure-requests`. No inline script or style, no `eval`, no other host. |
| `app.dev_additions` | What hot reload needs and nothing else, added **only by `vite` (dev)**: `'unsafe-inline'` for scripts and styles (the React refresh preamble, injected styles) and the dev server's WebSocket. Never in the production build, `vite preview` or CloudFront. |
| `app.widenings` | Per-screen widenings: empty. See below. |
| `docs.csp` | The docs site's own policy, below. |
| `permissions_policy_denied`, `cross_origin_opener_policy` | `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()` and `Cross-Origin-Opener-Policy: same-origin`, sent by both distributions. |

Who reads it:

- **CloudFront.** `infra/modules/cdn` (the app, and `/api/*`) and `infra/modules/docs` call `jsondecode(file("../../../security/headers.json"))` and build the response headers policy: the CSP in `security_headers_config`, `Permissions-Policy` and `Cross-Origin-Opener-Policy` as custom headers (CloudFront has no native field for them). `tofu validate` fails if the file is missing or not JSON, and `infra/modules/cdn/tests/test_security_headers.py` (run by `infra/check.sh`) pins the policy's exact directives, forbids `unsafe-*`, wildcards and plain `http:` in a production policy, checks that both modules read the file and never repeat a directive in HCL, and that every distribution behaviour has a response headers policy.
- **The web app's servers.** `web/headers.ts` builds the same headers for `vite` (dev, with the additions) and `vite preview` (the production build, the exact policy); `web/vite.config.ts` sets them as `server.headers` and `preview.headers`.
- **The Playwright tests.** `scripts/dev/run.sh` with `WEB_MODE=preview` builds the web app and serves the production build under the exact policy; `web/playwright.config.ts` starts it that way, so **every end-to-end test runs under the policy**. `web/e2e/fixtures.ts` is the `test` every spec imports: it fails a test on any `securitypolicyviolation` or "Refused to …" console message, unless the test says `test.use({ expectViolations: true })`.

### Widening the policy for one screen

**Open: direct uploads to S3.** Ceremony Assets (Spec 3.2) and invoices and bills (Spec 7.1, #238) are built to upload straight from the browser to a bucket's regional endpoint, which `connect-src 'self'` blocks on staging and production (dev uploads to the same origin). The builder's choice is pending on #120 (comment 7893442003): add the environment's exact bucket host(s) to `connect-src`, upload in pieces through the API, or a separate fully loaded upload page. Nothing is widened until then; the storage interface hides which answer is chosen from the domain code.

A screen that needs more (place search on Guest pages, Spec 6.1, [ADR-015](../../adr/015-place-search-google-with-manual-pins.md)) is a **named, ADR-referenced entry** in `app.widenings`, never an edit of `app.csp`:

```json
{ "name": "place-search", "adr": "ADR-015", "screens": ["/h", "/g"], "directives": { "connect-src": ["https://places.googleapis.com"] } }
```

To propose one: write or amend the ADR that says why and for which screens; add the entry (`name`, `adr`, `screens`, `directives`); give those paths their own CloudFront behaviour and response headers policy in `infra/modules/cdn` built from the entry (no widening is served yet, so nothing does this today, and `test_no_widening_yet_so_the_cdn_has_nothing_to_serve_for_one` fails the build when an entry is added without that work); make the Playwright route for the screen pass under it. The strict policy stays everywhere else.

### The docs site's policy

`docs.csp` is the same, with `img-src 'self' data:`, and no third-party font or script. The Material theme needed three changes to meet it (all in `docs-site/`, see [docs-site.md](docs-site.md)): its two inline scripts are files (`overrides/assets/javascripts/md-scope.js`, `md-tabbed-target.js`, loaded by overriding the theme's `partials/javascripts/base.html` and `content.html`), Google Fonts is off (`theme.font: false`), and Mermaid, which the theme loads from `unpkg.com`, is **vendored** (`overrides/assets/javascripts/vendor/mermaid.min.js`, version and hash in its `README.md`) and loaded only on pages that have a diagram. **`style-src` also allows `'unsafe-inline'`** on the docs site because Mermaid's drawings carry inline styles; a style cannot run code, `script-src` stays `'self'`, and a test proves the site's own pages use no inline style.

### API headers

`RequestIdMiddleware` (`api/src/wedding_api/request_ids.py`, the outermost middleware) sets `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` on **every** response, replacing any other value: public, signed-in, refused (401, 403, 404, 422, cross-origin) and the 500 it makes itself. CloudFront never caches `/api/*` anyway; the header keeps a shared phone's browser and any proxy from keeping a relative's data.

### Reports

A violation in a browser is reported by the web app's `securitypolicyviolation` listener to `POST /api/client-errors` as `csp_violation` ([logging-and-alarms.md](logging-and-alarms.md#post-apiclient-errors)), so a policy that blocks a real screen on a phone is noticed.

### Tests

- `api/tests/test_api_headers.py`: both headers on a public read and write, three signed-in routes, a 401, a missing link, an unknown path, a Permission refusal (403), a cross-origin refusal and a 422.
- `web/e2e/csp.e2e.ts` (production build, 390 px): the app sends the policy file's headers; **every route of `web/e2e/routes.ts`** loads with no violation and no horizontal scroll; a deliberate inline script is blocked, never runs and is reported to `/api/client-errors` as `csp_violation` (`script-src-elem`, "blocked inline").
- `web/e2e/docs-csp.e2e.ts`: builds the real docs site, serves it with the docs headers, and checks that a page loads, the Mermaid diagram draws and search answers with no violation.
- `docs-site/tests/test_docs_builds.py`: no inline script or style attribute or element and no resource from another origin in either build; the theme's script files exist; a diagram page loads the vendored Mermaid first, the file's SHA-256 is the pinned one and other pages don't load it.
- `infra/modules/cdn/tests/test_security_headers.py`: above.

### Known issues

- **Docs `style-src` allows inline styles** (Mermaid); decided in #152, above.
- **The vendored Mermaid is not scanned.** Trivy reads lock files and this file has none. When updating it, read the new version's advisories (`docs-site/overrides/assets/javascripts/vendor/README.md`).
- **`content.tabs.link` must stay off** in the docs theme: its inline script is not copied to a file, so the policy would block it.
- **Not yet applied to AWS.** The headers are checked by `tofu validate`, the HCL tests and the browsers above; read the first staging apply and open a screen on a phone.

## Scans

**What it does:** stops a production deploy when a dependency or a container image has a high or critical vulnerability, or when a secret was ever committed to the repository (ticket #154). Three CI jobs, each a required check of the Deploy Plan:

| Check | Scans | Fails on |
| :-- | :-- | :-- |
| `dependency-scan` | Every lock file in the repository with Trivy: Python `uv.lock` (`api/`, `docs-site/`) and Node `package-lock.json` (`web/`), development dependencies included (they build what ships) | A high or critical finding that no live Accepted Finding covers |
| `image-scan` | Every container image CI builds, with Trivy: today the API image (`api/Dockerfile`), built from the same base images as `api-image` | The same |
| `secret-scan` | The full git history with gitleaks (`fetch-depth: 0`; default rules) | Any secret, always: a secret can never be accepted |

Any of the three also fails on an expired or malformed Accepted Finding (the two vulnerability scans read the file; the secret scan never does).

**When they run:** on every pull request and every push (`ci.yml`), and once a day on `main` (`.github/workflows/scans-daily.yml`, 00:41 UTC, the same three jobs under the same names). The daily results attach to `main`'s tip, so a vulnerability published after it passed CI turns its check red and the Deploy Plan stops deploying it (see [Deploys](deploys.md#scans-and-accepted-findings)). A daily failure shows in GitHub Actions only; no issue is opened.

**Effect on deploys:** a failed or missing scan stops Deploy production and the staging deploy from `main`, naming the scan; only a Forced Deploy ("force prod") goes past it, marked FORCED. A rollback to a Release from before #154 has no scan results (missing, not failed), and while that Release's production image exists they are waived like every check added later ([the rules](deploys.md#the-rules)).

### How it works

- `scripts/dev/scan.sh install|dependency|image|secret` runs the scanners. `install` builds **Trivy v0.76.2** and **gitleaks v8.30.1** from source with `go install` at those pinned versions, so the Go checksum database verifies the source (no unverified binary download); the CI jobs cache the binaries keyed on the script's hash, so changing a version rebuilds them. It needs Go 1.21 or later (`GOTOOLCHAIN=auto` fetches the newer toolchain Trivy needs). Reports go to `$SCAN_OUT` (default `.dev/scans/`), the result to the job summary.
- **Canaries first:** each scan proves the pinned scanner still catches the planted fixtures in `security/fixtures/` before scanning the repository: `dependency` copies `vulnerable/*.fixture` (a Node lock pinning `lodash` 4.17.15, a uv lock pinning `pyyaml` 5.3) into a temporary folder under their real names and requires both to be reported; `secret` commits the made-up key in `secret/planted.env.fixture` to a scratch repository, deletes it in a second commit, and requires gitleaks (with the repository's own config) to find it in the history. The fixtures carry a `.fixture` suffix so nothing else (Dependabot, the real scans) reads them as lock files, and the real scans leave the folder out (`--skip-dirs security/fixtures`; the one allowlisted path in `.gitleaks.toml`).
- `wedding-scan-gate` (`api/src/wedding_api/scan_gate.py`) decides pass or fail from the scanners' JSON, so the rules are tested code:
  - `vulns REPORT... [--accepted F] [--today D] [--scan NAME] [--summary F]`: fails on any HIGH or CRITICAL finding not covered by a live Accepted Finding (same id and package), and on any expired or malformed entry; lists accepted findings with who accepted them and until when, and entries expiring within 7 days.
  - `check-accepted [--accepted F] [--today D]`: the file alone.
  - `secrets REPORT [--summary F]`: any gitleaks finding fails, listed by rule, file, line and commit, never the secret itself. It takes no accepted list.
  - `canary-vulns REPORT --package NAME...`, `canary-secrets REPORT`: the canaries.
  - Exit 0 pass, 1 fail, 2 a report that isn't scanner JSON.
- **Nothing can quietly accept a secret:** no `.gitleaksignore` (the script refuses to run with one), gitleaks runs with `--ignore-gitleaks-allow` (an inline `gitleaks:allow` comment hides nothing), `.gitleaks.toml` extends the default rules and allowlists only `security/fixtures/`.

### Accepted Findings

`security/accepted-findings.yaml` is the one reviewed list of findings the scans let through (glossary: **Accepted Finding**). It changes only through a pull request, so every entry is reviewed.

```yaml
findings:
  - id: CVE-2025-7458              # as the scan names it: CVE-…, GHSA-…, PYSEC-…
    package: libsqlite3-0          # as the scan names it
    reason: "No fix yet; why it can't hurt us meanwhile"
    accepted_by: "who accepted it"
    expires: 2027-01-19            # at most 30 days ahead
```

- Exactly those five fields; each non-empty; `expires` a date no more than 30 days after the day of the scan. An entry covers its finding up to and including its expiry day.
- An **expired** entry suppresses nothing and fails the scan (even when its finding is gone) until it is fixed, removed or renewed (a new expiry and reason, reviewed again).
- A **malformed** entry (missing field, unknown field, a date too far ahead or not a date, a duplicate) fails the scan.
- A **secret** entry is refused: an id that isn't a vulnerability id (gitleaks rule ids and fingerprints aren't) or `kind: secret` fails with "a secret is rotated, never accepted".

**First run (#154):** `dependency-scan` found `pymdown-extensions` 10.21.3 (CVE-2026-67422, high) in the docs site: fixed by moving to `mkdocs-material` 9.8.2 (pymdown-extensions 14.0.1). `image-scan` found pip's vendored `urllib3`, `msgpack` and `setuptools` in the API image: fixed by removing pip from the final stage (`api/image-check.sh` checks it's gone). It also found 19 high or critical findings in Debian 12 packages of the `python:3.13-slim-bookworm` base with no Debian fix (SQLite, ncurses, systemd libraries, dpkg, gzip, acl, perl-base, zlib's minizip): accepted until 2027-01-19 with the reason for each. A Debian 13 (`trixie`) base had more, not fewer. `secret-scan` found nothing in the history.

### Commands

```sh
scripts/dev/scan.sh install       # once per session; minutes (builds Trivy and gitleaks)
scripts/dev/scan.sh dependency
scripts/dev/scan.sh secret
scripts/dev/scan.sh image         # needs Docker; in a cloud session pass the local stand-ins:
PYTHON_IMAGE=local/python-ca:3.13 ADAPTER_IMAGE=local/lambda-adapter-stub scripts/dev/scan.sh image
uv run --project api wedding-scan-gate check-accepted
```

The stand-in images are built as in [Deploys → Checking the image](deploys.md#checking-the-image) (start `dockerd` first if `docker info` shows no server). Trivy downloads its vulnerability database from `mirror.gcr.io` on each run (about 150 MB).

### Tests

- `api/tests/test_scan_gate.py`: high and critical fail and are named, medium passes; an accepted finding passes, only for its own package; several reports gathered; expired entries suppress nothing and fail (also with their finding gone); expiring today still counts; 30 days ahead allowed, 31 malformed; each malformed shape; a file that isn't a findings list; secrets refused three ways; a gitleaks report fails without printing the secret; `secrets` takes no accepted list; the canaries; the run summary; input errors.
- `api/tests/test_scan_workflows.py`: each scan is a required CI job running its scan; full history for the secret scan; the daily workflow's jobs equal `ci.yml`'s and it only runs on a schedule; pinned versions, checksum-verified builds, cached by the script's hash; HIGH and CRITICAL; fixtures caught by canaries and left out of the real scans; no way to allow a secret; every `package.json` and `pyproject.toml` has a lock file; every image CI builds is scanned.
- `api/tests/test_deploy_plan.py`: a failed or missing scan stops production, FORCED goes past it, scans missing for an older Release are waived, a failed one is not.
- `api/tests/test_api_image.py`: the final stage removes pip.

### Known issues

- `ops/db-backup/Dockerfile` isn't built by CI, so `image-scan` doesn't cover it; its `requirements.txt` (and `infra/bootstrap/tests/requirements.txt`) aren't pinned lock files, which Trivy skips. Add the image to `IMAGES` in `scan.sh` once CI builds it.
- The first CI run couldn't be watched before merge: it was reproduced locally with the same pinned scanners and database, except that the API image used local stand-ins for its base image and Lambda Web Adapter (the session couldn't download them from `public.ecr.aws`). If the real adapter carries a finding, `image-scan` is red on the first run: fix or accept it.
- The scanners are built from source in each job until the cache is warm (several minutes for Trivy); the database download needs `mirror.gcr.io` to answer.
- `mkdocs-material` 9.8 prints that Material for MkDocs reaches end of life on 2027-05-05 (critical fixes until then). The docs builds still pass.

## Least privilege

Ticket #157. A bug or an injected query in the API can read and write rows, but it can't create, alter, drop or truncate a table, and no function's AWS role reaches more than it needs.

### The two database roles

One script, `api/sql/database-roles.sql`, sets them up in every Environment: the Supabase SQL editor in staging and production ([getting-started](../getting-started.md#create-the-supabase-projects-and-database-roles)), `scripts/dev/session-start.sh` in dev, and the API tests' `empty_db` fixture in dev and CI.

| Role | What it can do | Who connects as it |
| :-- | :-- | :-- |
| `wedding_migrator` | Owns schema `public` (and so every table it creates); `CREATE` on the database, so `reset-and-seed` can drop and recreate `public` | `wedding-ops` (`migrate`, `seed`, `reset-and-seed`, `ensure-super-admin`, `sign-out-person`): the ops function in staging and production (`MIGRATOR_DATABASE_URL` from `/wedding/<env>/ops/`), `MIGRATOR_DATABASE_URL` in dev |
| `wedding_app` | `USAGE` on `public`; `SELECT`, `INSERT`, `UPDATE`, `DELETE` on tables and `USAGE`, `SELECT` on sequences, only through the migrator's **default privileges**. No `CREATE`, no `TRUNCATE`, owns nothing | The API (`DATABASE_URL`) everywhere, and the API tests |

- The default privileges belong to the database, not the schema, so they survive `reset-and-seed` dropping and recreating `public`: every table a migration creates is open to the app for rows and nothing more. A migration needs no `GRANT`.
- The script is safe to run again and alongside another run in the same cluster: roles are cluster-wide, so it creates each only if missing (a concurrent creation is ignored); everything else is per database. It sets no passwords: in dev and CI the local cluster trusts `127.0.0.1`; in Supabase they're set by hand afterwards.
- `public` loses `CREATE` for `PUBLIC` (already so on PostgreSQL 15 and later).

**Dev:** `scripts/dev/common.sh` sets `DATABASE_URL` to `wedding_app` and `MIGRATOR_DATABASE_URL` to `wedding_migrator` on `wedding_dev`. A dev database made before the roles is adopted by `scripts/dev/adopt-dev-database.sql` (its tables are handed to the migrator and opened to the app; nothing is dropped). `scripts/dev/pg.sh url` still prints the superuser's URL, for looking around with `psql`.

**Tests:** `empty_db` (in `api/tests/conftest.py`) creates a database, runs the script in it and yields the superuser's URL, which tests use only to check from outside (`query`). They give the app its two URLs with `app_env(app_env="dev", **roles_env(empty_db))`, and `role_url(url, role)` connects as one role. A test that gives only `database_url=` gets migrations run as the app role, which fail with "permission denied for schema public".

### The start-up role check

Outside dev, `create_app` calls `check_app_role` (`api/src/wedding_api/db.py`) before it serves anything. It refuses, with `DatabaseRoleError`, a role that can create in `public` or owns anything in it (directly or through a role it belongs to; a superuser does both). It logs one error naming what the role can do, never the URL, and the API doesn't start: the function answers 502 and the deploy's smoke check fails. See [troubleshooting](../troubleshooting.md#api-refuses-to-start-its-database-role-can-change-the-schema).

- Dev skips the check, so tools can still connect as the superuser.
- **It fails closed.** If the role can't be verified (the database is unreachable), it logs one error (`the API's database role could not be verified`) and refuses with the same `DatabaseRoleError`: an API whose role is unknown never serves. The deploy's smoke check then fails at the 502, and a later cold start runs the check again. In dev the check is skipped, so `/api/health` still reports `database: unreachable` there.

### IAM policies

`infra/modules/app/tests/test_iam_policies.py` (run by `infra/check.sh`, so by `tofu-validate` and `scripts/dev/test-all.sh`) renders each function's inline policy offline with the bootstrap's IAM model (`infra/bootstrap/tests/iam_model.py`), using the inputs the stack passes for staging, and checks:

- the API reads `/wedding/<env>/` and is explicitly denied every action on `/wedding/<env>/ops/` (the migrator credential); the ops function reads only `ops/`;
- no function allows `*` or `<service>:*` on a data service (S3, SSM, KMS, SES, Secrets Manager, DynamoDB, RDS, logs), `NotAction`, `NotResource` or a `*` resource on one, and neither can change IAM, its own code or a key policy;
- the scheduler role can be assumed only by EventBridge Scheduler, its every Allow is `lambda:InvokeFunction` on a named `wedding-<env>-` function (it has none yet), and it can't read parameters, buckets or keys;
- every function role and the scheduler's carry the environment's permissions boundary.

### Tests for least privilege

- `api/tests/test_database_roles.py`: as `wedding_app`, `CREATE TABLE`, `ALTER TABLE`, `DROP TABLE`, `TRUNCATE`, `CREATE SCHEMA` and `DROP SCHEMA` fail and row reads and writes succeed; the migrator owns every table and the schema; the roles survive `reset-and-seed`; the script runs again; the API tests' engine is `wedding_app`; the check accepts `wedding_app` and refuses `wedding_migrator`, the superuser and a table owner, and `create_app` refuses in staging and production (also when the database is unreachable) and starts as `wedding_app` and in dev.
- Every other API test (access tests included) runs the API as `wedding_app`.
- `infra/modules/app/tests/test_iam_policies.py`: above.

### Known issues in least privilege

- **`api-image` and `release-compat` still connect as the superuser.** `api/image-check.sh` runs the image in dev mode against its own throwaway database, and `scripts/dev/release-compat.sh` runs a Release that predates the roles. Neither runs the start-up check (dev); the API tests prove the app role.
- **Backups don't have their read-only role yet** (ADR-024): `ops/db-backup` reads `/wedding/db/backup-url`, set up with the backup job.
- **The roles in Supabase are created by hand** (#68): this ticket only makes dev and CI match them and checks the API's role at start-up.
