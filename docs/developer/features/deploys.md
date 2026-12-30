# Deploys

**What it does:** decides, for every deploy to staging or production, whether it may go and what it does. The rules live in one tested, pure function, the **Deploy Plan**; the deploy workflows only gather facts, ask for a plan and execute its steps. It covers the production gate, the Forced Deploy, the Change Freeze, rollbacks to an earlier Release and notifying the Tech Deputies.

Spec 0.1 (issue #5), ticket #62 (the Deploy Plan), #102 and #103 (the deploy runner), #104 (Deploy branch to staging), #105 (Deploy to staging from `main`), #107 (Deploy production and the Production deploy log), #108 (the Forced Deploy and its `forced-deploy` issue, the Change Freeze in the workflow), #109 (rolling back production and the deploy log's roll back suggestion), #110 (the [release-compat check](#migration-compatibility-release-compat)). Decisions: [ADR-017](../../adr/017-tech-deputies-and-operational-access.md) (Tech Deputies, Change Freeze), [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (production gate, Forced Deploy, forward-only migrations), [ADR-027](../../adr/027-infrastructure-as-code-with-opentofu.md).

## The rules

The three kinds of deploy are `main-to-staging` (every push to `main`, once CI has finished on it), `branch-to-staging` (any branch, on request) and `production` (the **Deploy production** workflow).

| Rule | Production | `main-to-staging` | `branch-to-staging` |
| :-- | :-- | :-- | :-- |
| The run must be from `main` (`workflow_ref`) | Stops otherwise (the OIDC trust refuses the role there anyway) | (always is) | No |
| The commit must be on `main` | Stops otherwise | (always is) | No |
| Every required check must pass (missing counts as failed) | Stops otherwise, unless `force`: then it goes as a **Forced Deploy**, marked FORCED with the failed checks listed. **Waived checks:** when the commit's production image already exists (`production_image_exists`: that exact commit was built for production and let through its gate once, e.g. a rollback), a required check that is **missing** doesn't stop it (it was added to the list after that commit, e.g. `docs-build` and `api-image` before #105, `release-compat` before #110, the three scans before #154); the plan lists them in `waived_checks` and its summary says "Waived", and the run is **not** FORCED. A check that **failed** still stops it. | Stops otherwise (CI must have passed); `force` is ignored | Goes anyway and reports the check results |
| Change Freeze: from `CHANGE_FREEZE_FROM` (inclusive), no pending contract migration | Stops, **even when forced**. A migration without `phase = "expand"` counts as contract. Expand migrations and rollbacks go. | Not frozen | Not frozen |
| Database step | `migrate`, or `skip-migrations-rollback` when the database is at a revision the target code doesn't know (a rollback to an earlier Release) | `reset-and-seed` (the ops function also checks the Environment Marker says staging) | `reset-and-seed` |
| Backup before migrating (Spec 0.3, #122) | `backup` right before `migrate` when migrations are pending and the live database has a schema revision (`database_revision`; absent counts as having one, to be safe). None for an empty or never-migrated database, nothing pending, or a rollback. A failed backup stops the deploy before `migrate`, **even a Forced Deploy** (force is about checks, not runtime steps) | Never (reset and seeded) | Never |
| Image | Reuses the production image for the commit if it still exists (tags are immutable; this is how a rollback gets its old image), else builds its own. Never uses anything a staging run built. | Always builds | Always builds |
| Notifications | Every plan, go or stop: a deploy-log comment mentioning the Tech Deputies. Only a Forced Deploy that goes opens a `forced-deploy` issue. | None | None |

A forced plan that is stopped by `main` or the Change Freeze is not marked FORCED and opens no issue. A forced plan that also had waived checks lists only the failed ones as bypassed (log and issue); the waived ones are named separately. `force` with every check passing is not FORCED either: nothing was bypassed.

The required checks are named in `REQUIRED_CHECKS` in `api/src/wedding_api/deploy_plan.py`: `api-tests`, `web-tests`, `e2e-tests`, `migration-checks`, `tofu-validate`, `docs-build`, `api-image` (these two since #105: a commit whose docs or API image don't build reaches neither staging from `main` nor production) `release-compat` (since #110: the Release in production still works on the commit's schema) and the scans `dependency-scan`, `image-scan` and `secret-scan` (since #154: no high or critical vulnerability that isn't an [Accepted Finding](#scans-and-accepted-findings), no secret in the git history). These are the CI job names the workflows report results under; #6 adds cross-Household access tests.

## How it works

- `api/src/wedding_api/deploy_plan.py`: `plan(request, facts) -> dict`, pure (no database, network or clock; "today" is a fact), plus the CLI `wedding-deploy-plan` (`[project.scripts]` in `api/pyproject.toml`).
- Steps always come in this order; a stopped plan has none:
  `build-image` (left out when the production image is reused), `build-web`, `apply-infra`, one of `reset-and-seed` / `migrate` (with `backup` right before it, see the rules) / `skip-migrations-rollback`, then `ensure-super-admin` and `translate-catalogue` (neither on a rollback), `switch-api`, `publish-web`, `smoke`.

### CLI

```sh
uv run --project api wedding-deploy-plan facts.json      # or pipe the JSON on stdin
uv run --project api wedding-deploy-plan --required-checks
uv run --project api wedding-deploy-plan --summary plan.json   # a printed plan as Markdown
```

`--summary` turns a printed plan into the run summary the workflows write to `$GITHUB_STEP_SUMMARY`: the kind, commit and environment, **Go** or **Stop** with the reasons, FORCED when it is, "Goes anyway" with the failed checks on a branch deploy, a table of every check (pass, or **fail** / **missing** in bold) and the steps. A file that isn't a plan exits 2.

It prints the plan as JSON and exits 0 whenever a plan is printed, go **or** stop, because a stopped production plan still has notifications to send; the workflow reads `decision`. Malformed input exits 2 with `{"error": "..."}`.

Input:

```json
{
  "request": {
    "kind": "production",
    "commit": "<sha>",
    "force": false,
    "requested_by": "Jaishankar in chat via Claude",
    "reason": "Fix the RSVP button",
    "actor": "<github login that started the run>"
  },
  "facts": {
    "workflow_ref": "refs/heads/main",
    "commit_on_main": true,
    "checks": {"api-tests": "pass", "web-tests": "fail", "e2e-tests": "missing"},
    "change_freeze_from": "2027-01-08",
    "today": "2027-01-10",
    "pending_migrations": [{"revision": "0003", "phase": "expand"}],
    "database_revision_known": true,
    "production_image_exists": false,
    "previous_release": "<sha live before this deploy>"
  }
}
```

- `checks` values are `pass`, `fail` or `missing`; a required check left out is missing; extra checks are reported but never stop a deploy.
- `change_freeze_from` is the `CHANGE_FREEZE_FROM` repository variable; empty or `null` means no freeze. `today` is required for production when it is set.
- For production, `workflow_ref` (the ref Deploy production ran from, `GITHUB_REF`) is a required string, and `commit_on_main`, `database_revision_known` and `production_image_exists` are required booleans.
- `previous_release` (optional; the Release live before this deploy, from production's `/api/health`) isn't a rule: the plan echoes it as `previous_release` (else `null`) for the deploy log's compare link. Staging kinds may leave out every fact except `checks` (the staging role can't see production's ECR anyway).
- `requested_by`, `reason` and `actor` are a record for the deploy log, not a control: the controls are write access, the OIDC trust and the checks.

Output (a forced production deploy):

```json
{
  "decision": "go",
  "reasons": [],
  "forced": true,
  "failed_checks": ["web-tests", "e2e-tests"],
  "checks": {"api-tests": "pass", "web-tests": "fail", "e2e-tests": "missing", "migration-checks": "pass", "tofu-validate": "pass"},
  "environment": "production",
  "rollback": false,
  "image": "build",
  "steps": ["build-image", "build-web", "apply-infra", "migrate", "switch-api", "publish-web", "smoke"],
  "notifications": ["deploy-log-comment", "mention-tech-deputies", "open-forced-deploy-issue"],
  "previous_release": "<sha>",
  "request": {"kind": "production", "commit": "<sha>", "...": "echoed as given"}
}
```

A stop has `"decision": "stop"`, one line per broken rule in `reasons` (e.g. `"Change Freeze since 2027-01-08: contract migration 0004 can't ship"`), and `"steps": []`.

## Check results

**What it does:** gives the Deploy Plan its `checks` fact from the GitHub check runs of the commit being deployed (Spec 0.1, #104), so the workflow YAML maps nothing itself. `api/src/wedding_api/deploy_checks.py`:

```sh
gh api --paginate "repos/<owner>/<repo>/commits/<sha>/check-runs?per_page=100" > runs.json
uv run --project api wedding-deploy-checks runs.json        # or pipe it on stdin
```

- Reads one page, a list of pages (`gh api --slurp`) or pages back to back (`--paginate`).
- For each name in `REQUIRED_CHECKS`: the **latest** run counts (the highest id, so a re-run that passed passes); `success` is `pass`; any other conclusion (`failure`, `cancelled`, `timed_out`, `skipped`, `neutral`, ...) is `fail`; still running or never reported is `missing`.
- Prints `{"checks": {...}}` with the required checks only (the deploy's own job is a check run on the same commit, still running) and exits 0. Input that isn't the check-runs API exits 2 with `{"error": "..."}` on stderr.
- The workflow's token needs `checks: read`.

Tests: `api/tests/test_deploy_checks.py`.

## Deploy to staging (main)

**What it does:** every push to `main` ends up on staging, with the seed wedding reset, once CI has finished on that commit (Spec 0.1, #105; ADR-020). `.github/workflows/deploy-staging.yml`. Nobody starts it; a red check stops it.

- **Trigger:** `workflow_run` of the **CI** workflow (`types: [completed]`, `branches: [main]`). It starts only after CI has finished, so it never races it, and it deploys `github.event.workflow_run.head_sha`, the commit CI tested, not whatever `main`'s tip is by then. Tooling and target are that one checkout (no `target/`).
- **Trigger filters** (job `if`, the same on both jobs; filters, not deploy rules): the CI run's `event` is `push` and its `head_repository` is this repository (`branches: [main]` would also match a fork's pull request from its own branch called `main`, and a `workflow_run` job runs with this repository's permissions); its `conclusion` isn't `cancelled` (CI cancels a superseded run on `main`, and the newer commit's CI deploys instead); and `vars.AWS_ROLE_DEPLOY_STAGING` is set.
- **Facts, plan and summary:** as for the branch deploy below, with kind `main-to-staging`, `requested_by` and `actor` the person whose push started CI (`GITHUB_TRIGGERING_ACTOR`) and reason `push to main`. The plan **stops** when any required check didn't pass, with the reason `CI did not pass on main: <checks>`; `--summary` writes that to the run summary first, then the runner refuses the stopped plan and the run fails.
- **Run:** `wedding-deploy-run plan.json` under `vars.AWS_ROLE_DEPLOY_STAGING`, tee'd into the summary, `pipefail` from `defaults.run.shell: bash`.
- **Docs:** a second job, `publish-docs-staging`, still publishes the staging docs of the same commit, whatever CI's result (as before #105).
- **Forced-deploy issues:** a third job, `close-forced-deploy-issues` (#108), with the same push, same-repository and not-cancelled filters but no AWS role (so it runs before the bootstrap too) and `issues: write`, reads the commit's check results and runs `wedding-deploy-forced close` with the CI run's link: the first CI run on `main` where every required check passed closes each open [`forced-deploy` issue](#the-forced-deploy-and-its-issue).
- **Queue:** concurrency group `deploy-staging`, `cancel-in-progress: false`, shared with Deploy branch to staging.
- **Trust:** a `workflow_run` job runs on the default branch, so its OIDC subject is `ref:refs/heads/main` with `deploy-staging.yml@refs/heads/main`, exactly `sub_staging_main` in `infra/bootstrap/locals.tf`. Renaming the file or moving the job into a reusable workflow breaks it.
- **Permissions:** `contents: read`, `checks: read`, `id-token: write` (the closing job: `contents: read`, `checks: read`, `issues: write`).

Tests: `api/tests/test_deploy_staging_workflow.py` (offline, YAML only): the `workflow_run` trigger names the CI workflow exactly, `completed`, `main`; both jobs carry the push, same-repository, not-cancelled and role-variable filters; both check out `workflow_run.head_sha`; the staging role and no other, no secrets; the jobs in this file; the shared queue; the scripts call only `wedding-deploy-checks`, `wedding-deploy-plan` (kind `main-to-staging`, `--summary` before the run) and `wedding-deploy-run`, with no rules or branching; pipes have `pipefail`; the docs job publishes staging. The stop on a red or missing check is tested in `test_deploy_plan.py`.

## Deploy branch to staging

**What it does:** puts any branch, tag or commit on staging with the seed wedding reset (Spec 0.1, #104; ADR-020). `.github/workflows/deploy-branch-staging.yml`, `workflow_dispatch` only. How people start it: [RUNBOOK → Try a branch on staging](../../RUNBOOK.md#try-a-branch-on-staging) (by hand or an agent's `gh api` steps) and the Super Admin manual.

- **Inputs:** `ref` (default empty: the commit the run was started on, i.e. the branch picked under "Use workflow from") and `reason` (for the record). The run is titled `Deploy <ref> to staging`.
- **Two checkouts.** The workflow's own commit supplies the deploy tooling (plan, checks, runner); the requested ref is checked out in `target/` and is what gets built and applied (`--web-dir target/web --api-dir target/api --infra-dir target/infra`). With `ref` empty they are the same commit. So deploying an old branch from `main` uses `main`'s rules on the old branch's code.
- **Facts:** the target's commit (`git -C target rev-parse HEAD`) and its check results (`wedding-deploy-checks` on the check-runs API). `jq` only assembles them into `{"request": {"kind": "branch-to-staging", "commit", "force": false, "requested_by", "reason", "actor"}, "facts": {"checks"}}`; `requested_by` and `actor` are `GITHUB_TRIGGERING_ACTOR`. No migration facts: `reset-and-seed` drops everything, so `wedding-deploy-facts` isn't needed here.
- **Plan and summary:** `wedding-deploy-plan` prints the plan (also into the log); `--summary` writes it to the run summary **before** anything is deployed, so a failed run still shows the checks. A branch deploy always goes: failed and missing checks are listed, never a stop.
- **Run:** after `configure-aws-credentials` with `vars.AWS_ROLE_DEPLOY_STAGING` (the only role it names), `wedding-deploy-run plan.json` with `TOFU_STATE_BUCKET` from the repository variable. Its output is tee'd and added to the summary even when it fails; the workflow's `defaults.run.shell: bash` adds `pipefail`, so a failed run still fails the step. `reset-and-seed` runs in AWS through the ops function, which refuses anything whose Environment Marker isn't staging.
- **Queue:** concurrency group `deploy-staging`, `cancel-in-progress: false`, shared with `deploy-staging.yml`: staging deploys never overlap and none is cancelled mid-run (GitHub keeps one waiting run per group; a third replaces the second while it waits).
- **Trust:** the staging role trusts `deploy-branch-staging.yml` on any `refs/heads/*` (`sub_staging_branch` in `infra/bootstrap/locals.tf`, tested in `infra/bootstrap/tests/test_bootstrap.py`). The job assuming it must stay in this file (no reusable workflow), or the OIDC subject changes. Running it from a tag or pull-request ref is refused; deploying a tag or commit through the `ref` input works.
- **Permissions:** `contents: read`, `checks: read`, `id-token: write`.

Tests: `api/tests/test_deploy_branch_staging_workflow.py` (offline, YAML only): `workflow_dispatch` only with an optional empty `ref`; the target checkout; the staging role and no other, no secrets; the job in this file; the shared queue, equal to `deploy-staging.yml`'s; every step that pipes runs with `pipefail`; every workflow file parses as YAML; its scripts call only `wedding-deploy-checks`, `wedding-deploy-plan` (kind `branch-to-staging`, `--summary` to the run summary) and `wedding-deploy-run`, with no `tofu`, `docker`, `aws`, `npm`, step names, `decision` or branching; the summary before the run. Real staging runs prove the rest.

## Deploy production

**What it does:** puts a commit on `main` on production (Spec 0.1, #107; ADR-017, ADR-020). `.github/workflows/deploy-production.yml`, `workflow_dispatch` only: the builder or a Tech Deputy in GitHub (web or mobile), or an agent on the builder's own command in chat (AGENTS.md). How people start it: [RUNBOOK → Deploy production](../../RUNBOOK.md#deploy-production) and the Super Admin manual. Rolling back is the same workflow with an earlier commit: [Rolling back production](#rolling-back-production).

- **Inputs:** none required, so a Tech Deputy can roll back from GitHub mobile with only `commit`. `commit` (default empty: the tip of `main`, the commit the run started on), `requested_by` (default: whoever started the run), `reason`, and `force` (boolean, default `false`; set only on the builder's "force prod" or by the builder or a Tech Deputy themselves). `force` reaches the plan as `request.force` (`jq --argjson`) and nothing else reads it: [Forced Deploy](#the-forced-deploy-and-its-issue). The run is titled `Deploy <commit or main> to production`.
- **Four jobs**, so that code not on `main` never runs where the production role can be had (any step of a job with `id-token: write` could ask for it):

| Job | AWS role | Does |
| :-- | :-- | :-- |
| `production-facts` (`facts`) | none (`contents: read`, `checks: read`) | Checks out the tooling (this run's commit) and the target in `target/`. Gathers `commit_on_main` (`gh api compare/main...<commit>` → `wedding-deploy-production-facts on-main`), the check results (`wedding-deploy-checks`), the target's migration chain (`wedding-deploy-facts --chain --script-location target/api/src/wedding_api/migrations`: the target's Python runs here), `workflow_ref` (`GITHUB_REF`), `change_freeze_from` (`vars.CHANGE_FREEZE_FROM`) and `today` (in India). Outputs the full commit, the facts and the chain. |
| `deploy-production` (`deploy`) | production | Starts the runner log, assumes `vars.AWS_ROLE_DEPLOY_PRODUCTION`, then with this checkout's (main's) tooling and `infra/production` only: `wedding-deploy-production-facts live` ([production facts](#production-facts)), the plan (`production`) into the run summary, then `wedding-deploy-run` with `--web-dir target/web --api-dir target/api --infra-dir target/infra --failed-step-file "$RUNNER_TEMP/failed-step.txt"`. Only the runner touches the target, and it refuses a stopped plan, so a stop fails this job. Outputs the plan and `failed_step` (read by "Add the run to the summary", `always()`; the file is created empty first). |
| `production-deploy-log` (`log`) | none (`contents: read`, `issues: write`) | `if: always()`: renders the comment with `wedding-deploy-log --failed-step "$FAILED_STEP"` ([the deploy log](#the-production-deploy-log)), adds it to the run summary and posts it on issue `vars.DEPLOY_LOG_ISSUE`. An unset variable fails the step by name (`${DEPLOY_LOG_ISSUE:?…}`). Then, on `!cancelled()` (even if the comment failed), `wedding-deploy-forced open` opens the [`forced-deploy` issue](#the-forced-deploy-and-its-issue) of a Forced Deploy. |
| `publish-docs-production` (`docs`) | production | After a deploy that went out only (`needs: deploy`): publishes the docs of the deployed commit. |

- **Its own image and bundle:** the runner builds `wedding-production-app:<commit>` and the web bundle from `target/`; nothing a staging run built is used. An existing production image for the commit is reused (the plan's `image: reuse`).
- **Queue:** concurrency group `deploy-production`, `cancel-in-progress: false`: production runs never overlap and none is cancelled mid-run.
- **Trust:** the production role trusts this file on `refs/heads/main` only (`sub_production` in `infra/bootstrap/locals.tf`), so the `deploy` and `docs` jobs must stay in this file. Started from another branch, the role is refused at "Assume role" and the log says the run failed before a plan; the plan's own `workflow_ref` rule is the second lock.
- **Permissions:** the workflow default is `contents: read`; each job adds only what it needs (above).

Tests: `api/tests/test_deploy_production_workflow.py` (offline, YAML only): `workflow_dispatch` with `commit`, `requested_by`, `reason` and a boolean `force` defaulting to off that only the plan reads; its own never-cancelled queue; the production role and no other, no secrets; the jobs in this file; `id-token: write` exactly on the jobs that assume the role; the facts job has no role and gathers `on-main`, checks, the chain from `target/api` and `GITHUB_REF`; the deploy job touches nothing in `target/` before "Run the plan"; scripts call only the deploy commands, with no `tofu`, `docker`, `aws`, `npm`, `migrate`, `decision`, `refs/heads/main` or branching; the plan in the summary before the run; the log job on `always()`, with the variables, inputs and job results, and failing loudly without `DEPLOY_LOG_ISSUE`; docs only after the deploy; `pipefail`; the runner log started first; no input required (a roll back with only `commit`); the runner's failed step reaching the log through the deploy job's `failed_step` output, with no step names in the log job.

## Production facts

**What it does:** gives a production plan the facts only GitHub and the live stack know (#107). `api/src/wedding_api/deploy_production_facts.py`, two subcommands for the two jobs above:

```sh
gh api "repos/<owner>/<repo>/compare/main...<commit>" > compare.json
uv run --project api wedding-deploy-production-facts on-main compare.json
#  {"commit_on_main": true}: the compare status is identical or behind (main's tip contains it)

uv run --project api wedding-deploy-facts --chain --script-location target/api/src/wedding_api/migrations > chain.json
uv run --project api wedding-deploy-production-facts live --migrations chain.json --commit <sha> [--state-bucket B] [--infra-dir infra]
#  {"production_image_exists", "pending_migrations", "database_revision_known", "database_revision", "previous_release"}
```

- `live` needs the production role. It runs `tofu init` and `tofu output -json` in this checkout's `infra/production` (never the target's), reads the stack's `url`, GETs `<url>/api/health` and asks ECR whether `wedding-production-app:<commit>` exists (no registry: no image). With no stack yet (the first deploy) the database counts as empty: every migration pending, no previous Release.
- Pending migrations and the rollback flag come from `deploy_facts.facts_from_chain(chain, schema_revision)`, which gives the same answers as `migration_facts` from the scripts (a test compares them).
- **A live stack that can't say its schema revision stops the deploy** (exit 2, `{"error": …}`): `/api/health` not 200, not JSON, or without `schema_revision` and without `database: ok` (the database is down). Guessing could skip a migration or miss a contract migration in the Change Freeze.
- **A reachable database that was never migrated is empty:** `/api/health` answering 200 with `database: ok` and `schema_revision: null` (e.g. the stack was applied but the first deploy failed before `migrate`) counts like no stack: every migration pending; `previous_release` is the `release` it names.
- JSON goes to stdout; tofu's output goes to stderr. `--state-bucket` defaults to `$TOFU_STATE_BUCKET`; without either it exits 2.

Tests: `api/tests/test_deploy_production_facts.py` (compare statuses; the command and its refusal of other JSON; first deploy; a live stack's revision and Release; an unknown revision is a rollback; an existing production image; only the production registry is asked; a reachable never-migrated database is empty; database down, no answer, not JSON, database not `ok` or not said; the tofu commands; an empty state; the state bucket required) and `api/tests/test_deploy_facts.py` (`--chain`, `facts_from_chain`).

## The Production deploy log

**What it does:** one comment per Deploy production run on the pinned **Production deploy log** issue (#77; its number is `vars.DEPLOY_LOG_ISSUE`, set in #71), so the builder and the Tech Deputies see every production change and its result (ADR-017). `api/src/wedding_api/deploy_log.py`:

```sh
uv run --project api wedding-deploy-log --plan plan.json --commit <sha> --actor <login> \
  --facts-result success --deploy-result failure --run-url <url> --repo-url <url> \
  [--requested-by TEXT] [--reason TEXT] [--tech-deputies "alice, @bob"] [--failed-step STEP] [--backup-key KEY]
```

- Says: the commit (linked), who asked (`requested_by`, else the person who started the run) and who started the run, the reason (else "(none given)"), the changes (a compare link from `previous_release`; "first Release" when nothing was live; "already live" when it is the same commit), the result and the run link.
- Results: **Deployed to production** (with the steps; **(FORCED)** with `required checks bypassed: <checks>` for a Forced Deploy, also on its Failed or Cancelled results); **Stopped by the Deploy Plan** (with its reasons, and "force was asked for; a stopped plan is never forced" when it was); **Failed while deploying** or **Cancelled while deploying** (a go plan whose job didn't succeed); **Failed / Cancelled before a Deploy Plan was made** (no plan: the facts job, the role or the plan step failed; the plan file is missing, empty or not JSON).
- `--failed-step` (the runner's `--failed-step-file`, empty when none failed) adds `failed step: <step>` to a **Failed while deploying** result, then:
  - at `switch-api`, `publish-web` or `smoke` (`deploy_log.LIVE_STEPS`: the new Release may be live) a **Roll back?** section: "Nothing has been rolled back", the Release live before this run (`previous_release`, full commit), the builder's "roll back prod" in chat, the GitHub mobile steps and a ready-to-run `gh api … deploy-production.yml/dispatches -f ref=main -f "inputs[commit]=<previous>" -f "inputs[reason]=Roll back: smoke check failed on <commit>"`. With no previous Release (the first one) or the same commit redeployed: "nothing to roll back to", fix forward;
  - before `switch-api`: "The new Release never went live: `<previous>` is still live". At `backup`, also "no migration ran: the database is as it was"; at `migrate` with a backup key, which backup to restore if the data must go back (RUNBOOK).
- `--backup-key` (the runner's `--backup-key-file`: the key of the backup production took right before `migrate`, empty when none was) adds **Backup before migrating:** `<key>` (Spec 0.3, #122).
- Mentions every handle in `TECH_DEPUTIES` once (commas or spaces, with or without `@`) whenever the plan's notifications include `mention-tech-deputies` (every production plan) or there is no plan; an empty variable is said in the comment, not hidden.

Tests: `api/tests/test_deploy_log.py` (including the backup's key, what a failed `backup` or `migrate` means, the roll back suggestion after a failed smoke check or `publish-web`, none before `switch-api` or after a success, nothing to roll back to on the first Release or a redeploy, and `--failed-step`).

## Rolling back production

**What it does:** puts an earlier Release back on production without touching the database (#109; ADR-020). There is no separate workflow: Deploy production with an earlier commit on `main` (`inputs[commit]`). People start it: the builder by "roll back prod" in chat (an agent then dispatches with the previous good commit), a Tech Deputy from GitHub mobile ([RUNBOOK → Roll back a bad release](../../RUNBOOK.md#roll-back-a-bad-release), Super Admin manual). Nothing rolls back by itself.

- **The plan:** when production's schema revision isn't in the target's migration chain (`database_revision_known: false`), the plan sets `rollback: true` and picks `skip-migrations-rollback` (invokes nothing, prints `no migrations`) and leaves out `ensure-super-admin`, so the ops function is never invoked and the database revision is unchanged. The Change Freeze can't stop it (nothing is migrated). When `wedding-production-app:<commit>` still exists (`production_image_exists`), `image: reuse` and no `build-image`; else it builds it. With the image there, required checks that are **missing** for the old commit (added to `REQUIRED_CHECKS` after it) are waived, not forced ([the rules](#the-rules)); a check that failed still stops it unless forced.
- **Infrastructure:** `apply-infra` applies the **target commit's** `infra/`, so a rollback destroys whatever that Release's stack doesn't declare. Anything that holds data must therefore not be a stack's if an earlier Release lacked it; received mail's bucket and key are the bootstrap's for this reason ([infrastructure](infrastructure.md#receiving-email-289), [RUNBOOK](../../RUNBOOK.md#roll-back-to-a-release-from-before-email-receiving)).
- **Same schema:** rolling back to a commit whose chain does know the live revision is a normal deploy: `migrate` (nothing pending, the revision stays) and `ensure-super-admin` run.
- **The suggestion:** a failed run at `switch-api` or later puts a ready-to-run roll back to `previous_release` in its log comment ([the deploy log](#the-production-deploy-log)); `wedding-deploy-run --failed-step-file` names the failed step.

Tests: `api/tests/test_deploy_plan.py` (a rollback skips migrations and `ensure-super-admin`, reuses an existing image or builds a missing one, isn't stopped by the Change Freeze; missing checks waived only with an existing production image and never for staging, a failed one still stops, force past a failure on an existing image is FORCED, the summary names the waived checks); `api/tests/test_deploy_runner_api.py` (a rollback to the previous Release reuses its image, invokes no ops command, switches both functions and passes the smoke check; the failed step written to `--failed-step-file`, emptied after a run where none failed); `api/tests/test_deploy_log.py` (the suggestion); `api/tests/test_deploy_production_workflow.py` (only `commit` needed; the failed step reaching the log).

## The Forced Deploy and its issue

**What it does:** lets a fix reach production past failed or missing required checks when guests are blocked, without losing track of the bypass (Spec 0.1, #108; ADR-020). The rules are the plan's ([the rules](#the-rules)): with `force`, failed checks don't stop a production plan; it goes **FORCED** with `failed_checks` listed and the notification `open-forced-deploy-issue`. The Change Freeze and the `main` rules still stop it, and a stopped plan is never FORCED. `force` with every check passing is not FORCED.

`api/src/wedding_api/deploy_forced.py`:

```sh
uv run --project api wedding-deploy-forced open --plan plan.json --today 2027-01-10 \
  --run-url <run> --repo-url <repo> [--tech-deputies "alice, @bob"]
uv run --project api wedding-deploy-forced close --checks checks.json --run-url <CI run>
```

- **open** (Deploy production's log job): only when the plan's notifications include `open-forced-deploy-issue`, opens **Fix checks bypassed on `<date in India>`**, labelled `forced-deploy` (the label is created the first time), listing the bypassed checks (not waived ones), the commit, who asked, the run link and an @-mention of every `TECH_DEPUTIES` handle. The issue is created **first, without assignees**, then assigned to those handles in a second call (`POST issues/<n>/assignees`): GitHub refuses a whole issue with 422 when one login can't be assigned, so a bad handle no longer loses the issue. A refused assignment prints `warning: GitHub refused assigning …; the issue is open and mentions them` (also in the run summary) and the step still succeeds. Otherwise it prints `no forced-deploy issue: not a Forced Deploy` and calls nothing (also with no plan).
- **close** (Deploy to staging's `close-forced-deploy-issues` job, after every CI run on `main`): when **every** required check of that commit passed (`wedding-deploy-checks`; missing counts as not passed), comments `Every required check passed on main in <CI run>: closing.` on each open `forced-deploy` issue and closes it. Otherwise it calls nothing.
- GitHub is reached with `GH_TOKEN` for `GITHUB_REPOSITORY` (the workflow's `github.token`, `issues: write`) through the `GitHub` seam: `RestGitHub` (urllib), a fake in tests. A refused call exits 2 with `{"error": "GitHub refused …: HTTP <status> <message>"}`; a missing token exits 2.
- The Super Admin manual and RUNBOOK say when to force; AGENTS.md says an agent sets `force` only on the builder's "force prod" or "bypass checks".

Tests: `api/tests/test_deploy_forced.py` (the issue's title, label, assignees and body; opened first then assigned, with the deputies mentioned; an unassignable handle leaves the issue open with a warning and exit 0; waived checks not listed; none for force with every check passing, a stopped plan or no plan; unassigned and said so without Tech Deputies; the label created once; a refused call; closing only open `forced-deploy` issues, each with the run link, only when every required check passed and never with a failed, missing or unreported one; the commands; the REST client over real HTTP), `test_deploy_log.py` (FORCED in the log), `test_deploy_plan.py` (force and the Change Freeze rules), and the two workflow tests (the `force` input reaches only the plan; the issue opens from the log job, even after a failed comment; the closing job's trigger filters, permissions and commands).

## Migration facts

**What it does:** gives the Deploy Plan its two migration facts, `pending_migrations` and `database_revision_known`, without a database credential on the runner (Spec 0.1, ticket #70; #72 and #74 use it too). `api/src/wedding_api/deploy_facts.py`:

```sh
uv run --project api wedding-deploy-facts --current-revision <schema_revision from the live /api/health>
```

- The runner reads `schema_revision` from the deployed stack's `/api/health` (no personal data, no credential), then asks the code it is about to deploy. Leave `--current-revision` out (or pass `none`) for an empty database: every migration is pending.
- `pending_migrations`: the revisions after the stack's, oldest first, each with its `phase` (`null` when a revision declares none; the Deploy Plan counts that as contract).
- `database_revision_known` is `false` when the stack's revision isn't in this code's migration chain. That is a rollback to an earlier Release: nothing is pending, and the Deploy Plan picks `skip-migrations-rollback`.
- `--chain` prints every migration instead, oldest first with its phase (`{"migrations": [...]}`), and `--script-location` reads another checkout's migrations: Deploy production reads the target's chain where no AWS role can be had and works out the facts later with `facts_from_chain` (see [production facts](#production-facts)).
- Prints JSON and exits 0. A broken migration chain exits 2 with `{"error": "..."}` on stderr, which must stop the deploy.

Tests: `api/tests/test_deploy_facts.py` (up to date, pending with phases, empty database, unknown revision, no phase, the repo's real migrations, the command).

## Migration compatibility (release-compat)

**What it does:** proves, on every pull request and push, that the Release now in production still works once this commit's migrations have run, instead of assuming it (ADR-020: expand then contract; during a deploy the old API runs on the new schema until `switch-api`, and a rollback runs it there for good). Spec 0.1, ticket #110. It is the required check `release-compat` in `ci.yml`; `api/src/wedding_api/release_compat.py` (`wedding-release-compat`) and `scripts/dev/release-compat.sh`.

1. **Find the Release in production.** `wedding-release-compat find --base-url "$PRODUCTION_BASE_URL" --summary "$GITHUB_STEP_SUMMARY"` reads production's `/api/health` (public, no personal data). CI on a pull request has no AWS role, so production's address comes from the **repository variable `PRODUCTION_BASE_URL`** (for example `https://<domain>`), not from `tofu output`.

   | `PRODUCTION_BASE_URL` and `/api/health` | Result |
   | :-- | :-- |
   | Empty or unset | **Passes** without checking; the job summary says "no production stack yet". |
   | Answers with `environment: production` and a `release` that is a commit (even with `database: unreachable`, HTTP 503) | Checks that Release. |
   | The Release's checkout has no `wedding-release-compat` of its own (it predates #110) | **Passes** without checking; `wedding-release-compat inspect` (step 3) writes "Passed without checking: `<commit>` predates #110 …" to the job summary. Nothing can be checked until production runs #110 or later. |
   | Nothing answers, not the API's JSON, another environment, no `release`, or a `release` that isn't a commit | **Fails** by name (exit 2): it never guesses which Release to protect. Production down: see the RUNBOOK; a wrong variable: fix it. |

2. **Check out the Release** (`actions/checkout` at that commit, into `release-checkout/`).
3. **`scripts/dev/release-compat.sh --release-dir release-checkout --release <commit>`**. It first asks `wedding-release-compat inspect --release-dir … --release … --summary "$GITHUB_STEP_SUMMARY"` whether the Release can be checked (prints `{"action": "check"}` or `{"action": "skip", "reason"}`; exit 2 if the directory isn't a checkout) and stops there, passing, on `skip`. Otherwise, on a fresh database on the job's PostgreSQL 16 (`APP_ENV=dev`, seed data and fake providers only, never real data):
   - the **Release's own code** migrates and seeds it (`wedding-ops migrate`, `seed`): the schema and data the Release itself writes, as production's are;
   - **this commit's** migrations run on top (`wedding-release-compat migrate`). If the Release's revision isn't in this branch's chain (main moved on), it fails with "merge main" rather than skip and prove nothing;
   - the **Release's own smoke** (`wedding-release-compat smoke`, run from the Release's checkout) starts the Release's API in-process against that database and: `GET /api/health` (200, `database: ok`), signs in as the seeded Super Admin through the fake outbox (writes a One-Time Code and a Session), `GET`s **every route the Release's API declares without a path parameter** (except the dev-only `/api/dev/` routes), then signs out. Every request must answer below 400. It prints `ok   <check>` or `FAIL <check>: HTTP <status>` per check (route paths only, never data); exit 0 or 1.

**Why these smoke tests.** The deploy smoke check (`wedding-smoke-check`) only reads `/config.json`, `/api/health` and the page shell, so it touches no table and would pass on a schema the Release can't use. The Release's API test suite migrates its own databases with its own migrations, so it can't be pointed at another schema. The Release's own API, run against the candidate schema and driven through every parameterless route as the Super Admin (who holds every Permission), exercises the queries a Release really runs, keeps itself up to date as routes are added (it reads the routes from the app), and stays the Release's code, not the candidate's. It runs in-process (Starlette's test client) rather than behind uvicorn: the same app and middleware, with no ports to manage. Routes with a path parameter and most writes aren't covered yet.

**Run it locally** against any commit, for example to check a contract migration before opening the pull request:

```sh
git worktree add /tmp/release <commit>        # e.g. the Release in production
scripts/dev/release-compat.sh --release-dir /tmp/release
git worktree remove /tmp/release
```

Verified once (2026-12-20, locally): with this branch's own commit as the "Release", the check passed (18 checks); a temporary contract migration on head dropping `users.reports_to` made it fail (`FAIL GET /api/people: HTTP 500` and three more, exit 1); the migration was then removed. The same case is an automated test (below). The CI job itself has only skipped so far: there is no production stack yet.

Tests: `api/tests/test_release_compat.py` (`find`: no variable skips and says why, a production Release is checked, a production with its database down still names its Release, and no answer, not the API, no release, a release that isn't a commit and a non-production stack each fail by name; the CLI and its job-summary note; `inspect`: a Release with its own smoke is checked, one that predates #110 passes without checking and says why, a directory that isn't a checkout fails; `migrate`: brings a Release's database to head, fails with "merge main" on a revision this branch doesn't know; `smoke`: passes on the schema the Release was built for, fails when a contract migration dropped a column the Release reads) and `test_ci_workflow.py` (the job reads `vars.PRODUCTION_BASE_URL`, checks out the Release and runs the script on PostgreSQL 16).

## The API image

**What it does:** packages the API as one container image per commit that both Lambda functions run (Spec 0.1, ticket #100). `api/Dockerfile`, build context `api/`:

- **The default command, `serve`**, runs the API (`uvicorn wedding_api.app:app` on port 8080, no access log because request paths can carry link tokens) behind the **Lambda Web Adapter**, which is copied to `/opt/extensions/lambda-adapter` from `public.ecr.aws/awsguru/aws-lambda-adapter` (pinned version in the Dockerfile).
- **A handler as the command** (`wedding_api.ops_lambda.handler`, the ops function's `image_config`, set in `infra/modules/app`) runs `wedding_api.lambda_events` instead: a small HTTP server on the same port. Lambda starts the adapter in every function made from the image, so the adapter is the ops function's runtime client too (a second client such as `awslambdaric` would fight it for invocations). The adapter POSTs each `{"command": ...}` event to its pass-through path `/events`; the handler's report comes back as the invocation's payload; any failure answers 500, which `AWS_LWA_ERROR_STATUS_CODES=500` turns into a failed invocation. That variable is set on the ops function only (its environment in `infra/modules/app`), never in the image: on the API function it would turn every API 500 into a Lambda error, which CloudFront shows as a 502.
- **Anything else** as the command runs as given, e.g. `docker run ... wedding-api wedding-ops migrate` (`api/docker-entrypoint.sh`).
- The adapter counts the app ready once its port accepts connections (`AWS_LWA_READINESS_CHECK_PROTOCOL=tcp`): `/api/health` answers 503 while the database is down, and that must not stop a cold start.
- **Carries nothing it shouldn't.** `api/.dockerignore` is an allow-list (`pyproject.toml`, `uv.lock`, `src`, the entrypoint), so tests, docs, `.git`, `.env` files and a local `.venv` never reach it. Dependencies come from `uv.lock` (`uv sync --frozen --no-dev`). No secret, AWS credential or setting is baked in: settings come from the function's environment and SSM at cold start. The seed wedding is code in the package (`seed_data.py`), needed by staging's `reset-and-seed`. It runs as `nobody`.
- Base images come from `public.ecr.aws` (no Docker Hub rate limit on runners). Build args `PYTHON_IMAGE` and `ADAPTER_IMAGE` swap them where that registry is unreachable.

### Checking the image

```sh
IMAGE_CHECK_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/postgres api/image-check.sh
```

It builds the image, checks it carries the adapter and no test, docs, `.git` or credential, then starts it on the host network against the given database (which it **resets**): the ops command answers `migrate` and `reset-and-seed` with the same reports as the `wedding-ops` CLI in the same image and fails an unknown command with 500, and the default command serves `/api/health` with `database: ok`, the seeded schema revision and the Release. Optional: `IMAGE_CHECK_PORT` (default 18080), `IMAGE_TAG`, `PYTHON_IMAGE`, `ADAPTER_IMAGE`. The `api-image` CI job runs it on every pull request and push against a PostgreSQL 16 service; it is a required check since #105 (it had passed on every run before).

In a cloud session the proxy blocks `public.ecr.aws` blob downloads, and a build can't reach PyPI because it doesn't trust the proxy's certificate (`CERTIFICATE_VERIFY_FAILED`), so build two local stand-ins first (never pushed anywhere):

```sh
# a Python base that trusts the session proxy's CA, and a do-nothing adapter
mkdir -p /tmp/pybase && cp /root/.ccr/ca-bundle.crt /tmp/pybase/
printf 'FROM python:3.13-slim-bookworm\nCOPY ca-bundle.crt /etc/ssl/certs/proxy-ca.crt\nENV SSL_CERT_FILE=/etc/ssl/certs/proxy-ca.crt PIP_CERT=/etc/ssl/certs/proxy-ca.crt\n' > /tmp/pybase/Dockerfile
docker build -t local/python-ca:3.13 /tmp/pybase
printf 'FROM python:3.13-slim\nRUN printf "#!/bin/sh\\nexit 0\\n" > /lambda-adapter && chmod +x /lambda-adapter\n' | docker build -t local/lambda-adapter-stub -
psql "$(scripts/dev/pg.sh url)" -c 'CREATE DATABASE image_check'
PYTHON_IMAGE=local/python-ca:3.13 ADAPTER_IMAGE=local/lambda-adapter-stub \
  IMAGE_CHECK_DATABASE_URL=postgresql://postgres@127.0.0.1:54316/image_check api/image-check.sh
```

The real adapter only runs inside Lambda, so neither run exercises it; the first staging deploy does.

Tests: `api/tests/test_lambda_events.py` (the event server over real HTTP against PostgreSQL: a report, a failed command answers 500 with its report, an unexpected error answers 500 with only its type, the readiness answer, an unknown handler refused at start), `api/tests/test_api_image.py` (the allow-list `.dockerignore`, no secret in the Dockerfile's `ENV`/`ARG`, the adapter, and no error status in the image or entrypoint), `infra/modules/app/tests/test_app_module.py` (run by `infra/check.sh`: `AWS_LWA_ERROR_STATUS_CODES=500` on the ops function, not on the API) and `api/image-check.sh` (the built image, above).

## The ops function

**What it does:** runs `migrate`, `seed`, `reset-and-seed`, `ensure-super-admin` and `sign-out-person` inside AWS with the migrator credential, so no database owner credential reaches a GitHub runner (ADR-020; Spec 0.1, ticket #70). `api/src/wedding_api/ops_lambda.py`; the function's image command is `wedding_api.ops_lambda.handler` (set in `infra/modules/app`).

```sh
aws lambda invoke --function-name wedding-staging-ops --cli-binary-format raw-in-base64-out \
  --payload '{"command": "reset-and-seed"}' out.json     # the report is in out.json
```

- Event: `{"command": "migrate" | "seed" | "reset-and-seed" | "ensure-super-admin"}`, or `{"command": "sign-out-person", "email": "<address>"}` (a missing or empty email fails with `result: "missing-email"`). Anything else fails with `result: "unknown-command"`. Any event may also carry `"request_id": "<uuid>"`: every log line of the invocation carries it (a missing or malformed one is replaced by a fresh one), and the `ops command` line records the command and result ([logging-and-alarms.md](logging-and-alarms.md)).
- Success returns the same one-line report `wedding-ops` prints. In the image the handler runs behind the Web Adapter ([the API image](#the-api-image)), so a failed invocation's error message is `{"statusCode":500,"body":"<the JSON report>"}`. A **refusal** (for example `reset-and-seed` when the Environment Marker says production), an unknown command or a missing migrator credential (`result: "not-configured"`, before #68) raises an error, so Lambda sets `FunctionError` and the workflow step fails without parsing the payload. The message is the JSON report: no connection URL, no personal data.
- The CLI and the handler share `ops.run()`, so they refuse alike. The function reads its credential from `/wedding/<env>/ops/` only (see [infrastructure](infrastructure.md)).
- Tests: `api/tests/test_ops_lambda.py` (reports, refusal, unknown command, missing credential, and that the API's SSM path never returns the migrator URL).

## CI

**What it does:** `.github/workflows/ci.yml` runs on every pull request and every push, on a GitHub Actions runner with seed data only (Spec 0.1, ticket #60). It has read-only access to the repository and no AWS access. It runs the same set as `scripts/dev/test-all.sh`, split into eight required jobs plus the three required scans (#154) and the `tofu-plan` comment. **The job names are the required checks**: the Deploy Plan reads them (`REQUIRED_CHECKS`), so a job that is renamed or removed counts as a missing check and stops a production deploy and the staging deploy from `main`.

| Job (required check) | Runs |
| :-- | :-- |
| `api-tests` | The API tests against a PostgreSQL 16 service container, and the backup job tests (`ops/db-backup`) |
| `migration-checks` | `api/tests/test_migrations.py` on PostgreSQL 16: upgrade from empty to head, every revision has a phase, no revision defines a downgrade |
| `web-tests` | `tsc` type-check, ESLint and the Vitest unit tests in `web/` |
| `e2e-tests` | `scripts/dev/setup.sh`, then the Playwright end-to-end tests (390 px) against the dev stack (API, web app and seed data) |
| `tofu-validate` | OpenTofu installed, then `infra/check.sh` with `CI=1`: `tofu fmt -check`, `init -backend=false` and `validate` for each root, and the bootstrap IAM tests. With `CI=1` a missing `tofu` fails instead of skipping. |

| `docs-build` | The docs site tests, both strict docs builds ([docs-site](docs-site.md)) and the docs edge function tests (required since #105) |
| `api-image` | Builds the API image and checks it against PostgreSQL 16 ([the API image](#the-api-image); required since #105) |
| `release-compat` | The Release in production runs its own smoke against this commit's schema ([migration compatibility](#migration-compatibility-release-compat), #110); passes with a note while `PRODUCTION_BASE_URL` is empty |
| `dependency-scan` | Trivy over every lock file (Python `uv.lock`, Node `package-lock.json`, dev dependencies included): fails on a high or critical finding that isn't accepted ([scans](#scans-and-accepted-findings), #154) |
| `image-scan` | Builds every image CI builds (today the API image) and scans it with Trivy, same rule |
| `secret-scan` | gitleaks over the full git history (`fetch-depth: 0`): fails on any secret, which can never be accepted |

A further job, `tofu-plan`, is **not** a required check: on pull requests from this repository it posts one updated `tofu plan` comment for both stacks through the read-only plan role (it needs the repository variables `AWS_ROLE_PLAN` and `TOFU_STATE_BUCKET`; without them it is skipped). It lives in `ci.yml` because the plan role trusts that file; it is the only job allowed `id-token: write` and `pull-requests: write`. See [infrastructure](infrastructure.md).

Later specs add checks (#6: cross-Household access tests) by adding a job **and** its name to `REQUIRED_CHECKS` in the same change. `api/tests/test_ci_workflow.py` fails if the job names and `REQUIRED_CHECKS` differ, if CI stops running on pull requests or pushes, if it gains write permissions, or if the API and migration jobs stop using a PostgreSQL 16 service container.

Every job runs on the pinned `ubuntu-24.04` runner: `ubuntu-latest` moved to a release without a `postgresql-16` package, and its newer `pg_dump` wrote SQL that our PostgreSQL 16 server rejects (`SET transaction_timeout`), which failed the backup round-trip test. The backup test uses the version 16 client (`/usr/lib/postgresql/16/bin` first on `PATH`). Move the runner (and PostgreSQL) on purpose, together.

Verified once (2026-12-18): commit `3225049` added a deliberately failing API test, `api-tests` went red (the other four stayed green), and the next commit reverted it.

Reproduce CI locally with `scripts/dev/test-all.sh` (the scans are separate: `scripts/dev/scan.sh`, below). Actions are pinned to major versions; pinning them to commit hashes belongs to the security baseline (#6).

## Scans and Accepted Findings

**What it does:** stops a production deploy when a dependency or container image has a high or critical vulnerability, or when a secret was ever committed (Spec 0.2, ticket #154; ADR-020, ADR-024). Three CI jobs, `dependency-scan`, `image-scan` and `secret-scan`, run in `ci.yml` on every pull request and push, and again once a day on `main` from `.github/workflows/scans-daily.yml` under the same job names. They are required checks, so a failed or missing scan stops Deploy production (and the staging deploy from `main`) unless it is a Forced Deploy; for a rollback to a Release from before #154 the scans are only missing, so they are [waived](#the-rules) as other later checks are.

**Daily runs:** the daily workflow's jobs are copies of `ci.yml`'s (a test keeps them equal) and attach their results to `main`'s tip commit. The Deploy Plan counts the newest run of a check, so a vulnerability published after that commit passed CI makes its scan red and stops deploying it until it is fixed, accepted or forced. A daily failure is shown in GitHub Actions only (no issue is opened). The workflow has only a schedule (no hand start: a run on another branch would mark that branch's commit); to scan again, re-run the latest run.

**How it works:** the full description, the Accepted Findings rules and the scanners' versions are on the [security baseline](security-baseline.md#scans) page. In short: `scripts/dev/scan.sh dependency|image|secret` builds the pinned scanners (Trivy, gitleaks) and runs them; `wedding-scan-gate` (`api/src/wedding_api/scan_gate.py`) decides pass or fail, so the rules are tested Python rather than YAML.

## The smoke check

**What it does:** the last step of every deploy (`smoke` in the plan's steps) asks the live stack whether it serves what was just shipped. Spec 0.1, ticket #63. `api/src/wedding_api/smoke_check.py`, standard library only so a workflow can run it without installing the project:

```sh
uv run --project api wedding-smoke-check --base-url https://staging.<domain> --environment staging --release <commit>
```

| Check | Passes when |
| :-- | :-- |
| `config.json` | `/config.json` is JSON and its `environment` and `release` are the expected ones |
| `api/health` | `/api/health` answers 200 with `database: ok`, and the same `environment` and `release` |
| `page shell` | `/` returns the app's page (a `#root` element), not an error page |
| `noindex` | **Staging only:** the page carries an `X-Robots-Tag` header containing `noindex` |

It runs every check each time and prints one line per check (`ok   <check>` or `FAIL <check>: <why>`), then a summary. **Exit 0** when all pass, **1** when any fails (use it directly as a workflow step), **2** on a usage error. `--timeout` (default 10 seconds) applies to each request.

## The deploy runner

**What it does:** carries out a go plan's steps for one environment, in the plan's order, each by name. Spec 0.1; ticket #102 built the web half (`build-web`, `publish-web`), #103 the API half (`build-image`, `apply-infra`, the ops function steps, `switch-api`, `smoke`); the deploy workflows (#104) call it with the plan's JSON. `api/src/wedding_api/deploy_runner.py`, with its AWS adapter in `api/src/wedding_api/deploy_aws.py`:

```sh
uv run --project api wedding-deploy-plan facts.json > plan.json
uv run --project api wedding-deploy-run plan.json --state-bucket "$TOFU_STATE_BUCKET" [--dry-run]
# options: --only build-web,publish-web  --web-bucket B  --distribution-id D  --base-url URL
#          --web-dir web  --api-dir api  --infra-dir infra  --backup-dir ops/db-backup
#          --failed-step-file F  --backup-key-file F
```

- **Run it from the repository root** with the environment's deploy role (OIDC) in `ap-south-1`. `--state-bucket` defaults to `$TOFU_STATE_BUCKET`; every API step needs it. Variables for the stack (`TF_VAR_domain`, `TF_VAR_zone_id`, `TF_VAR_docs_certificate_arn`) pass through to `tofu` from the environment.
- **Where things are:** the public bucket, the CloudFront distribution, the function names and the base URL come from the stack's outputs (`tofu -chdir=infra/<env> output -json`, output `stack`: `public_bucket`, `distribution_id`, `api_function`, `ops_function`, `url`), read after `apply-infra`. `--web-bucket`, `--distribution-id` and `--base-url` override them (e.g. `--base-url https://staging.<domain>` once the domain exists). The registry is `wedding-<env>-app`, looked up in ECR by name, so it is found even before the stack has outputs.
- **Before anything runs** it checks the plan: the decision must be `go`, the environment `staging` or `production`, and `request.commit` (the Release) set. Every step to run must be implemented (it lists any that aren't) and have its settings (`--state-bucket` for the API steps; `publish-web` and `smoke` take theirs from flags or, with `--state-bucket`, the stack). Otherwise nothing runs and it exits **2**. `--only` runs a subset of the plan's steps, still in plan order; naming a step the plan doesn't have is also exit 2.
- Each step prints `--- <step>`, then `ok   <step>`. A failing step prints `FAIL <step>: <why>` and `not run: <the rest>`, and the run exits **1**. Exit **0** when every step ran.
- `--dry-run` prints, per step, what it would do and touches nothing: no commands, no files, no AWS client is even created.
- **No database credential.** The runner never reads SSM or a database URL; everything that touches the database is an invocation of `wedding-<env>-ops` (ADR-020). A test sets owner and migrator URLs in the environment and checks they never reach a call, and that the runner's modules name no SSM path, database URL or driver.

### build-image

Builds two images per Release, each tagged with the commit: the API's (`api/`, into `wedding-<env>-app`) and the backup function's (`ops/db-backup/`, `--backup-dir`, into `wedding-<env>-backup`; Spec 0.3, #122). For each:

1. Looks up its registry. **On an empty account** (no registry yet) it first runs `tofu init` and `tofu apply -target=module.stack.module.registry -target=module.stack.module.backup_registry` in `infra/<env>`, then looks again.
2. If `<registry>:<commit>` already exists it is not built again (tags are immutable, so redeploying the same commit to staging would otherwise fail on push).
3. Otherwise logs Docker in with an ECR token (once, on stdin, never printed), then `docker build --platform linux/amd64 --provenance=false -t <registry>:<commit> <context>` and `docker push`. Lambda runs `x86_64` and refuses image indexes carrying build attestations, hence the two flags.

The backup image's PostgreSQL client major is the build setting `PG_MAJOR` in `ops/db-backup/Dockerfile` (17): it must be at least production's server major (`SHOW server_version;`), or `pg_dump` refuses to dump.

Production plans leave the step out when the production image for the commit exists (`image: reuse`); the later steps use `<registry>:<commit>` either way.

### apply-infra

`tofu init -input=false -backend-config=bucket=<state bucket>` (once per run), then `tofu apply -input=false -auto-approve -var image_uri=<registry>:<commit> -var backup_image_uri=<backup registry>:<commit>` in `infra/<env>` (the backup variable only when the root declares it: a rollback applies the target commit's `infra/`, and a root from before Spec 0.3 would refuse it). When `TF_VAR_alert_emails` (the `ALERT_EMAILS` repository variable) is empty it first prints `warning: ALERT_EMAILS is empty: the alerts topic emails nobody`. The image only matters when the functions are first created: `image_uri` and `RELEASE` are in `ignore_changes`, so on every later run the steps below set them. A failing apply stops the run before the database is touched.

### reset-and-seed, migrate, ensure-super-admin, translate-catalogue

1. Points the ops function (`ops_function`) at `<registry>:<commit>` with `RELEASE=<commit>`, once per run, so the command runs the Release's code and migrations (`set_function_image`: update the image, wait, set `RELEASE` keeping the other variables, wait).
2. Invokes it with `{"command": "<step>", "request_id": "<the run's request ID>"}` and prints the report. The run makes one request ID and prints it near the top (`request ID <uuid> (the ops function's log lines carry it)`), so its ops lines can be found in Logs Insights ([RUNBOOK → read the logs](../../RUNBOOK.md#something-is-failing-read-the-logs)).

A failed invocation (`FunctionError`) fails the run with the report: from `{"statusCode":500,"body":"<report>"}` (the ops handler behind the Web Adapter) it shows the body; from Lambda's own `{"errorMessage", "errorType"}` (a timeout) those. So `reset-and-seed` refused by a production Environment Marker reads `FAIL reset-and-seed: the ops function failed (Unhandled): {"command": "reset-and-seed", "result": "refused", ...}`, and nothing after it runs.

`skip-migrations-rollback` (a rollback) invokes nothing and prints `no migrations`; the plan also leaves out `ensure-super-admin` and `translate-catalogue`.

`translate-catalogue` (Spec 4.2, #165) runs the catalogue sync after the database step and before `switch-api`, so new and changed Catalogue strings are translated before the new API goes live. It succeeds even when the translator fails (strings are left pending and shown in English; the report counts them), so Google being down never stops a deploy. A rollback skips it: the older Release's keys were kept (retired, never deleted), so it finds its text as it is. See [translations.md](translations.md#the-catalogue-sync).

### backup

Production only, right before `migrate` (the plan decides when; Spec 0.3, #122):

1. Points the backup function (`backup_function`) at `<backup registry>:<commit>` with `RELEASE=<commit>`, once per run, when that image exists (built this run, or already in the registry).
2. Invokes it synchronously with `{}` and waits (the adapter's read timeout, 630 s, outlasts the function's 600 s).
3. A failed invocation (`FunctionError`: `pg_dump` failed, a timeout), an AWS error (the call timed out) or an answer without a `key` fails the step, so `migrate` never runs. Otherwise prints `backup: <key>` and writes the key to `--backup-key-file` (emptied at the start of every run), which Deploy production hands to the Production deploy log.

### switch-api

Points the ops function (if a database step didn't already) and then the API function at `<registry>:<commit>` with `RELEASE=<commit>`. From then on `/api/health` reports the new Release. Then the backup function (if `backup` didn't already) at `<backup registry>:<commit>`, so hourly backups run the same Release as the API; a Release with no backup image (a rollback to a commit from before Spec 0.3) leaves the backup function on its image and says so.

### build-web

Runs `npm ci` and `npm run build` in the web directory, then writes `dist/config.json`:

```json
{"environment": "staging", "release": "<commit>", "apiBase": "/api"}
```

The bundle is the same for every environment; only `config.json` differs. The web app reads it at start: `environment: "staging"` is what shows the TEST banner (`web/src/EnvBanner.tsx`, ADR-020), `production` shows none. In dev the same file is served by the Vite plugin in `web/vite.config.ts` from `APP_ENV` and `RELEASE`.

### publish-web

Uploads to the environment's public bucket (the one the CloudFront default behaviour serves), then invalidates CloudFront:

| What | Cache-Control | Order |
| :-- | :-- | :-- |
| Hashed assets: `assets/<name>-<8-character hash>.<ext>`, as Vite writes them | `public, max-age=31536000, immutable` | first |
| `manifest.webmanifest` (Installable Web App, #259) | `public, max-age=300` | after the assets |
| `icons/<name>.png` | `public, max-age=86400` | after the assets |
| `config.json` | `no-cache` | after the manifest and icons |
| `index.html` | `no-cache` | after `config.json` |
| `sw.js`, the service worker | `no-cache` | last |
| Anything else in `dist/` | not uploaded; printed as `skipped <file>` | |

- **Nothing is deleted.** The previous Release's hashed assets stay in the bucket, so a visitor still on the old `index.html` keeps loading a working page, and the new `index.html` only goes up once everything it loads is there. If an upload fails the step stops before `index.html`, so the old page keeps being served.
- **The service worker goes last**, after `index.html`: it precaches `index.html` under the new build's revision, so a service worker published first could store the previous page under the new revision on a phone until the next deploy. CloudFront never caches `/sw.js` (its own cache behaviour with `CachingDisabled`, `infra/modules/cdn`), and the browser checks it past its own HTTP cache, so every phone sees a new version on its next check and shows the Update banner ([web-shell.md](web-shell.md#installable-web-app-manifest-service-worker-update-banner-this-phone)).
- CloudFront is invalidated for `/index.html`, `/config.json`, `/sw.js`, `/manifest.webmanifest` and `/icons/*` (caller reference `publish-web-<release>`); hashed assets never need it.
- The AWS seam is the `Cloud` protocol (`put_object` with content type and cache header, `invalidate`, and for the API half `registry_uri`, `image_exists`, `registry_credentials`, `set_function_image`, `invoke`): `deploy_aws.Boto3Cloud` uses the runner's OIDC credentials in `ap-south-1`; `FakeCloud` records calls for tests.

### smoke

Last. Calls `smoke_check.run` (the same checks as `wedding-smoke-check`) against the base URL for the environment and Release, up to 6 tries 10 seconds apart, because CloudFront takes a moment to drop the old `config.json` after the invalidation. Passes on the first try where every check passes; after the last failing try it fails the run with every failing check (`FAIL smoke: api/health: database is down (HTTP 503)`).

### Extending it

Add a `Step(needs=…, describe=…, execute=…)` to `STEPS` under the plan's step name: `needs` names the `Settings` fields it requires (checked before anything runs; one in `FROM_STACK` may come from the stack's outputs instead), `describe` returns the dry-run lines, `execute` does the work and raises `StepFailed` with a message safe to print (no secrets, no personal data). Commands go through `ctx.commands` (`stdin=`, `capture=`); AWS calls go on the `Cloud` protocol, `FakeCloud` and `deploy_aws.Boto3Cloud`. `deploy_runner.py` itself never imports an AWS SDK (`api/tests/test_provider_imports.py`).

## Permissions and access checks

None in the app. Who can deploy is decided outside the plan: write access to the repo (the builder and the Tech Deputies) to run the workflows, and the AWS OIDC trust that lets only **Deploy production** on `main` assume the production role. Agents deploy to production only on the builder's own command in chat (AGENTS.md → Dev environment).

## Tests

`api/tests/test_ci_workflow.py` (CI): the workflow's job names equal `REQUIRED_CHECKS`, it triggers on every pull request and push, it can only read the repository, the API and migration jobs use PostgreSQL 16 service containers and the backup tests run.

`api/tests/test_smoke_check.py` (smoke check): a stub stack over real HTTP, one case per failure (mismatched Release, mismatched environment, unreachable database, missing `noindex` on staging but not elsewhere, missing page shell, `config.json` not JSON, unreachable stack, every failure reported, exit codes), and `web/e2e/smoke.e2e.ts` runs the real CLI against the dev stack (passes on a matching Release, fails on another).

`api/tests/test_deploy_plan.py`: table tests through `plan()`, one case per rule (`ensure-super-admin` after the database step except on a rollback; production off `main`; failed, missing and absent checks; `force` and FORCED; contract and expand migrations in and out of the Change Freeze; `reset-and-seed` only for staging; `main-to-staging` versus `branch-to-staging` on failing CI; rollback skipping migrations; production image reuse and never for staging; notifications and the `forced-deploy` issue), plus the CLI through `main()` (stdin, file, `--required-checks`, malformed input), and the scans (#154): a failed or missing scan stops production and names it, a Forced Deploy goes past them marked FORCED, scans missing for an older Release are waived on rollback while a failed one still stops it, and a failed scan on `main` stops the staging deploy. They need no database. Deploy workflow YAML is tested only for its promises (no rules in the YAML, the role, the queue: `api/tests/test_deploy_branch_staging_workflow.py`, above); real staging runs cover the rest. For `ci.yml`, only the promises other code relies on are tested (above). `--summary` has its own cases (a branch deploy with failing and missing checks, a stop with reasons, FORCED, the command).

`api/tests/test_deploy_plan.py` also covers production's `workflow_ref` (a run from another branch stops; the fact is required) and the `previous_release` echo. Deploy production's own tests are listed under [Deploy production](#deploy-production), [Production facts](#production-facts) and [the deploy log](#the-production-deploy-log).

`api/tests/test_deploy_runner.py` (deploy runner): `config.json` values for staging and production; the npm commands; cache headers and content types; nothing else uploaded; `index.html` last and old assets kept; the invalidation paths; dry run touches nothing; a failing build and a failing upload stop the run (exit 1, `index.html` not uploaded); unimplemented steps listed and nothing run; `--only`; a stopped plan; missing settings; the command (dry run from a file, a plan that isn't JSON); and `Boto3Cloud` under moto (S3 headers, CloudFront invalidation paths).

`api/tests/test_deploy_runner_api.py` (deploy runner, API half), with a fake cloud, a fake shell for tofu and docker and a fake smoke check writing one call log: a staging deploy's every call in order; production migrating with a reused image; a rollback invoking nothing and still switching both functions; a refused `reset-and-seed` failing the run with its report before anything later; the first run on an empty account (registry applied, image pushed, then the rest with `image_uri`); an image already pushed not rebuilt; a failing apply stopping before the database; the smoke check last, retried, and failing the run; no database credential read; flags over stack outputs; `--state-bucket` required; a full dry run; the shapes of an ops failure; and `deploy_aws.Boto3Cloud` (ECR under moto, Lambda switch, failed update and `FunctionError` under botocore's Stubber).



## Known issues

- Old hashed web assets are never pruned from the public bucket. They are small and harmless; pruning (only assets older than the previous Release) can come later.

- The `noindex` header on staging is set by the CloudFront stack (a later Spec 0.1 ticket); until then the smoke check fails on staging by design. Reading a failed smoke check: [troubleshooting](../troubleshooting.md#a-deploy-fails-at-the-smoke-check).
- Deploy branch to staging can only be started once `deploy-branch-staging.yml` is on the default branch: GitHub lists and dispatches `workflow_dispatch` workflows only from there (a dispatch answers 404 before). After that, the branch it runs on must also have the file (merge `main` into older branches).
- Deploy production has never run against AWS: until #96, #68, #80 and #71 are done it fails at its first AWS step, and its log comment fails until `DEPLOY_LOG_ISSUE` is set (#71). Rolling back has only run against fakes.
- A `CHANGE_FREEZE_FROM` that isn't a date (`YYYY-MM-DD`) makes the plan step exit 2, so the run fails before a plan was made (the log says so): fix the variable.
- The `forced-deploy` label is created by the log job's token the first time; if GitHub refuses (`HTTP 403`), create the label by hand once (Issues → Labels → `forced-deploy`).
- A Deploy production run started from a branch other than `main` fails at "Assume role" (the OIDC trust), before the plan, so its log comment says it failed before a plan was made rather than giving the plan's `workflow_ref` reason.
- When production's `/api/health` can't report its schema revision (database down), Deploy production stops at the live facts: bring the database back first. There is no override yet.
- **Fixed: a reachable but never-migrated production database blocked every deploy.** `/api/health` answering 200 with `database: ok` and `schema_revision: null` (the stack applied, the first deploy failed before `migrate`) made the live facts stop as if the database were down, so no deploy could ever migrate it. It now counts as an empty database (every migration pending); no answer, non-200 or a database that isn't `ok` still stop. See [troubleshooting](../troubleshooting.md#deploy-production-stops-at-the-live-facts).
- **Fixed: one bad `TECH_DEPUTIES` handle lost the `forced-deploy` issue.** The issue was created with `assignees`, and GitHub answers 422 for the whole request when one login can't be assigned, so nothing was opened. It is now created first and assigned in a second call whose refusal is only a warning; the body @-mentions every deputy. See [troubleshooting](../troubleshooting.md#a-forced-deploy-issue-has-no-assignees).
- **Fixed: "Add the run to the summary" failed when the runner never ran.** The step runs on `always()` and `cat`s `run.txt`, which only "Run the plan" wrote; a run that failed earlier (an OIDC error, a stopped plan's input error) also failed the summary step with `No such file or directory`, burying the real failure. Every deploy job now starts with "Start the runner log" (`: > "$RUNNER_TEMP/run.txt"`), and `test_deploy_production_workflow.py` checks it in all three deploy workflows. See [troubleshooting](../troubleshooting.md#a-deploy-run-also-fails-at-add-the-run-to-the-summary).
- Until the human setup is done (#96, #68, #80), every push to `main` starts a staging deploy that fails at its first AWS step (OIDC, or the database step without the Supabase credentials). That is expected; the docs job fails the same way until the role works.
- A stopped `main-to-staging` plan shows as a failed run (the runner refuses a stopped plan), so a red CI on `main` gives a red staging deploy too, whose summary names the checks.
- The stack's domain variables are passed by every deploy workflow and CI's `tofu-plan` step, on the step that runs the plan (like `ALERT_EMAILS`): `TF_VAR_domain` from the repository variable `WEDDING_DOMAIN` and `TF_VAR_zone_id` from `WEDDING_ZONE_ID` (#225, `api/tests/test_wedding_domain_workflows.py`). Unset, the stack has no domain and is served on its CloudFront address. Once set, the stack's `url` output is the domain address, so the smoke check and the line the runner prints at the end (`<url> is staging at Release <commit>`) use it; `cloudfront_url` stays available. Set them only after the nameservers are delegated ([steps](../../RUNBOOK.md#move-the-domains-dns-to-route-53)), or the first apply waits for a certificate that cannot validate.
- Concurrency queues at most one waiting run per group: a running staging deploy is never cancelled, but a third run started while a second waits cancels the waiting second (GitHub's behaviour with `cancel-in-progress: false`). Start it again afterwards.
- `scripts/dev/screenshots.sh --base-url` can only take signed-out screens of a deployed stack (no dev outbox to read a code from).
- The runner's AWS half has only run against fakes, moto and Stubber; the first staging deploy (#104) is its first real run.
- A deploy that fails after `switch-api` (at `publish-web` or `smoke`) leaves the new API live with the previous web app, or a stack that failed the smoke check. Both Releases work with the database (expand then contract, ADR-020); fix forward, or roll back by redeploying the previous good commit (the log comment's **Roll back?** section names it).
- The image is built for `x86_64` (the functions' architecture) and checked only outside Lambda: the real adapter is first exercised by a staging deploy. Lambda rejects image indexes with build attestations, so `build-image` builds with `--provenance=false`.
- **Fixed: a failed deploy run showed green.** The "Run the plan" step pipes `wedding-deploy-run … | tee`, and GitHub's default shell (`bash -e {0}`) has no `pipefail`, so `tee`'s success hid a failed step, a stopped plan or a failed smoke check. The workflow now sets `defaults.run.shell: bash` (`bash --noprofile --norc -eo pipefail {0}`), and `test_deploy_branch_staging_workflow.py` fails if a step pipes without `pipefail`. See [troubleshooting](../troubleshooting.md#a-deploy-run-shows-green-but-its-log-says-fail).
- **Fixed: an API 500 reached the viewer as a 502.** `AWS_LWA_ERROR_STATUS_CODES=500` was set in the image, so it applied to the API function too: the adapter turned every API 500 into a Lambda error and CloudFront answered 502 instead of the API's own 500. It is now set only in the ops function's environment (`infra/modules/app`); tests pin both sides. See [troubleshooting](../troubleshooting.md#the-api-answers-502-through-cloudfront).
- **Fixed: `deploy-production.yml` didn't parse.** An unquoted input description containing `: ` made the file invalid YAML (GitHub refuses such a workflow). It is quoted now, and `test_deploy_branch_staging_workflow.py` parses every workflow file.
- `release-compat` passes without checking anything until `PRODUCTION_BASE_URL` is set: set it as soon as production first answers (RUNBOOK → Deploy production). A fork's pull request may not see repository variables, so it would also skip. - **Fixed: `release-compat` failed forever while production ran a Release from before #110.** `release-compat.sh` exited 1 ("predates #110"), so every pull request was red until production was redeployed. Such a Release now passes without checking, with the reason in the job summary (`wedding-release-compat inspect`): nothing can be checked until production runs #110 or later.
- The scans' first run (#154) could not be watched on GitHub before merge: it was reproduced locally with the same pinned scanners (the API image with local stand-ins for the base image and the adapter, which the session couldn't download). If the real adapter binary (`public.ecr.aws/awsguru/aws-lambda-adapter`) brings a finding, `image-scan` is red on the first run: fix or accept it ([security baseline](security-baseline.md#scans)).
- `REQUIRED_CHECKS` names must match the CI job names; if a job is renamed, change the list in the same change (a test enforces it).
- **Fixed: rollbacks stopped on checks that never existed for the target.** A commit from before #105 has no `docs-build`/`api-image` result and one from before #110 no `release-compat`, so "roll back prod" stopped on missing checks unless forced. When the commit's production image exists, missing checks are now waived (listed, not FORCED); failed ones still stop. A rollback to a commit whose image was deleted still needs every check, or "force prod".
- **A rollback to a commit from before Spec 0.3 (#121) applies an `infra/` with no backup module**, so OpenTofu tries to destroy the backup function, schedule, alarms and the locked bucket; the bucket can't be deleted while it holds backups, so `apply-infra` fails and nothing goes live. Production has never run such a commit with real data; if it ever matters, roll back to a commit from Spec 0.3 on.
- The backup image is first built in a real deploy: CI builds only the API image (`api-image`). A broken `ops/db-backup/Dockerfile` fails `build-image` on staging first.
- The roll back suggestion names the Release live before the failed run; it can't know whether that Release was itself good (e.g. after two bad deploys in a row): check the log's earlier comments.
