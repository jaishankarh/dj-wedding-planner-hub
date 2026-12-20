# The docs site's hosting (ADR-026, ADR-028; Spec 0.4 #95): a private S3 bucket behind its own
# CloudFront distribution (origin access control), with the Docs Pass edge function in front
# of every request and its key-value store holding the pass keys. Staging and production
# call this module through the stack and differ only in variables.
#
# The domain, certificate and DNS zone come from the stack (#225): the certificate is the
# stack's us-east-1 one, covering the docs host. With no domain (WEDDING_DOMAIN unset) the
# distribution answers on its cloudfront.net name and the edge function's docs origin is a
# placeholder: the site is built and published but not usable. The pass keys are never in code or state: the deploy copies
# them from SSM into the key-value store (scripts/docs/publish.sh).

variable "prefix" {
  description = "Name prefix, e.g. wedding-staging-."
  type        = string
}

variable "environment" {
  description = "staging or production; baked into the edge function and the cookie it reads."
  type        = string
}

variable "noindex" {
  description = "Add X-Robots-Tag: noindex, nofollow (staging)."
  type        = bool
}

variable "app_origin" {
  description = "The app's public origin; the edge function sends signed-out readers to its Docs Pass endpoint."
  type        = string
}

variable "docs_domain" {
  description = "Host name of the docs site (docs.<domain>, docs.staging.<domain>); null until the domain exists."
  type        = string
  default     = null
}

variable "certificate_arn" {
  description = "Issued ACM certificate (us-east-1) covering docs_domain; set whenever docs_domain is."
  type        = string
  default     = null
}

variable "zone_id" {
  description = "Route 53 hosted zone for docs_domain; null leaves DNS to be added by hand."
  type        = string
  default     = null
}

variable "parameter_prefix" {
  description = "SSM path the publish step reads, e.g. /wedding/staging."
  type        = string
}

data "aws_caller_identity" "current" {}

locals {
  # The docs site's own browser security policy (Spec 0.2, #152): security/headers.json, "docs" entry.
  headers_policy     = jsondecode(file("${path.module}/../../../security/headers.json"))
  csp                = join("; ", [for name, sources in local.headers_policy.docs.csp : join(" ", concat([name], sources))])
  permissions_policy = join(", ", [for feature in local.headers_policy.permissions_policy_denied : "${feature}=()"])

  bucket_name = "${var.prefix}docs-${data.aws_caller_identity.current.account_id}"
  has_domain  = var.docs_domain != null
  # The certificate is made in the same apply (unknown at plan), so only the domain decides.
  has_cert = local.has_domain
  # Placeholder until the domain exists: the function must hold some origin, and a
  # reserved-for-invalid name can never be a real site.
  docs_origin = local.has_domain ? "https://${var.docs_domain}" : "https://docs.invalid"

  edge_code = replace(
    replace(
      replace(file("${path.module}/../../../docs-site/edge/edge.js"), "__ENVIRONMENT__", var.environment),
      "__DOCS_ORIGIN__", local.docs_origin
    ),
    "__APP_ORIGIN__", var.app_origin
  )

  caching_optimized = "658327ea-f89d-4fab-a63d-7e88639e58f6"
}

# --- Private bucket ---------------------------------------------------------------

resource "aws_s3_bucket" "docs" {
  bucket = local.bucket_name
}

resource "aws_s3_bucket_public_access_block" "docs" {
  bucket                  = aws_s3_bucket.docs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "docs" {
  bucket = aws_s3_bucket.docs.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "docs" {
  bucket = aws_s3_bucket.docs.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# --- Edge function and its key-value store ----------------------------------------

resource "aws_cloudfront_key_value_store" "docs" {
  name    = "${var.prefix}docs-pass-keys"
  comment = "Docs Pass verification keys, copied from SSM by the deploy (docs-pass-current, docs-pass-previous)"
}

resource "aws_cloudfront_function" "docs_pass" {
  name                         = "${var.prefix}docs-pass"
  runtime                      = "cloudfront-js-2.0"
  comment                      = "Checks the Docs Pass before any docs page is served (ADR-028)"
  publish                      = true
  code                         = local.edge_code
  key_value_store_associations = [aws_cloudfront_key_value_store.docs.arn]
}

# --- CloudFront ---------------------------------------------------------------------

resource "aws_cloudfront_origin_access_control" "docs" {
  name                              = "${var.prefix}docs"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_response_headers_policy" "docs" {
  name = "${var.prefix}docs-headers"

  security_headers_config {
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = true
      override                   = true
    }
    content_type_options {
      override = true
    }
    frame_options {
      frame_option = "DENY"
      override     = true
    }
    referrer_policy {
      referrer_policy = "same-origin"
      override        = true
    }
    content_security_policy {
      content_security_policy = local.csp
      override                = true
    }
  }

  custom_headers_config {
    items {
      header   = "Permissions-Policy"
      value    = local.permissions_policy
      override = true
    }
    items {
      header   = "Cross-Origin-Opener-Policy"
      value    = local.headers_policy.cross_origin_opener_policy
      override = true
    }
    dynamic "items" {
      for_each = var.noindex ? [1] : []
      content {
        header   = "X-Robots-Tag"
        value    = "noindex, nofollow"
        override = true
      }
    }
  }
}

resource "aws_cloudfront_distribution" "this" {
  enabled             = true
  comment             = "${var.prefix}docs"
  default_root_object = "index.html"
  http_version        = "http2and3"
  is_ipv6_enabled     = true
  price_class         = "PriceClass_200"
  aliases             = local.has_cert ? [var.docs_domain] : []

  origin {
    origin_id                = "docs-bucket"
    domain_name              = aws_s3_bucket.docs.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.docs.id
  }

  # The only behaviour: every request, whatever its path, goes through the edge function.
  default_cache_behavior {
    target_origin_id           = "docs-bucket"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = local.caching_optimized
    response_headers_policy_id = aws_cloudfront_response_headers_policy.docs.id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.docs_pass.arn
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  dynamic "viewer_certificate" {
    for_each = local.has_cert ? [1] : []
    content {
      acm_certificate_arn      = var.certificate_arn
      ssl_support_method       = "sni-only"
      minimum_protocol_version = "TLSv1.2_2021"
    }
  }

  dynamic "viewer_certificate" {
    for_each = local.has_cert ? [] : [1]
    content {
      cloudfront_default_certificate = true
    }
  }
}

# Only this distribution may read the bucket, and only over TLS.
data "aws_iam_policy_document" "docs_bucket" {
  statement {
    sid       = "ReadFromThisDistributionOnly"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.docs.arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.this.arn]
    }
  }

  statement {
    sid       = "TlsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.docs.arn, "${aws_s3_bucket.docs.arn}/*"]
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

resource "aws_s3_bucket_policy" "docs" {
  bucket     = aws_s3_bucket.docs.id
  policy     = data.aws_iam_policy_document.docs_bucket.json
  depends_on = [aws_s3_bucket_public_access_block.docs]
}

# --- DNS (only when the zone is known) ------------------------------------------------

resource "aws_route53_record" "docs" {
  for_each = local.has_domain && var.zone_id != null ? toset(["A", "AAAA"]) : toset([])
  zone_id  = var.zone_id
  name     = var.docs_domain
  type     = each.value

  alias {
    name                   = aws_cloudfront_distribution.this.domain_name
    zone_id                = aws_cloudfront_distribution.this.hosted_zone_id
    evaluate_target_health = false
  }
}

# --- What the publish step needs (plain names, no secrets) -----------------------------

resource "aws_ssm_parameter" "bucket" {
  name  = "${var.parameter_prefix}/docs/bucket"
  type  = "String"
  value = aws_s3_bucket.docs.bucket
}

resource "aws_ssm_parameter" "distribution_id" {
  name  = "${var.parameter_prefix}/docs/distribution-id"
  type  = "String"
  value = aws_cloudfront_distribution.this.id
}

resource "aws_ssm_parameter" "key_value_store_arn" {
  name  = "${var.parameter_prefix}/docs/key-value-store-arn"
  type  = "String"
  value = aws_cloudfront_key_value_store.docs.arn
}

output "bucket" {
  value = aws_s3_bucket.docs.bucket
}

output "distribution_id" {
  value = aws_cloudfront_distribution.this.id
}

output "url" {
  description = "Where the docs answer: the docs domain, else the cloudfront.net name."
  value       = local.has_domain ? local.docs_origin : "https://${aws_cloudfront_distribution.this.domain_name}"
}

output "docs_origin" {
  description = "The origin the edge function and the app agree on; https://docs.invalid until the domain exists."
  value       = local.docs_origin
}

output "dns_record_types" {
  description = "Alias records written for the docs host (none without a zone)."
  value       = sort(keys(aws_route53_record.docs))
}
