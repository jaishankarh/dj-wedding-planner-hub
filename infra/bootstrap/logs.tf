# Read logs roles (ticket #159; ADR-021 amendment, ADR-020): one per Environment, trusted
# only from the Read logs workflow on main. Each may run CloudWatch Logs reads on its own
# Environment's Lambda log groups in Mumbai (and list log group names, which IAM can't limit
# by name), and nothing else: no data, no secrets, no change. Logs are scrubbed at the source (ADR-021), so what they print holds no personal data.

locals {
  logs_read_actions = [
    "logs:StartQuery", "logs:GetQueryResults", "logs:StopQuery",
    "logs:FilterLogEvents", "logs:DescribeLogGroups",
  ]
  logs_groups_listing = "arn:aws:logs:${local.region}:${local.account_id}:log-group:*"
  logs_groups_staging = [
    "arn:aws:logs:${local.region}:${local.account_id}:log-group:/aws/lambda/${local.staging_prefix}*",
    "arn:aws:logs:${local.region}:${local.account_id}:log-group:/aws/lambda/${local.staging_prefix}*:*",
  ]
  logs_groups_production = [
    "arn:aws:logs:${local.region}:${local.account_id}:log-group:/aws/lambda/${local.production_prefix}*",
    "arn:aws:logs:${local.region}:${local.account_id}:log-group:/aws/lambda/${local.production_prefix}*:*",
  ]
}

data "aws_iam_policy_document" "trust_read_logs" {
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
      values   = [local.sub_read_logs]
    }
  }
}

# --- Staging ----------------------------------------------------------------------------

data "aws_iam_policy_document" "logs_staging" {
  source_policy_documents = [data.aws_iam_policy_document.guard_common.json]

  statement {
    sid       = "ReadThisEnvironmentsLogGroups"
    effect    = "Allow"
    actions   = ["logs:StartQuery", "logs:FilterLogEvents"]
    resources = local.logs_groups_staging
  }

  # The list call that finds the groups: AWS checks it against the empty log-group ARN, never a
  # name or prefix, so it can't be limited to one Environment. It shows names and settings only.
  statement {
    sid       = "ListLogGroups"
    effect    = "Allow"
    actions   = ["logs:DescribeLogGroups"]
    resources = [local.logs_groups_listing]
  }

  # GetQueryResults and StopQuery take no resource in IAM (a query id is not an ARN).
  statement {
    sid       = "FollowItsQueries"
    effect    = "Allow"
    actions   = ["logs:GetQueryResults", "logs:StopQuery"]
    resources = ["*"]
  }

  statement {
    sid         = "NothingElse"
    effect      = "Deny"
    not_actions = local.logs_read_actions
    resources   = ["*"]
  }
}

resource "aws_iam_role" "logs_staging" {
  name                 = local.logs_role_names.staging
  description          = "Read logs workflow on main only: reads staging's scrubbed logs (ADR-021)"
  assume_role_policy   = data.aws_iam_policy_document.trust_read_logs.json
  permissions_boundary = aws_iam_policy.staging_boundary.arn
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "logs_staging" {
  name   = "read-staging-logs"
  role   = aws_iam_role.logs_staging.id
  policy = data.aws_iam_policy_document.logs_staging.json
}

# --- Production -------------------------------------------------------------------------

data "aws_iam_policy_document" "logs_production" {
  source_policy_documents = [data.aws_iam_policy_document.guard_common.json]

  statement {
    sid       = "ReadThisEnvironmentsLogGroups"
    effect    = "Allow"
    actions   = ["logs:StartQuery", "logs:FilterLogEvents"]
    resources = local.logs_groups_production
  }

  statement {
    sid       = "ListLogGroups"
    effect    = "Allow"
    actions   = ["logs:DescribeLogGroups"]
    resources = [local.logs_groups_listing]
  }

  statement {
    sid       = "FollowItsQueries"
    effect    = "Allow"
    actions   = ["logs:GetQueryResults", "logs:StopQuery"]
    resources = ["*"]
  }

  statement {
    sid         = "NothingElse"
    effect      = "Deny"
    not_actions = local.logs_read_actions
    resources   = ["*"]
  }
}

resource "aws_iam_role" "logs_production" {
  name                 = local.logs_role_names.production
  description          = "Read logs workflow on main only: reads production's scrubbed logs (ADR-021)"
  assume_role_policy   = data.aws_iam_policy_document.trust_read_logs.json
  permissions_boundary = aws_iam_policy.production_boundary.arn
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "logs_production" {
  name   = "read-production-logs"
  role   = aws_iam_role.logs_production.id
  policy = data.aws_iam_policy_document.logs_production.json
}
