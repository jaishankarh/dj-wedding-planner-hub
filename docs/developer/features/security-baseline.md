# Security baseline

**What it does:** the protections every Slice relies on, built in Spec 0.2 (#6): ADR-012, ADR-020, ADR-021, ADR-024. Each part has its own section; other Spec 0.2 tickets add theirs here.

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
