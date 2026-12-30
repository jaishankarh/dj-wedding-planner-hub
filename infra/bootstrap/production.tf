# The production deploy role is an administrator of this account, held back by
# guard_production: Mumbai only, no change to the bootstrap or the other state
# files, no long-lived keys, and every role it creates carries the production
# boundary, so nothing it makes can do more than it can.

data "aws_iam_policy_document" "guard_production" {
  source_policy_documents = [data.aws_iam_policy_document.guard_common.json]

  # Receiving (inbound.tf): SES has one active receipt rule set for the whole account, which both
  # environments share, so the set and its rules are the bootstrap's. Staging's role never had them.
  statement {
    sid       = "ReceiptRulesAreTheBootstraps"
    effect    = "Deny"
    actions   = ["ses:*Receipt*"]
    resources = ["*"]
  }

  statement {
    sid     = "OnlyTheProductionStateFile"
    effect  = "Deny"
    actions = ["s3:PutObject*", "s3:DeleteObject*", "s3:RestoreObject"]
    resources = [
      "${local.state_bucket_arn}/staging/*",
      "${local.state_bucket_arn}/bootstrap/*",
    ]
  }

  statement {
    sid       = "NewRolesKeepProductionBoundary"
    effect    = "Deny"
    actions   = ["iam:CreateRole", "iam:PutRolePermissionsBoundary"]
    resources = ["*"]
    condition {
      test     = "StringNotEquals"
      variable = "iam:PermissionsBoundary"
      values   = [local.production_boundary_arn]
    }
  }

  # Changing another role's trust or policies would be a way around this guard.
  statement {
    sid    = "OnlyProductionRolesChange"
    effect = "Deny"
    actions = [
      "iam:UpdateAssumeRolePolicy", "iam:AttachRolePolicy", "iam:DetachRolePolicy",
      "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:UpdateRole", "iam:DeleteRole",
    ]
    not_resources = ["arn:aws:iam::${local.account_id}:role/${local.production_prefix}*"]
  }

  statement {
    sid           = "OnlyProductionPoliciesChange"
    effect        = "Deny"
    actions       = ["iam:CreatePolicyVersion", "iam:SetDefaultPolicyVersion", "iam:DeletePolicy", "iam:DeletePolicyVersion"]
    not_resources = ["arn:aws:iam::${local.account_id}:policy/${local.production_prefix}*"]
  }
}

resource "aws_iam_role_policy" "deploy_production" {
  name   = "production-guard"
  role   = aws_iam_role.deploy_production.id
  policy = data.aws_iam_policy_document.guard_production.json
}

resource "aws_iam_role_policy_attachment" "deploy_production_admin" {
  role       = aws_iam_role.deploy_production.name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}

data "aws_iam_policy_document" "production_boundary" {
  source_policy_documents   = [data.aws_iam_policy_document.guard_production.json]
  override_policy_documents = [data.aws_iam_policy_document.guard_model_calls_boundary.json]

  statement {
    sid       = "UpToTheGuard"
    effect    = "Allow"
    actions   = ["*"]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "production_boundary" {
  name        = local.production_boundary_name
  description = "Permissions boundary for roles created by production deploys"
  policy      = data.aws_iam_policy_document.production_boundary.json
}
