# What the staging deploy role may do: everything named wedding-staging-* or
# tagged wedding-env = staging, plus the staging state file. guard_staging
# (guards.tf) denies production by name, tag and state key.

locals {
  staging_arn = {
    lambda    = "arn:aws:lambda:${local.region}:${local.account_id}:function:${local.staging_prefix}*"
    ecr       = "arn:aws:ecr:${local.region}:${local.account_id}:repository/${local.staging_prefix}*"
    ssm       = "arn:aws:ssm:${local.region}:${local.account_id}:parameter/wedding/staging/*"
    logs      = "arn:aws:logs:${local.region}:${local.account_id}:log-group:"
    scheduler = "arn:aws:scheduler:${local.region}:${local.account_id}:schedule"
    iam       = "arn:aws:iam::${local.account_id}"
    sns       = "arn:aws:sns:${local.region}:${local.account_id}"
    alarm     = "arn:aws:cloudwatch:${local.region}:${local.account_id}:alarm"
  }
}

data "aws_iam_policy_document" "staging_permissions" {
  source_policy_documents = [data.aws_iam_policy_document.guard_staging.json]

  statement {
    sid     = "StagingByName"
    effect  = "Allow"
    actions = ["lambda:*", "ecr:*", "s3:*", "logs:*", "ssm:*", "scheduler:*", "ses:*", "sns:*", "cloudwatch:*", "events:*"]
    resources = [
      local.staging_arn.lambda,
      "${local.staging_arn.lambda}:*",
      local.staging_arn.ecr,
      "arn:aws:s3:::${local.staging_prefix}*",
      "arn:aws:s3:::${local.staging_prefix}*/*",
      "${local.staging_arn.logs}/aws/lambda/${local.staging_prefix}*",
      "${local.staging_arn.logs}${local.staging_prefix}*",
      local.staging_arn.ssm,
      "${local.staging_arn.scheduler}-group/${local.staging_prefix}*",
      "${local.staging_arn.scheduler}/${local.staging_prefix}*/*",
      "arn:aws:ses:${local.region}:${local.account_id}:configuration-set/${local.staging_prefix}*",
      # The rule that takes SES delivery events to the ops function (Spec 4.5, #192), on the default bus.
      "arn:aws:events:${local.region}:${local.account_id}:rule/${local.staging_prefix}*",
      # The alerts topic (and its subscriptions) and the backup alarms (Spec 0.3, #121).
      "${local.staging_arn.sns}:${local.staging_prefix}*",
      "${local.staging_arn.alarm}:${local.staging_prefix}*",
    ]
  }

  statement {
    sid       = "AccountWideCalls"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken", "logs:DescribeLogGroups"]
    resources = ["*"]
  }

  statement {
    sid    = "StagingRoles"
    effect = "Allow"
    actions = [
      "iam:CreateRole", "iam:DeleteRole", "iam:UpdateRole", "iam:UpdateRoleDescription",
      "iam:UpdateAssumeRolePolicy", "iam:TagRole", "iam:UntagRole",
      "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:AttachRolePolicy", "iam:DetachRolePolicy",
      "iam:PutRolePermissionsBoundary", "iam:PassRole",
      "iam:CreatePolicy", "iam:DeletePolicy", "iam:CreatePolicyVersion", "iam:DeletePolicyVersion",
      "iam:TagPolicy", "iam:UntagPolicy",
    ]
    resources = [
      "${local.staging_arn.iam}:role/${local.staging_prefix}*",
      "${local.staging_arn.iam}:policy/${local.staging_prefix}*",
    ]
  }

  # Things AWS names by id, not by our name: allowed only when tagged staging.
  statement {
    sid       = "CreateTaggedStaging"
    effect    = "Allow"
    actions   = ["kms:CreateKey", "kms:TagResource", "cloudfront:CreateDistribution*", "cloudfront:TagResource", "acm:RequestCertificate", "acm:AddTagsToCertificate"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/${local.env_tag}"
      values   = ["staging"]
    }
  }

  statement {
    sid       = "ManageTaggedStaging"
    effect    = "Allow"
    actions   = ["kms:*", "cloudfront:*", "acm:*"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/${local.env_tag}"
      values   = ["staging"]
    }
  }

  # Saved Logs Insights queries (modules/alarms) have no name or tag in any ARN: the one resource
  # IAM checks is the empty log-group/log-stream ARN, so this cannot be limited to wedding-staging-*
  # names (known gap: getting-started.md, Bootstrap). Reads come from ReadOnlyAccess.
  statement {
    sid       = "SavedLogsInsightsQueries"
    effect    = "Allow"
    actions   = ["logs:PutQueryDefinition", "logs:DeleteQueryDefinition"]
    resources = ["${local.staging_arn.logs}:log-stream:"]
  }

  # ACM takes a grant on AWS's own aws/acm key (AWS-managed, untagged) when it issues a CloudFront
  # certificate: allowed in us-east-1 only, only through ACM and only for an AWS service's use.
  statement {
    sid       = "AcmKeyGrant"
    effect    = "Allow"
    actions   = ["kms:CreateGrant"]
    resources = ["arn:aws:kms:us-east-1:${local.account_id}:key/*"]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["acm.us-east-1.amazonaws.com"]
    }
    condition {
      test     = "Bool"
      variable = "kms:GrantIsForAWSResource"
      values   = ["true"]
    }
  }

  statement {
    sid       = "StagingKeyAliases"
    effect    = "Allow"
    actions   = ["kms:CreateAlias", "kms:DeleteAlias", "kms:UpdateAlias"]
    resources = ["arn:aws:kms:${local.region}:${local.account_id}:alias/${local.staging_prefix}*"]
  }

  # CloudFront access controls and policies have neither names in their ARNs nor
  # tags, so they cannot be limited to staging (known gap: getting-started.md, Bootstrap).
  statement {
    sid    = "CloudFrontSharedObjects"
    effect = "Allow"
    actions = [
      "cloudfront:*OriginAccessControl*", "cloudfront:*ResponseHeadersPolicy*",
      "cloudfront:*CachePolicy*", "cloudfront:*OriginRequestPolicy*",
    ]
    resources = ["*"]
  }

  # Edge functions are named wedding-staging-*; key-value stores are named by id and
  # neither carries tags. The stores cannot be limited to staging (same known gap as above).
  statement {
    sid     = "StagingEdgeFunctions"
    effect  = "Allow"
    actions = ["cloudfront:*Function*"]
    resources = [
      "arn:aws:cloudfront::${local.account_id}:function/${local.staging_prefix}*",
    ]
  }

  statement {
    sid       = "KeyValueStores"
    effect    = "Allow"
    actions   = ["cloudfront:*KeyValueStore*", "cloudfront-keyvaluestore:*"]
    resources = ["arn:aws:cloudfront::${local.account_id}:key-value-store/*"]
  }

  # staging.<domain> records (hosts and certificate validation) in the wedding zone (dns.tf).
  statement {
    sid       = "StagingDnsRecords"
    effect    = "Allow"
    actions   = ["route53:ChangeResourceRecordSets"]
    resources = [local.wedding_zone_arn]
    condition {
      test     = "ForAllValues:StringLike"
      variable = "route53:ChangeResourceRecordSetsNormalizedRecordNames"
      values   = ["staging.*", "*.staging.*"]
    }
    condition {
      test     = "Null"
      variable = "route53:ChangeResourceRecordSetsNormalizedRecordNames"
      values   = ["false"]
    }
  }

  statement {
    sid       = "StagingStateFile"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${local.state_bucket_arn}/staging/*"]
  }

  statement {
    sid       = "StagingStateListing"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [local.state_bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["staging/*"]
    }
  }

  statement {
    sid       = "StateEncryption"
    effect    = "Allow"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = [aws_kms_key.state.arn]
  }
}

resource "aws_iam_role_policy" "deploy_staging" {
  name   = "staging-only"
  role   = aws_iam_role.deploy_staging.id
  policy = data.aws_iam_policy_document.staging_permissions.json
}

resource "aws_iam_role_policy_attachment" "deploy_staging_read" {
  role       = aws_iam_role.deploy_staging.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

# Boundary for every role a staging deploy creates (Lambda and Scheduler roles).
data "aws_iam_policy_document" "staging_boundary" {
  source_policy_documents   = [data.aws_iam_policy_document.guard_staging.json]
  override_policy_documents = [data.aws_iam_policy_document.guard_model_calls_boundary.json]

  statement {
    sid       = "UpToTheGuard"
    effect    = "Allow"
    actions   = ["*"]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "staging_boundary" {
  name        = local.staging_boundary_name
  description = "Permissions boundary for roles created by staging deploys"
  policy      = data.aws_iam_policy_document.staging_boundary.json
}
