locals {
  region     = "ap-south-1"
  account_id = data.aws_caller_identity.current.account_id
  repo       = "${var.github_owner}/${var.github_repository}"
  # The `repo` claim carries the ids; `job_workflow_ref` names the repository plainly (#80).
  repo_claim = "${var.github_owner}@${var.github_owner_id}/${var.github_repository}@${var.github_repository_id}"

  # Workflow files the deploy roles trust. Renaming one means changing it here
  # and re-applying the bootstrap first (docs/developer/troubleshooting.md).
  workflow_ci                    = ".github/workflows/ci.yml"
  workflow_deploy_staging        = ".github/workflows/deploy-staging.yml"
  workflow_deploy_branch_staging = ".github/workflows/deploy-branch-staging.yml"
  workflow_deploy_production     = ".github/workflows/deploy-production.yml"
  workflow_read_logs             = ".github/workflows/read-logs.yml"

  # The repo's OIDC subject claim is "repo:<owner>@<id>/<repo>@<id>:ref:<ref>:job_workflow_ref:<owner>/<repo>/<file>@<ref>"
  # because github_actions_repository_oidc_subject_claim_customization_template
  # below includes exactly these claim keys, in this order.
  oidc_claim_keys = ["repo", "ref", "job_workflow_ref"]
  oidc_audience   = "sts.amazonaws.com"

  sub_production      = "repo:${local.repo_claim}:ref:refs/heads/main:job_workflow_ref:${local.repo}/${local.workflow_deploy_production}@refs/heads/main"
  sub_staging_main    = "repo:${local.repo_claim}:ref:refs/heads/main:job_workflow_ref:${local.repo}/${local.workflow_deploy_staging}@refs/heads/main"
  sub_staging_branch  = "repo:${local.repo_claim}:ref:refs/heads/*:job_workflow_ref:${local.repo}/${local.workflow_deploy_branch_staging}@refs/heads/*"
  sub_read_logs       = "repo:${local.repo_claim}:ref:refs/heads/main:job_workflow_ref:${local.repo}/${local.workflow_read_logs}@refs/heads/main"
  sub_pull_request_ci = "repo:${local.repo_claim}:ref:refs/pull/*/merge:job_workflow_ref:${local.repo}/${local.workflow_ci}@refs/pull/*/merge"

  # Names. Staging resources are wedding-staging-*, production wedding-production-*,
  # and every resource carries the tag wedding-env = staging | production.
  staging_prefix    = "wedding-staging-"
  production_prefix = "wedding-production-"
  env_tag           = "wedding-env"

  state_bucket         = "wedding-tofu-state-${local.account_id}"
  state_bucket_arn     = "arn:aws:s3:::${local.state_bucket}"
  state_key_alias      = "alias/wedding-tofu-state"
  staging_state_key    = "staging/terraform.tfstate"
  production_state_key = "production/terraform.tfstate"

  plan_role_name       = "wedding-github-plan"
  staging_role_name    = "wedding-github-deploy-staging"
  production_role_name = "wedding-github-deploy-production"
  logs_role_names = {
    staging    = "wedding-github-logs-staging"
    production = "wedding-github-logs-production"
  }
  staging_boundary_name    = "wedding-boundary-staging"
  production_boundary_name = "wedding-boundary-production"
  staging_boundary_arn     = "arn:aws:iam::${local.account_id}:policy/${local.staging_boundary_name}"
  production_boundary_arn  = "arn:aws:iam::${local.account_id}:policy/${local.production_boundary_name}"
}
