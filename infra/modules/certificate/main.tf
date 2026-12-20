# One ACM certificate for a stack's CloudFront distributions (#225): the site host and its
# docs host. CloudFront takes certificates from us-east-1 only, so the stack passes this
# module its us-east-1 provider; nothing else in the stacks leaves Mumbai (ADR-012).
# DNS-validated: with a zone the validation records are written there and the apply waits
# for the certificate to be issued; without one, add `validation_records` by hand while
# the apply waits (troubleshooting: certificate stuck in Pending validation).

terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

variable "domain_name" {
  description = "The certificate's main name: the site host (<domain> or staging.<domain>)."
  type        = string
}

variable "alternative_names" {
  description = "Further names it covers: the docs host."
  type        = list(string)
  default     = []
}

variable "zone_id" {
  description = "Route 53 zone for the validation records; null leaves them to be added by hand."
  type        = string
  default     = null
}

resource "aws_acm_certificate" "this" {
  domain_name               = var.domain_name
  subject_alternative_names = var.alternative_names
  validation_method         = "DNS"

  options {
    certificate_transparency_logging_preference = "ENABLED"
  }

  # A new certificate (a host renamed) is attached before the old one goes.
  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_route53_record" "validation" {
  for_each = var.zone_id == null ? {} : {
    for option in aws_acm_certificate.this.domain_validation_options : option.domain_name => option
  }
  zone_id         = var.zone_id
  name            = each.value.resource_record_name
  type            = each.value.resource_record_type
  ttl             = 300
  records         = [each.value.resource_record_value]
  allow_overwrite = true
}

resource "aws_acm_certificate_validation" "this" {
  certificate_arn         = aws_acm_certificate.this.arn
  validation_record_fqdns = var.zone_id == null ? null : [for record in aws_route53_record.validation : record.fqdn]

  timeouts {
    create = "45m"
  }
}

output "arn" {
  description = "The certificate, once issued (the apply waits for it)."
  value       = aws_acm_certificate_validation.this.certificate_arn
}

output "validation_records" {
  description = "The CNAME records ACM checks; written to the zone when there is one, else added by hand."
  value = [for option in aws_acm_certificate.this.domain_validation_options : {
    name  = option.resource_record_name
    type  = option.resource_record_type
    value = option.resource_record_value
  }]
}

output "validation_record_count" {
  description = "How many validation records this module wrote (0 without a zone)."
  value       = length(aws_route53_record.validation)
}
