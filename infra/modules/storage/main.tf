# The two S3 buckets (ADR-005, ADR-012): private (its own KMS key; ID Proofs, bills
# and other personal files, later slices) and public (the web app and Ceremony Assets;
# read only by CloudFront through origin access control, never public). Staff upload
# Ceremony Assets from the browser straight into the public bucket with a presigned
# POST (Spec 3.2), and invoices and bills into the private bucket's upload prefixes
# (Spec 7.1), so both buckets answer CORS for the app's origin.

variable "prefix" {
  description = "Name prefix, e.g. wedding-staging-."
  type        = string
}

variable "app_origin" {
  description = "The app's own origin (https://...), the only one that may POST uploads to either bucket."
  type        = string
}

data "aws_caller_identity" "current" {}

locals {
  private_name = "${var.prefix}private-${data.aws_caller_identity.current.account_id}"
  public_name  = "${var.prefix}public-${data.aws_caller_identity.current.account_id}"
}

resource "aws_kms_key" "private" {
  description             = "${var.prefix}private bucket"
  enable_key_rotation     = true
  deletion_window_in_days = 30
}

resource "aws_kms_alias" "private" {
  name          = "alias/${var.prefix}private"
  target_key_id = aws_kms_key.private.key_id
}

resource "aws_s3_bucket" "private" {
  bucket = local.private_name
}

resource "aws_s3_bucket" "public" {
  bucket = local.public_name
}

resource "aws_s3_bucket_public_access_block" "private" {
  bucket                  = aws_s3_bucket.private.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_public_access_block" "public" {
  bucket                  = aws_s3_bucket.public.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "private" {
  bucket = aws_s3_bucket.private.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_ownership_controls" "public" {
  bucket = aws_s3_bucket.public.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "private" {
  bucket = aws_s3_bucket.private.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "private" {
  bucket = aws_s3_bucket.private.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.private.arn
    }
    bucket_key_enabled = true
  }
}

# Direct uploads (Spec 3.2): the browser POSTs a presigned form. Only the app's own
# origin, only POST; the form itself limits the key, type and size.
resource "aws_s3_bucket_cors_configuration" "public" {
  bucket = aws_s3_bucket.public.id

  cors_rule {
    allowed_methods = ["POST"]
    allowed_origins = [var.app_origin]
    max_age_seconds = 3000
  }
}

# Direct uploads of invoices and bills (Spec 7.1, #238): the same rule for the private
# bucket. The form limits the key to the private upload prefixes (invoices/, bills/).
# Whether browsers reach it on staging and production waits on the connect-src decision
# (#120); the rule is harmless until then.
resource "aws_s3_bucket_cors_configuration" "private" {
  bucket = aws_s3_bucket.private.id

  cors_rule {
    allowed_methods = ["POST"]
    allowed_origins = [var.app_origin]
    max_age_seconds = 3000
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "public" {
  bucket = aws_s3_bucket.public.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Both buckets refuse plain HTTP.
data "aws_iam_policy_document" "tls_only_private" {
  statement {
    sid       = "TlsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.private.arn, "${aws_s3_bucket.private.arn}/*"]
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

resource "aws_s3_bucket_policy" "private" {
  bucket     = aws_s3_bucket.private.id
  policy     = data.aws_iam_policy_document.tls_only_private.json
  depends_on = [aws_s3_bucket_public_access_block.private]
}

output "private_bucket" {
  value = aws_s3_bucket.private.bucket
}

output "private_bucket_arn" {
  value = aws_s3_bucket.private.arn
}

output "private_key_arn" {
  value = aws_kms_key.private.arn
}

output "public_bucket" {
  value = aws_s3_bucket.public.bucket
}

output "public_bucket_arn" {
  value = aws_s3_bucket.public.arn
}

output "public_bucket_regional_domain_name" {
  value = aws_s3_bucket.public.bucket_regional_domain_name
}

output "private_upload_endpoint" {
  description = "Where browsers POST invoice and bill uploads (the private bucket's regional endpoint, Spec 7.1)."
  value       = "https://${aws_s3_bucket.private.bucket_regional_domain_name}"
}

output "public_upload_endpoint" {
  description = "Where browsers POST uploads (the bucket's regional endpoint): the app's CSP allows it in connect-src."
  value       = "https://${aws_s3_bucket.public.bucket_regional_domain_name}"
}
