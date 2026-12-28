# Receiving on the wedding domain, this environment's part (Spec 5.3, #289): SES's permission to
# invoke the ops function (the `triage-inbound` job), and the names of the bucket the mail is in.
#
# Nothing here holds mail, on purpose. A deploy applies the target commit's infra/, so rolling back
# to a Release from before receiving destroys whatever this module makes: it can't destroy stored
# mail or its key, because they are the bootstrap's (infra/bootstrap/inbound.tf), as are the
# account's one active receipt rule set, this environment's rule in it and the MX record. The
# bootstrap finds this stack by the parameter /wedding/<env>/inbound-mail/bucket
# (modules/parameters) and builds the same names. Everything is in Mumbai.
# Details: docs/developer/features/triage-inbox.md.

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

variable "ops_function_name" {
  type = string
}

data "aws_region" "current" {}

locals {
  bucket_name = "${var.prefix}inbound-mail-${var.account_id}"
  # The bootstrap's rule for this environment (infra/bootstrap/inbound.tf).
  rule_arn = "arn:aws:ses:${data.aws_region.current.region}:${var.account_id}:receipt-rule-set/wedding-inbound:receipt-rule/${var.prefix}inbound"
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
  value = local.bucket_name
}

output "bucket_arn" {
  value = "arn:aws:s3:::${local.bucket_name}"
}
