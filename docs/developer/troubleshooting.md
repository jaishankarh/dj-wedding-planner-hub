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
