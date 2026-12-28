# Receiving email on the wedding domain (Spec 5.3, #289). SES allows ONE active receipt rule set per
# region per account, and staging and production share this account: the set, both environments'
# rules and their MX records live here, so no stack's apply can switch off the other's receiving, and
# no deploy role can change any of it (guards.tf, BootstrapOnly).
#
# Each environment has its own addresses (production @<domain>, staging @staging.<domain>), so real
# replies can never reach staging. Each has its own bucket and key, here too and for both environments
# always: a deploy applies the target commit's stack, so nothing that holds mail may be a stack's, or
# rolling back to a Release from before receiving would try to destroy it. A rule needs that stack's
# Lambda permission (modules/inbound_mail), so it is made only once the stack has been deployed: the
# stack writes
# /wedding/<env>/inbound-mail/bucket. Re-apply this root after an environment's first deploy with it.
# `codes@` has no rule: SES refuses mail to it.

locals {
  inbound_hosts = { production = var.domain, staging = "staging.${var.domain}" }
  inbound = {
    for environment, host in local.inbound_hosts : environment => host
    if length(data.aws_ssm_parameters_by_path.inbound[environment].names) > 0
  }
  inbound_rule_arns = {
    for environment, host in local.inbound_hosts :
    environment => "arn:aws:ses:${local.region}:${local.account_id}:receipt-rule-set/wedding-inbound:receipt-rule/wedding-${environment}-inbound"
  }
}

# Only the bucket's name is under this path: nothing secret reaches this state.
data "aws_ssm_parameters_by_path" "inbound" {
  for_each        = toset(["production", "staging"])
  path            = "/wedding/${each.key}/inbound-mail"
  with_decryption = false
}

data "aws_iam_policy_document" "inbound_key" {
  for_each = local.inbound_hosts

  statement {
    sid       = "AccountAdministersThroughIam"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.account_id}:root"]
    }
  }

  statement {
    sid = "SesEncryptsWhatItStores"
    # Decrypt too: S3 needs it from the writer of a multipart upload, which large mail (photos) may use.
    actions   = ["kms:Decrypt", "kms:GenerateDataKey*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["ses.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = [local.inbound_rule_arns[each.key]]
    }
  }
}

resource "aws_kms_key" "inbound" {
  for_each                = local.inbound_hosts
  description             = "wedding-${each.key}-inbound mail"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.inbound_key[each.key].json
  tags                    = { "wedding-env" = each.key } # the deploy guards go by it

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_kms_alias" "inbound" {
  for_each      = local.inbound_hosts
  name          = "alias/wedding-${each.key}-inbound-mail" # the ops role is let in by it (modules/app)
  target_key_id = aws_kms_key.inbound[each.key].key_id
}

resource "aws_s3_bucket" "inbound" {
  for_each = local.inbound_hosts
  bucket   = "wedding-${each.key}-inbound-mail-${local.account_id}"
  tags     = { "wedding-env" = each.key }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "inbound" {
  for_each                = local.inbound_hosts
  bucket                  = aws_s3_bucket.inbound[each.key].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "inbound" {
  for_each = local.inbound_hosts
  bucket   = aws_s3_bucket.inbound[each.key].id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# No bucket key: SES's call to KMS then carries the rule it came from, which the key policy checks.
resource "aws_s3_bucket_server_side_encryption_configuration" "inbound" {
  for_each = local.inbound_hosts
  bucket   = aws_s3_bucket.inbound[each.key].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.inbound[each.key].arn
    }
    bucket_key_enabled = false
  }
}

# Raw mail is gone 30 days after it arrives; the text and attachments the app kept stay (never
# versioned: an old version would outlive the expiry).
resource "aws_s3_bucket_lifecycle_configuration" "inbound" {
  for_each = local.inbound_hosts
  bucket   = aws_s3_bucket.inbound[each.key].id

  rule {
    id     = "raw-mail-expires"
    status = "Enabled"
    filter {
      prefix = ""
    }
    expiration {
      days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

data "aws_iam_policy_document" "inbound_bucket" {
  for_each = local.inbound_hosts

  statement {
    sid       = "OnlySesWrites"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.inbound[each.key].arn}/inbound-mail/*"]
    principals {
      type        = "Service"
      identifiers = ["ses.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.inbound_rule_arns[each.key]]
    }
  }

  statement {
    sid       = "NobodyElseWrites"
    effect    = "Deny"
    actions   = ["s3:PutObject*"]
    resources = ["${aws_s3_bucket.inbound[each.key].arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "StringNotEquals"
      variable = "aws:PrincipalServiceName"
      values   = ["ses.amazonaws.com"]
    }
  }

  statement {
    sid       = "OnlyOpsReads"
    effect    = "Deny"
    actions   = ["s3:GetObject*"]
    resources = ["${aws_s3_bucket.inbound[each.key].arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "StringNotEquals"
      variable = "aws:PrincipalArn"
      values   = ["arn:aws:iam::${local.account_id}:role/wedding-${each.key}-ops"] # modules/app
    }
  }

  statement {
    sid       = "TlsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.inbound[each.key].arn, "${aws_s3_bucket.inbound[each.key].arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "inbound" {
  for_each   = local.inbound_hosts
  bucket     = aws_s3_bucket.inbound[each.key].id
  policy     = data.aws_iam_policy_document.inbound_bucket[each.key].json
  depends_on = [aws_s3_bucket_public_access_block.inbound]
}

resource "aws_ses_receipt_rule_set" "wedding" {
  rule_set_name = "wedding-inbound"
}

resource "aws_ses_active_receipt_rule_set" "wedding" {
  rule_set_name = aws_ses_receipt_rule_set.wedding.rule_set_name
}

resource "aws_ses_receipt_rule" "inbound" {
  for_each      = local.inbound
  name          = "wedding-${each.key}-inbound"
  rule_set_name = aws_ses_receipt_rule_set.wedding.rule_set_name
  recipients    = [for box in ["rsvp", "invites", "updates"] : "${box}@${each.value}"]
  enabled       = true
  scan_enabled  = true # spam and virus verdicts

  # SES checks it may write before it makes the rule.
  depends_on = [aws_s3_bucket_policy.inbound, aws_s3_bucket_server_side_encryption_configuration.inbound]

  # The raw message first, then the ops function, which reads it.
  s3_action {
    bucket_name       = aws_s3_bucket.inbound[each.key].bucket
    object_key_prefix = "inbound-mail/"
    position          = 1
  }

  lambda_action {
    function_arn    = "arn:aws:lambda:${local.region}:${local.account_id}:function:wedding-${each.key}-ops"
    invocation_type = "Event"
    position        = 2
  }
}

resource "aws_route53_record" "inbound_mx" {
  for_each = local.inbound
  zone_id  = aws_route53_zone.wedding.zone_id
  name     = each.value
  type     = "MX"
  ttl      = 1800
  records  = ["10 inbound-smtp.${local.region}.amazonaws.com"]

  depends_on = [aws_ses_receipt_rule.inbound]
}
