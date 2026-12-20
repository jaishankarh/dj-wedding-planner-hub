# Docs site builds

**What it does:** turns the Markdown in `docs/` into a website (search, phone layout, Mermaid diagrams) with MkDocs Material. Two separate builds, because the two areas have different readers ([ADR-026](../../adr/026-docs-site-on-cloudfront-behind-staff-login.md)): the **staff build** is `docs/manuals/` alone, with its own search index; the **full build** is everything else in `docs/` (developer manual, runbook, ADRs, requirements, build plan). The staff sign-in in front of it is the [Docs Pass](docs-pass.md); this page covers the builds and the hosting.

Spec 0.4 (issue #8), tickets #89 (builds) and #95 (hosting and publishing).

## Commands

| Command | What it does |
| :-- | :-- |
| `scripts/dev/docs.sh preview` | Builds both sites, then serves them as they are hosted: full site at `http://127.0.0.1:8002/`, manuals at `/manuals/` (`DOCS_PORT` to change). Open it on the phone through the cloud session's forwarded port. Stop with Ctrl-C. |
| `scripts/dev/docs.sh build` | Both strict builds into `site/staff` and `site/full` (`DOCS_OUT` to change the folder; `DOCS_TEST_BANNER=1` adds the staging TEST banner). |
| `scripts/dev/docs.sh assemble <dir>` | Builds, then lays the site out as it is hosted in `<dir>`: full build at the root, staff build under `manuals/`. This is exactly what is published. |

`scripts/dev/test-all.sh` and the `docs-build` CI job run the tests below, then `docs.sh build`.

## How it works

- `docs-site/` is a uv project (`pyproject.toml`, `uv.lock`) that pins `mkdocs` and `mkdocs-material`; `scripts/dev/setup.sh` installs it with `uv sync --frozen`, from PyPI only. Bump a version by editing `pyproject.toml` and running `uv lock --project docs-site`.
- `docs-site/mkdocs-base.yml` holds the theme, the Mermaid fence (`pymdownx.superfences`) and the strict validation levels. `mkdocs-staff.yml` sets `docs_dir: ../docs/manuals`; `mkdocs-full.yml` sets `docs_dir: ../docs` and excludes `manuals/`.
- Every build runs `--strict`: a broken link, missing anchor or unrecognised link is an error.
- **Manuals link only to other manuals.** The staff site contains nothing else, so a link out of `docs/manuals/` has no target and fails the staff build. Likewise, a page outside `manuals/` can't link into it.
- **Links to files outside `docs/`** (`AGENTS.md`, `ops/…`) and to the ADR folder are written as full GitHub URLs, since they are not pages of the site.
- Built output goes to `site/`, which is gitignored. HTML is never committed.
- New Mermaid diagrams: a fenced block tagged `mermaid`. The diagram in `architecture.md` and `README.md` stays identical in both.

## Hosting

`infra/modules/docs` (called by `infra/modules/stack`, so staging and production differ only in variables) creates, per environment:

- a **private S3 bucket** `wedding-<env>-docs-<account id>`: all public access blocked, encrypted, TLS only, readable only by this CloudFront distribution (origin access control, `AWS:SourceArn` condition);
- a **CloudFront distribution** with one behaviour: every request goes through the **edge function** (viewer-request) before anything is served or cached. HSTS, the docs site's own strict Content Security Policy (`docs` in `security/headers.json`), `Permissions-Policy` and `Cross-Origin-Opener-Policy` always; `X-Robots-Tag: noindex, nofollow` in staging (`noindex`, as in the app's CDN);
- the **edge function** `docs-site/edge/edge.js` with its three placeholders (`__ENVIRONMENT__`, `__DOCS_ORIGIN__`, `__APP_ORIGIN__`) filled by `replace()` in the module, and its **key-value store**;
- SSM parameters the publish step reads: `/wedding/<env>/docs/bucket`, `docs/distribution-id`, `docs/key-value-store-arn` (a `docs/` child, so neither the API's nor the ops function's path sees them).

Hosts: production `docs.thedjwedding.com`, staging `docs.staging.thedjwedding.com`. The `domain` and `zone_id` variables of both roots come from the repository variables `WEDDING_DOMAIN` and `WEDDING_ZONE_ID` ([steps](../../RUNBOOK.md#move-the-domains-dns-to-route-53)); the stack makes the certificate itself (ACM in `us-east-1`, [infrastructure](infrastructure.md#the-wedding-domain-225)), so there is no `docs_certificate_arn` any more. While `domain` is empty the distribution answers on its `cloudfront.net` name, the edge function's docs origin is the placeholder `https://docs.invalid`, and the site is published but **not usable** (a sign-in would redirect to a host that does not exist). The stack always writes `/wedding/<env>/docs-origin` for the API (the same placeholder until the domain is set, so the API starts and agrees with the edge function) and, once `domain` is set, `docs-cookie-domain` (the environment's site host); neither is entered by hand. With a domain but no zone id, add the `docs` DNS records by hand.

### Publishing

`scripts/docs/publish.sh <staging|production> <dir>` (run by the workflows, with that environment's role) reads the three parameters above, copies `docs-pass-key` into the key-value store as `docs-pass-current` and `docs-pass-previous-key` as `docs-pass-previous` (removing the latter outside a rotation), runs `aws s3 sync --delete` of the assembled site and invalidates CloudFront. Keys are never printed (masked in the log) and never in code or state.

- **Staging:** `.github/workflows/deploy-staging.yml` publishes after CI finishes on every push to `main` (its `publish-docs-staging` job, beside the app deploy; skipped until the repository variable `AWS_ROLE_DEPLOY_STAGING` exists). The staging build has the TEST banner (`DOCS_TEST_BANNER`, `docs-site/overrides/main.html`).
- **Production:** only `.github/workflows/deploy-production.yml` (a manual run on `main`, optionally of an earlier commit, which is also how a rollback restores the old docs). A test fails if any other workflow runs the publish step for production.
- The step is the composite action `.github/actions/publish-docs`, not a reusable workflow, because the deploy roles trust the *calling* workflow's file name in the OIDC token (`infra/bootstrap/locals.tf`).

`deploy-production.yml` today contains only the docs job (the API/web deploy joins it with #107); `deploy-staging.yml` also deploys the app (#105). In both, and `tofu apply` of the stacks must have run once (creating the bucket, distribution and parameters) before the first publish.

## Tests

`docs-site/tests/test_docs_builds.py`, run with `uv run --project docs-site pytest docs-site/tests`:

- both builds pass strict;
- the staff search index holds no text from an ADR or the runbook, and the staff site has no restricted pages;
- the full build holds the runbook, ADRs and developer pages, and no manuals;
- a manual that links to `../RUNBOOK.md` fails the staff build;
- the architecture page builds with a Mermaid block;
- built output is gitignored;
- **under the Content Security Policy (#152):** no page of either build has an inline script, inline style or resource from another origin; the theme's inline scripts exist as files (`md-scope.js`, `md-tabbed-target.js`); a page with a diagram loads the vendored Mermaid before the theme's bundle and the file's SHA-256 is the pinned one, pages without a diagram don't load it.

`web/e2e/docs-csp.e2e.ts` (Playwright): builds the site, serves it with the docs headers and checks a page, a manual, the drawn Mermaid diagram and search with no policy violation.

`docs-site/tests/test_diagram.py`: the Mermaid diagram in `README.md` and in `architecture.md` are identical (change both together), and show sessions, the Docs Pass and the edge function.

`docs-site/tests/test_publish.py` (stub `aws`): publish syncs the assembled site with `--delete` and invalidates; keys come only from the environment's own SSM path; the current key is stored and the previous one removed outside a rotation, both stored during one; no key is printed; unknown environments and a site without `manuals/` are refused before any AWS call; only `deploy-production.yml` publishes to production and it never runs on push; `assemble` puts manuals under `manuals/` and the rest at the root; the TEST banner appears only when asked.

`infra/modules/docs/tests/test_docs_module.py` (run by `infra/check.sh` and the `tofu-validate` job): bucket private, encrypted and TLS-only and readable only through the distribution; the edge function is on the only behaviour and uses `cloudfront-js-2.0` with the store; the placeholders are all filled; HSTS and noindex; domain, certificate and zone are optional variables; both roots pass the same variables to the stack.

## Known issues

- **Fixed: the first staging deploy's docs job failed with `ParameterNotFound`.** It ran alongside the deploy, before the stack had written `/wedding/staging/docs/*`. Deploy to staging's docs job now `needs: deploy` (and `!cancelled()`, so it still publishes whatever the deploy's result); `api/tests/test_deploy_staging_workflow.py` pins it. See [troubleshooting](../troubleshooting.md#publish-docs-staging-fails-with-parameternotfound).
- Nothing here has been applied: the module is validated offline only. First apply and first publish need the human steps in [getting-started](../getting-started.md) (re-apply the bootstrap for the new edge-function permissions, enter `docs-pass-key`).
- `aws cloudfront-keyvaluestore` needs the AWS CLI's CRT signing support (SigV4A). If the first publish fails on signing, install `awscrt` on the runner.
- The staging deploy role can edit any key-value store (they have no names or tags IAM can match; same gap as CloudFront policies).
- Until a domain exists the site is published but not usable (above).

- Mermaid diagrams render in the browser; the build only checks the block is emitted and the vendored script loads, so a syntax error in a diagram shows up when you preview, not in the build.
- **The docs site runs under its own Content Security Policy** ([security-baseline.md](security-baseline.md#the-docs-sites-policy)), so the theme is changed to need nothing outside the site: `font: false` (system fonts, no Google Fonts), the theme's inline scripts replaced by files through `overrides/partials/javascripts/` and `overrides/assets/javascripts/`, `tables` writes `align=` not an inline `style`, and Mermaid is vendored (`overrides/assets/javascripts/vendor/`, loaded by `overrides/main.html` only on pages with a diagram; update steps in its `README.md`). An upgrade of `mkdocs-material` can add a new inline script or style: `test_pages_need_no_inline_script_inline_style_or_outside_host` and `web/e2e/docs-csp.e2e.ts` fail when it does. `style-src` also allows inline styles because Mermaid's drawings carry them.
- `docs-build` is one of the Deploy Plan's required checks (`REQUIRED_CHECKS`, since #105): a strict-build failure stops the staging deploy from `main` and production.
