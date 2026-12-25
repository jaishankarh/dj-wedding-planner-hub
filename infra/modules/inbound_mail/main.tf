# Receiving on the wedding domain, this environment's part (Spec 5.3, #289): the private bucket SES
# stores raw messages in, its key, and SES's permission to invoke the ops function (the
# `triage-inbound` job). The account's one active receipt rule set, this environment's rule in it and
# the MX record are the bootstrap's (infra/bootstrap/inbound.tf): SES allows one active rule set per
# region, which staging and production share. The bootstrap finds this stack by the parameter
# /wedding/<env>/inbound-mail/bucket (modules/parameters) and builds the same names.
# Everything is in Mumbai. Details: docs/developer/features/triage-inbox.md.

terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

variable "prefix" {
  type = string
}

variable "account_id" {
  type = string
}

variable "ops_role_arn" {
  description = "The ops function's role: the only reader of the raw mail."
  type        = string
}

variable "ops_function_name" {
  type = string
}

data "aws_region" "current" {}

locals {
  bucket_name = "${var.prefix}inbound-mail-${var.account_id}"
  # The bootstrap's rule for this environment (infra/bootstrap/inbound.tf).
  rule_arn = "arn:aws:ses:${data.aws_region.current.region}:${var.account_id}:receipt-rule-set/wedding-inbound:receipt-rule/${var.prefix}inbound"
}

data "aws_iam_policy_document" "key" {
  statement {
    sid       = "AccountAdministersThroughIam"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.account_id}:root"]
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
      values   = [var.account_id]
    }
    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = [local.rule_arn]
    }
  }
}

resource "aws_kms_key" "inbound" {
  description             = "${var.prefix}inbound mail"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.key.json
}

resource "aws_kms_alias" "inbound" {
  name          = "alias/${var.prefix}inbound-mail"
  target_key_id = aws_kms_key.inbound.key_id
}

resource "aws_s3_bucket" "inbound" {
  bucket = local.bucket_name
}

resource "aws_s3_bucket_public_access_block" "inbound" {
  bucket                  = aws_s3_bucket.inbound.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "inbound" {
  bucket = aws_s3_bucket.inbound.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# No bucket key: SES's call to KMS then carries the rule it came from, which the key policy checks.
resource "aws_s3_bucket_server_side_encryption_configuration" "inbound" {
  bucket = aws_s3_bucket.inbound.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.inbound.arn
    }
    bucket_key_enabled = false
  }
}

# Raw mail is gone 30 days after it arrives; the text and attachments the app kept stay (never
# versioned: an old version would outlive the expiry).
resource "aws_s3_bucket_lifecycle_configuration" "inbound" {
  bucket = aws_s3_bucket.inbound.id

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

data "aws_iam_policy_document" "bucket" {
  statement {
    sid       = "OnlySesWrites"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.inbound.arn}/inbound-mail/*"]
    principals {
      type        = "Service"
      identifiers = ["ses.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.rule_arn]
    }
  }

  statement {
    sid       = "NobodyElseWrites"
    effect    = "Deny"
    actions   = ["s3:PutObject*"]
    resources = ["${aws_s3_bucket.inbound.arn}/*"]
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
    resources = ["${aws_s3_bucket.inbound.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "StringNotEquals"
      variable = "aws:PrincipalArn"
      values   = [var.ops_role_arn]
    }
  }

  statement {
    sid       = "TlsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.inbound.arn, "${aws_s3_bucket.inbound.arn}/*"]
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
  bucket     = aws_s3_bucket.inbound.id
  policy     = data.aws_iam_policy_document.bucket.json
  depends_on = [aws_s3_bucket_public_access_block.inbound]
}

resource "aws_lambda_permission" "ses" {
  statement_id   = "ses-inbound-mail"
  action         = "lambda:InvokeFunction"
  function_name  = var.ops_function_name
  principal      = "ses.amazonaws.com"
  source_account = var.account_id
  source_arn     = local.rule_arn
}

output "bucket" {
  value = aws_s3_bucket.inbound.bucket
}

output "bucket_arn" {
  value = aws_s3_bucket.inbound.arn
}

output "key_arn" {
  value = aws_kms_key.inbound.arn
}
