# SSM Parameter Store names under /wedding/<environment>/ (ADR-020). Values that are
# not secret come from the stack. SecureStrings are never created here, so no secret
# reaches code or state: the builder enters them by hand (#68).
#
# The API reads every parameter directly under /wedding/<environment>/ at cold start
# (api/src/wedding_api/settings.py: the last path segment names the setting). The ops
# function reads only /wedding/<environment>/ops/, so the migrator credential is never
# readable by the API function.

variable "environment" {
  type = string
}

variable "private_bucket" {
  type = string
}

variable "public_bucket" {
  type = string
}

variable "email_from_domain" {
  description = "Domain mail is sent from; null until the wedding domain exists."
  type        = string
  default     = null
}

locals {
  prefix = "/wedding/${var.environment}"
}

resource "aws_ssm_parameter" "private_bucket" {
  name  = "${local.prefix}/private-bucket"
  type  = "String"
  value = var.private_bucket
}

resource "aws_ssm_parameter" "public_bucket" {
  name  = "${local.prefix}/public-bucket"
  type  = "String"
  value = var.public_bucket
}

resource "aws_ssm_parameter" "email_from_domain" {
  count = var.email_from_domain == null ? 0 : 1
  name  = "${local.prefix}/email-from-domain"
  type  = "String"
  value = var.email_from_domain
}

output "api_path" {
  description = "Path the API function reads (non-recursive)."
  value       = local.prefix
}

output "ops_path" {
  description = "Path the ops function reads (non-recursive)."
  value       = "${local.prefix}/ops"
}

output "entered_by_hand" {
  description = "SecureStrings the builder enters in SSM (#68); never in code or state."
  value = {
    app_url      = "${local.prefix}/database-url"
    migrator_url = "${local.prefix}/ops/migrator-database-url"
  }
}
