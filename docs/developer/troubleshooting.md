# Troubleshooting

Problems met while building and running the app, with what fixed them. Add an entry for every bug fix that a future developer might hit again.

## A deploy fails with "Not authorized to perform sts:AssumeRoleWithWebIdentity"

The AWS deploy roles (`infra/bootstrap`, ADR-027) trust a workflow only if its OIDC subject claim matches exactly, for example, for production:

```text
repo:jaishankarh/dj-wedding-planner-hub:ref:refs/heads/main:job_workflow_ref:jaishankarh/dj-wedding-planner-hub/.github/workflows/deploy-production.yml@refs/heads/main
```

Usual causes:

- **The workflow ran from the wrong branch.** Production runs only from `main`; Deploy to staging only from `main`.
- **A workflow file was renamed,** or the AWS sign-in moved into a reusable workflow. `job_workflow_ref` then names a different file. Update `infra/bootstrap/locals.tf` and its tests, and re-run the bootstrap ([getting-started](getting-started.md#bootstrap-the-aws-account)).
- **The repo's subject claim template changed.** Someone reset it, or GitHub changed how subject-claim customisation works. Check it with the `curl` in getting-started, step 8: it must show `"use_default": false` and `["repo", "ref", "job_workflow_ref"]`. Re-running the bootstrap sets it back.

**If GitHub changes subject-claim customisation** (a changelog notice, or the format above changes), **re-check the production role's trust before the next production run.** Go to AWS console → IAM → Roles → `wedding-github-deploy-production` → Trust relationships. The `sub` condition must still name `deploy-production.yml` and `refs/heads/main` exactly, with `StringEquals` and no wildcards. Fix it in `infra/bootstrap/locals.tf` (and the tests) and re-apply the bootstrap. Never widen it to a wildcard to make a deploy pass.

## Bootstrap: "no space left on device" in CloudShell

**Symptom:** `bash cloudshell.sh` stops at `tofu init` with `Error while installing hashicorp/aws …: no space left on device`.

**Why:** CloudShell's home folder holds only about 1 GB, and the AWS provider plugin alone is several hundred MB. The first version of the script installed OpenTofu and its plugins there (#65).

**Fixed:** `cloudshell.sh` now keeps the tofu binary and plugins in `/tmp/wedding-tofu` (`TF_DATA_DIR`), deletes a half-installed `.terraform` folder left in the home folder, and checks for about 1.5 GB free before `tofu init`. `/tmp` is wiped when CloudShell ends, which is fine: the plugins are downloaded again, and the state file stays in the repo folder and in the state bucket. If you still hit it, free the home folder with `rm -rf ~/.local/bin/tofu ~/dj-wedding-planner-hub/infra/bootstrap/.terraform` and run the script again.
