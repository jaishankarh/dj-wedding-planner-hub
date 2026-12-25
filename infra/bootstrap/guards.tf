# Deny rules shared by a deploy role and the permissions boundary of every role
# it creates, so a role made by a deploy can never do more than the deploy could.

locals {
  # Actions the Mumbai lock leaves out: services with no region (or whose API lives in
  # us-east-1), and model calls, which ModelCallsOnlyInIndia locks to India instead (ADR-025).
  # Everything else must be called in ap-south-1.
  global_actions = [
    "iam:*", "sts:*", "cloudfront:*", "cloudfront-keyvaluestore:*", "route53:*", "acm:*", "wafv2:*",
    "support:*", "health:*", "budgets:*", "ce:*", "organizations:Describe*", "organizations:List*",
    "bedrock:InvokeModel",
    # Requesting a CloudFront certificate in us-east-1 makes ACM look up AWS's own aws/acm key there and
    # take a grant on it; CertificatesMumbaiOrCloudFront below keeps both to Mumbai and us-east-1.
    "kms:DescribeKey", "kms:CreateGrant",
  ]

  # Bedrock's India inference profile may run a model in Hyderabad (ADR-025).
  india_model_actions = ["bedrock:InvokeModel"]
  india_model_region  = "ap-south-2"

  # The one way a model call may leave India (ADR-018 §4): a Claude global inference profile, for
  # Headcount's de-identified aggregates. Only the role policy naming that profile can use it.
  headcount_fallback_profiles = "arn:aws:bedrock:${local.region}:${local.account_id}:inference-profile/global.anthropic.*"

  bootstrap_iam_resources = [
    "arn:aws:iam::${local.account_id}:role/wedding-github-*",
    "arn:aws:iam::${local.account_id}:policy/wedding-boundary-*",
    "arn:aws:iam::${local.account_id}:oidc-provider/*",
  ]

  # Object reads and writes the state needs; nothing else on the bucket.
  state_object_actions = [
    "s3:GetObject", "s3:GetObjectVersion", "s3:PutObject", "s3:DeleteObject",
    "s3:ListBucket", "s3:GetBucketLocation", "s3:GetBucketVersioning",
  ]
  state_key_use_actions = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
}

# The boundaries' own ModelCallsOnlyInIndia, replacing guard_common's by its Sid: the roles a deploy
# creates may also call a model through a Claude global inference profile, for Headcount's
# de-identified aggregates (ADR-018 §4, #310). Both conditions must hold to deny, so such a call is not
# refused for where it runs; only the role policy naming that profile (modules/app) allows one. The
# deploy roles keep the stricter statement: they call no model.
data "aws_iam_policy_document" "guard_model_calls_boundary" {
  statement {
    sid       = "ModelCallsOnlyInIndia"
    effect    = "Deny"
    actions   = local.india_model_actions
    resources = ["*"]
    condition {
      test     = "StringNotEquals"
      variable = "aws:RequestedRegion"
      values   = [local.region, local.india_model_region]
    }
    condition {
      test     = "ArnNotLike"
      variable = "bedrock:InferenceProfileArn"
      values   = [local.headcount_fallback_profiles]
    }
  }
}

# Region lock, bootstrap protection and boundary inheritance, for every role.
data "aws_iam_policy_document" "guard_common" {
  statement {
    sid         = "MumbaiOnly"
    effect      = "Deny"
    not_actions = local.global_actions
    resources   = ["*"]
    condition {
      test     = "StringNotEquals"
      variable = "aws:RequestedRegion"
      values   = [local.region]
    }
  }

  # Bill Reading (ADR-025, Spec 7.2 #256): Bedrock's India inference profile, called in Mumbai,
  # runs its model in Mumbai or Hyderabad, and that hop is authorized in Hyderabad. A model call is
  # the only thing allowed there; the function roles (modules/app) name only the India profile.
  statement {
    sid       = "ModelCallsOnlyInIndia"
    effect    = "Deny"
    actions   = local.india_model_actions
    resources = ["*"]
    condition {
      test     = "StringNotEquals"
      variable = "aws:RequestedRegion"
      values   = [local.region, local.india_model_region]
    }
  }

  # CloudFront certificates must be issued in us-east-1; nothing else may be. The certificate
  # request's key lookup (kms:DescribeKey, read-only) and grant follow the certificate's regions.
  statement {
    sid       = "CertificatesMumbaiOrCloudFront"
    effect    = "Deny"
    actions   = ["acm:*", "wafv2:*", "kms:DescribeKey", "kms:CreateGrant"]
    resources = ["*"]
    condition {
      test     = "StringNotEquals"
      variable = "aws:RequestedRegion"
      values   = [local.region, "us-east-1"]
    }
  }

  statement {
    sid       = "KeepBootstrapIamExceptReads"
    effect    = "Deny"
    actions   = ["iam:Create*", "iam:Delete*", "iam:Update*", "iam:Put*", "iam:Attach*", "iam:Detach*", "iam:Tag*", "iam:Untag*", "iam:Add*", "iam:Remove*", "iam:SetDefaultPolicyVersion", "iam:PassRole"]
    resources = local.bootstrap_iam_resources
  }

  statement {
    sid         = "KeepStateBucket"
    effect      = "Deny"
    not_actions = local.state_object_actions
    resources   = [local.state_bucket_arn, "${local.state_bucket_arn}/*"]
  }

  statement {
    sid         = "KeepStateKey"
    effect      = "Deny"
    not_actions = local.state_key_use_actions
    resources   = [aws_kms_key.state.arn]
  }

  # The wedding domain's DNS (#225, dns.tf). Deploys add their hosts' alias records and
  # their certificates' validation records (A, AAAA, CNAME) in the wedding zone and
  # nowhere else; the zone, its CAA and the mail records (email.tf) are the bootstrap's.
  statement {
    sid           = "DnsOnlyInTheWeddingZone"
    effect        = "Deny"
    actions       = ["route53:ChangeResourceRecordSets"]
    not_resources = [local.wedding_zone_arn]
  }

  statement {
    sid       = "DnsOnlyHostAndCertificateRecordTypes"
    effect    = "Deny"
    actions   = ["route53:ChangeResourceRecordSets"]
    resources = ["*"]
    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "route53:ChangeResourceRecordSetsRecordTypes"
      values   = ["CAA", "MX", "TXT", "NS", "SOA", "SPF", "SRV", "PTR", "NAPTR", "DS", "TLSA", "SSHFP", "SVCB", "HTTPS"]
    }
  }

  statement {
    sid       = "DnsKeepTheMailRecords"
    effect    = "Deny"
    actions   = ["route53:ChangeResourceRecordSets"]
    resources = ["*"]
    condition {
      test     = "ForAnyValue:StringLike"
      variable = "route53:ChangeResourceRecordSetsNormalizedRecordNames"
      values   = ["*._domainkey.${var.domain}", "_dmarc.${var.domain}", "mail.${var.domain}"]
    }
  }

  # What no deploy may do on anything. One statement, because IAM limits a policy's length:
  # - SES's account suppression settings and its one contact list are the bootstrap's (ses.tf);
  # - no long-lived credentials;
  # - no boundary is ever dropped;
  # - the DNS zone itself (create, delete, VPCs, DNSSEC and its keys) is the bootstrap's (dns.tf).
  statement {
    sid    = "BootstrapOnly"
    effect = "Deny"
    actions = [
      "ses:PutAccountSuppressionAttributes", "ses:CreateContactList", "ses:UpdateContactList", "ses:DeleteContactList",
      "iam:CreateUser", "iam:CreateAccessKey", "iam:CreateLoginProfile", "iam:UpdateLoginProfile", "iam:CreateServiceSpecificCredential",
      "iam:DeleteRolePermissionsBoundary", "iam:DeleteUserPermissionsBoundary",
      "route53:CreateHostedZone", "route53:DeleteHostedZone", "route53:UpdateHostedZoneComment",
      "route53:*ssociateVPC*HostedZone", "route53:*HostedZoneDNSSEC", "route53:*KeySigningKey",
    ]
    resources = ["*"]
  }
}

# Staging: never production, never anything but the staging state file.
data "aws_iam_policy_document" "guard_staging" {
  source_policy_documents = [data.aws_iam_policy_document.guard_common.json]

  statement {
    sid     = "NoProductionByName"
    effect  = "Deny"
    actions = ["*"]
    # IAM refuses a wildcard service in an ARN ("Resource vendor must be fully qualified"),
    # so each service the stacks name resources in is listed. A stack that starts using
    # another such service adds a line here (#65).
    resources = [
      "arn:aws:acm:*:*:*${local.production_prefix}*",
      "arn:aws:cloudfront:*:*:*${local.production_prefix}*",
      "arn:aws:cloudwatch:*:*:*${local.production_prefix}*",
      "arn:aws:ecr:*:*:*${local.production_prefix}*",
      "arn:aws:events:*:*:*${local.production_prefix}*",
      "arn:aws:kms:*:*:*${local.production_prefix}*",
      "arn:aws:lambda:*:*:*${local.production_prefix}*",
      "arn:aws:logs:*:*:*${local.production_prefix}*",
      "arn:aws:scheduler:*:*:*${local.production_prefix}*",
      "arn:aws:secretsmanager:*:*:*${local.production_prefix}*",
      "arn:aws:ses:*:*:*${local.production_prefix}*",
      "arn:aws:sns:*:*:*${local.production_prefix}*",
      "arn:aws:sqs:*:*:*${local.production_prefix}*",
      "arn:aws:ssm:*:*:*${local.production_prefix}*",
      "arn:aws:s3:::${local.production_prefix}*",
      "arn:aws:ssm:*:*:parameter/wedding/production/*",
      "arn:aws:iam::*:role/${local.production_prefix}*",
      "arn:aws:iam::*:policy/${local.production_prefix}*",
    ]
  }

  statement {
    sid       = "NoProductionByTag"
    effect    = "Deny"
    actions   = ["*"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/${local.env_tag}"
      values   = ["production"]
    }
  }

  statement {
    sid       = "NoProductionTags"
    effect    = "Deny"
    actions   = ["*"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/${local.env_tag}"
      values   = ["production"]
    }
  }

  statement {
    sid     = "NoOtherStateFiles"
    effect  = "Deny"
    actions = ["s3:GetObject*", "s3:PutObject*", "s3:DeleteObject*", "s3:RestoreObject"]
    resources = [
      "${local.state_bucket_arn}/production/*",
      "${local.state_bucket_arn}/bootstrap/*",
    ]
  }

  # Reading data: staging buckets, parameters and logs only (staging is seed-only).
  statement {
    sid           = "ReadOnlyStagingObjects"
    effect        = "Deny"
    actions       = ["s3:GetObject*"]
    not_resources = ["arn:aws:s3:::${local.staging_prefix}*/*", "${local.state_bucket_arn}/staging/*"]
  }

  statement {
    sid           = "ReadOnlyStagingParameters"
    effect        = "Deny"
    actions       = ["ssm:GetParameter*"]
    not_resources = ["arn:aws:ssm:${local.region}:${local.account_id}:parameter/wedding/staging/*"]
  }

  statement {
    sid     = "ReadOnlyStagingLogs"
    effect  = "Deny"
    actions = ["logs:GetLogEvents", "logs:FilterLogEvents", "logs:StartQuery", "logs:StartLiveTail", "logs:GetLogRecord"]
    not_resources = [
      "arn:aws:logs:${local.region}:${local.account_id}:log-group:/aws/lambda/${local.staging_prefix}*",
      "arn:aws:logs:${local.region}:${local.account_id}:log-group:${local.staging_prefix}*",
    ]
  }

  statement {
    sid       = "NoSecretsManager"
    effect    = "Deny"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = ["*"]
  }

  # Roles made by a staging deploy carry the staging boundary, and so on down.
  statement {
    sid       = "NewRolesKeepStagingBoundary"
    effect    = "Deny"
    actions   = ["iam:CreateRole", "iam:PutRolePermissionsBoundary"]
    resources = ["*"]
    condition {
      test     = "StringNotEquals"
      variable = "iam:PermissionsBoundary"
      values   = [local.staging_boundary_arn]
    }
  }
}
