# CloudFront (ADR-026 hosts the docs later): the web app from the public bucket by
# default, and /api/* to the API function's Function URL through origin access
# control, never cached. One address serves both, so there is no cross-origin setup.
# HSTS, the strict Content Security Policy, Permissions-Policy and Cross-Origin-Opener-Policy
# everywhere (security/headers.json, #152); X-Robots-Tag noindex on staging.
# A viewer-request function gives the web app its single-page-app fallback (#101).
# With a host (the wedding domain, #225) the distribution answers on it with the stack's
# us-east-1 certificate, and with a zone too its A/AAAA alias records are written.
# Ceremony Assets (/ceremony-assets/*, Spec 3.2) come from the same public
# bucket at permanent addresses: cached at most an hour (a deleted file stops within
# the hour, with no invalidation from the app), never indexed, and sandboxed so
# nothing in a file can run as the app.

variable "prefix" {
  type = string
}

variable "public_bucket" {
  type = string
}

variable "public_bucket_arn" {
  type = string
}

variable "public_bucket_regional_domain_name" {
  type = string
}

variable "api_function_name" {
  type = string
}

variable "api_function_url" {
  type = string
}

variable "noindex" {
  description = "Add X-Robots-Tag: noindex, nofollow (staging)."
  type        = bool
}

variable "host" {
  description = "The app's host name (<domain>, staging.<domain>); null answers on the cloudfront.net name only."
  type        = string
  default     = null
}

variable "certificate_arn" {
  description = "Issued ACM certificate (us-east-1) covering host; set whenever host is."
  type        = string
  default     = null
}

variable "zone_id" {
  description = "Route 53 zone for host's alias records; null leaves them to be added by hand."
  type        = string
  default     = null
}

locals {
  # The certificate is made in the same apply, so its ARN is unknown at plan: only the
  # host decides (the stack passes a certificate whenever it passes a host).
  has_host = var.host != null

  api_origin_domain = trimsuffix(trimprefix(var.api_function_url, "https://"), "/")

  # The one browser security policy (Spec 0.2, #152): security/headers.json, also read by the web
  # app's dev and preview servers and by the tests, so a screen that breaks under it fails a test first.
  headers_policy     = jsondecode(file("${path.module}/../../../security/headers.json"))
  csp                = join("; ", [for name, sources in local.headers_policy.app.csp : join(" ", concat([name], sources))])
  permissions_policy = join(", ", [for feature in local.headers_policy.permissions_policy_denied : "${feature}=()"])

  # AWS managed policies (ids are fixed by AWS).
  caching_optimized                 = "658327ea-f89d-4fab-a63d-7e88639e58f6"
  caching_disabled                  = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
  origin_request_all_viewer_no_host = "b689b0a8-53d0-40ab-baf2-68738e2966ac"
}

resource "aws_cloudfront_origin_access_control" "public_bucket" {
  name                              = "${var.prefix}web"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_origin_access_control" "api" {
  name                              = "${var.prefix}api"
  origin_access_control_origin_type = "lambda"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_response_headers_policy" "this" {
  name = "${var.prefix}headers"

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

# Ceremony Assets: at most an hour in any cache, so the Super Admin's Delete file
# takes effect within the hour. Nothing varies by query string, cookie or header.
resource "aws_cloudfront_cache_policy" "assets" {
  name        = "${var.prefix}ceremony-assets"
  comment     = "Ceremony Assets: cached at most one hour"
  min_ttl     = 0
  default_ttl = 3600
  max_ttl     = 3600

  parameters_in_cache_key_and_forwarded_to_origin {
    enable_accept_encoding_brotli = true
    enable_accept_encoding_gzip   = true

    cookies_config {
      cookie_behavior = "none"
    }
    headers_config {
      header_behavior = "none"
    }
    query_strings_config {
      query_string_behavior = "none"
    }
  }
}

# The app's security headers, plus noindex (always, not only on staging) and a
# sandbox CSP: an asset opened in the browser can't run script as the wedding domain.
resource "aws_cloudfront_response_headers_policy" "assets" {
  name = "${var.prefix}ceremony-assets"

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
      content_security_policy = "sandbox"
      override                = true
    }
  }

  custom_headers_config {
    items {
      header   = "X-Robots-Tag"
      value    = "noindex"
      override = true
    }
  }
}

# The single-page-app fallback (#101): a screen's path (/people, a refresh on
# /sign-in) is fetched as /index.html; files and /api keep their path and real status.
# Tested offline: node --test infra/modules/cdn/edge/app-routes.test.mjs
resource "aws_cloudfront_function" "app_routes" {
  name    = "${var.prefix}app-routes"
  runtime = "cloudfront-js-2.0"
  comment = "Serves the app shell for the web app's screens"
  publish = true
  code    = file("${path.module}/edge/app-routes.js")
}

resource "aws_cloudfront_distribution" "this" {
  enabled             = true
  comment             = "${var.prefix}web and api"
  default_root_object = "index.html"
  http_version        = "http2and3"
  is_ipv6_enabled     = true
  price_class         = "PriceClass_200"
  aliases             = local.has_host ? [var.host] : []

  origin {
    origin_id                = "public-bucket"
    domain_name              = var.public_bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.public_bucket.id
  }

  origin {
    origin_id                = "api"
    domain_name              = local.api_origin_domain
    origin_access_control_id = aws_cloudfront_origin_access_control.api.id

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
    }
  }

  default_cache_behavior {
    target_origin_id           = "public-bucket"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = local.caching_optimized
    response_headers_policy_id = aws_cloudfront_response_headers_policy.this.id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.app_routes.arn
    }
  }

  ordered_cache_behavior {
    path_pattern               = "/api/*"
    target_origin_id           = "api"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = local.caching_disabled
    origin_request_policy_id   = local.origin_request_all_viewer_no_host
    response_headers_policy_id = aws_cloudfront_response_headers_policy.this.id
  }

  # The service worker (Spec 8.2, #259): never cached here, so every phone's update check
  # sees the latest deploy; publish-web also stores it with Cache-Control: no-cache.
  ordered_cache_behavior {
    path_pattern               = "/sw.js"
    target_origin_id           = "public-bucket"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = local.caching_disabled
    response_headers_policy_id = aws_cloudfront_response_headers_policy.this.id
  }

  # Ceremony Assets: no single-page-app fallback (a deleted asset answers 403, never a screen).
  ordered_cache_behavior {
    path_pattern               = "/ceremony-assets/*"
    target_origin_id           = "public-bucket"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = aws_cloudfront_cache_policy.assets.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.assets.id
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  dynamic "viewer_certificate" {
    for_each = local.has_host ? [1] : []
    content {
      acm_certificate_arn      = var.certificate_arn
      ssl_support_method       = "sni-only"
      minimum_protocol_version = "TLSv1.2_2021"
    }
  }

  dynamic "viewer_certificate" {
    for_each = local.has_host ? [] : [1]
    content {
      cloudfront_default_certificate = true
    }
  }
}

# --- DNS (only when the zone is known) ------------------------------------------------

resource "aws_route53_record" "app" {
  for_each = local.has_host && var.zone_id != null ? toset(["A", "AAAA"]) : toset([])
  zone_id  = var.zone_id
  name     = var.host
  type     = each.value

  alias {
    name                   = aws_cloudfront_distribution.this.domain_name
    zone_id                = aws_cloudfront_distribution.this.hosted_zone_id
    evaluate_target_health = false
  }
}

# Only this distribution may read the public bucket.
data "aws_iam_policy_document" "public_bucket" {
  statement {
    sid       = "ReadFromThisDistributionOnly"
    actions   = ["s3:GetObject"]
    resources = ["${var.public_bucket_arn}/*"]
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
    resources = [var.public_bucket_arn, "${var.public_bucket_arn}/*"]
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

resource "aws_s3_bucket_policy" "public" {
  bucket = var.public_bucket
  policy = data.aws_iam_policy_document.public_bucket.json
}

# Only this distribution may call the API's Function URL.
resource "aws_lambda_permission" "invoke_url" {
  statement_id           = "AllowCloudFrontInvokeUrl"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = var.api_function_name
  principal              = "cloudfront.amazonaws.com"
  source_arn             = aws_cloudfront_distribution.this.arn
  function_url_auth_type = "AWS_IAM"
}

resource "aws_lambda_permission" "invoke" {
  statement_id  = "AllowCloudFrontInvoke"
  action        = "lambda:InvokeFunction"
  function_name = var.api_function_name
  principal     = "cloudfront.amazonaws.com"
  source_arn    = aws_cloudfront_distribution.this.arn
}

output "distribution_id" {
  value = aws_cloudfront_distribution.this.id
}

output "domain_name" {
  value = aws_cloudfront_distribution.this.domain_name
}

output "aliases" {
  description = "Host names the distribution answers on besides its cloudfront.net name."
  value       = aws_cloudfront_distribution.this.aliases == null ? [] : tolist(aws_cloudfront_distribution.this.aliases)
}

output "dns_record_types" {
  description = "Alias records written for the host (none without a zone)."
  value       = sort(keys(aws_route53_record.app))
}
