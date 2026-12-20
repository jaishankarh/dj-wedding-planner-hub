# CloudFront (ADR-026 hosts the docs later): the web app from the public bucket by
# default, and /api/* to the API function's Function URL through origin access
# control, never cached. One address serves both, so there is no cross-origin setup.
# HSTS, the strict Content Security Policy, Permissions-Policy and Cross-Origin-Opener-Policy
# everywhere (security/headers.json, #152); X-Robots-Tag noindex on staging.
# A viewer-request function gives the web app its single-page-app fallback (#101).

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

locals {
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

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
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
