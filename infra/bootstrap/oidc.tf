# GitHub Actions signs in to AWS with short-lived OIDC tokens; no AWS keys exist.
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = [local.oidc_audience]

  lifecycle {
    prevent_destroy = true
  }
}

# Puts the workflow file and ref into the subject claim, so each role's trust
# can name exactly which workflow may assume it. If this template changes, the
# trust conditions in roles.tf must change with it.
resource "github_actions_repository_oidc_subject_claim_customization_template" "repo" {
  repository         = var.github_repository
  use_default        = false
  include_claim_keys = local.oidc_claim_keys
}
