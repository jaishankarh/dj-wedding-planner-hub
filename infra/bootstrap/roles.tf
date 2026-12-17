# --- Production deploy role: only "Deploy production" on main --------------------

data "aws_iam_policy_document" "trust_production" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = [local.oidc_audience]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [local.sub_production]
    }
  }
}

resource "aws_iam_role" "deploy_production" {
  name                 = local.production_role_name
  description          = "Deploy production workflow on main only (ADR-020, ADR-027)"
  assume_role_policy   = data.aws_iam_policy_document.trust_production.json
  max_session_duration = 3600
}

# --- Staging deploy role: Deploy to staging (main) and Deploy branch to staging ---

data "aws_iam_policy_document" "trust_staging" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = [local.oidc_audience]
    }
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [local.sub_staging_main, local.sub_staging_branch]
    }
  }
}

resource "aws_iam_role" "deploy_staging" {
  name                 = local.staging_role_name
  description          = "Staging deploy workflows only; limited to wedding-staging-* (ADR-020, ADR-027)"
  assume_role_policy   = data.aws_iam_policy_document.trust_staging.json
  max_session_duration = 3600
}

# --- Plan role: read-only, for tofu plan on pull requests --------------------------

data "aws_iam_policy_document" "trust_plan" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = [local.oidc_audience]
    }
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [local.sub_pull_request_ci]
    }
  }
}

resource "aws_iam_role" "plan" {
  name                 = local.plan_role_name
  description          = "Read-only tofu plan for pull requests (ADR-027)"
  assume_role_policy   = data.aws_iam_policy_document.trust_plan.json
  max_session_duration = 3600
}
