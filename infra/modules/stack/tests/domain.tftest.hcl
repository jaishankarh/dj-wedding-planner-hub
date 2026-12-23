# The wedding domain through one stack (#225), run by OpenTofu with mock providers: no AWS,
# nothing applied anywhere. Run: tofu -chdir=infra/modules/stack init && tofu -chdir=infra/modules/stack test
# (infra/check.sh does both).

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_data "aws_region" {
    defaults = { region = "ap-south-1" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{}" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:ap-south-1:111122223333:mock" }
  }
  mock_resource "aws_cloudwatch_event_rule" {
    defaults = { arn = "arn:aws:events:ap-south-1:111122223333:rule/mock" }
  }
  mock_resource "aws_cloudfront_function" {
    defaults = { arn = "arn:aws:cloudfront::111122223333:function/mock" }
  }
  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:ap-south-1:111122223333:function:mock" }
  }
  mock_resource "aws_cloudfront_key_value_store" {
    defaults = { arn = "arn:aws:cloudfront::111122223333:key-value-store/mock" }
  }
  mock_resource "aws_scheduler_schedule_group" {
    defaults = { arn = "arn:aws:scheduler:ap-south-1:111122223333:schedule-group/mock" }
  }
  mock_resource "aws_sesv2_configuration_set" {
    defaults = { arn = "arn:aws:ses:ap-south-1:111122223333:configuration-set/mock" }
  }
  mock_resource "aws_kms_key" {
    defaults = { arn = "arn:aws:kms:ap-south-1:111122223333:key/mock" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::mock" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/mock" }
  }
  mock_resource "aws_cloudfront_distribution" {
    defaults = { arn = "arn:aws:cloudfront::111122223333:distribution/EMOCK", domain_name = "d111111abcdef8.cloudfront.net", hosted_zone_id = "Z2FDTNDATAQYW2" }
  }
}

mock_provider "aws" {
  alias = "us_east_1"
  mock_resource "aws_acm_certificate" {
    defaults = {
      arn = "arn:aws:acm:us-east-1:111122223333:certificate/mock"
      domain_validation_options = [
        { domain_name = "staging.thedjwedding.com", resource_record_name = "_a.staging.thedjwedding.com.", resource_record_type = "CNAME", resource_record_value = "_a.acm-validations.aws." },
        { domain_name = "docs.staging.thedjwedding.com", resource_record_name = "_b.docs.staging.thedjwedding.com.", resource_record_type = "CNAME", resource_record_value = "_b.acm-validations.aws." },
      ]
    }
  }
}

variables {
  environment                 = "staging"
  noindex                     = true
  ecr_keep_images             = 10
  backup_schedule             = "rate(1 hour)"
  backup_retention_days       = 7
  backup_lock_days            = 1
  backup_reserved_concurrency = null
}

# The workflows pass "" when WEDDING_DOMAIN and WEDDING_ZONE_ID are unset: today's stack.
run "no_domain" {
  variables {
    domain  = ""
    zone_id = ""
  }

  assert {
    condition     = length(module.certificate) == 0
    error_message = "no certificate without a domain"
  }
  assert {
    condition     = length(module.cdn.aliases) == 0 && length(module.cdn.dns_record_types) == 0
    error_message = "the app answers on its cloudfront.net name only"
  }
  assert {
    condition     = length(module.docs.dns_record_types) == 0 && module.docs.docs_origin == "https://docs.invalid"
    error_message = "the docs keep the placeholder origin and no DNS"
  }
  assert {
    condition     = output.url == "https://d111111abcdef8.cloudfront.net" && output.url == output.cloudfront_url
    error_message = "url stays the cloudfront.net address"
  }
  assert {
    condition     = length(output.certificate_validation_records) == 0
    error_message = "nothing to validate"
  }
}

run "no_domain_null" {
  variables {
    domain  = null
    zone_id = null
  }

  assert {
    condition     = length(module.certificate) == 0 && length(module.cdn.aliases) == 0
    error_message = "null is the same as empty"
  }
}

# A domain but no zone: certificate and aliases, every DNS record left to be added by hand.
run "domain_without_zone" {
  variables {
    domain  = " TheDJWedding.com "
    zone_id = ""
  }

  assert {
    condition     = length(module.certificate) == 1
    error_message = "one certificate"
  }
  assert {
    condition     = join(",", module.cdn.aliases) == "staging.thedjwedding.com"
    error_message = "staging answers on staging.<domain>"
  }
  assert {
    condition     = length(module.cdn.dns_record_types) == 0 && length(module.docs.dns_record_types) == 0 && module.certificate[0].validation_record_count == 0
    error_message = "no zone, no records"
  }
  assert {
    condition     = length(output.certificate_validation_records) == 2
    error_message = "the validation records are printed so they can be added by hand"
  }
  assert {
    condition     = output.url == "https://staging.thedjwedding.com"
    error_message = "url is the staging host"
  }
}

run "staging_with_zone" {
  variables {
    domain  = "thedjwedding.com"
    zone_id = "Z0123456789ABC"
  }

  assert {
    condition     = join(",", module.cdn.dns_record_types) == "A,AAAA" && join(",", module.docs.dns_record_types) == "A,AAAA"
    error_message = "A and AAAA aliases for the app and docs hosts"
  }
  assert {
    condition     = module.certificate[0].validation_record_count == 2
    error_message = "one validation record per host"
  }
  assert {
    condition     = module.docs.docs_origin == "https://docs.staging.thedjwedding.com"
    error_message = "staging's docs host"
  }
  assert {
    condition     = module.parameters.cookie_domain == "staging.thedjwedding.com"
    error_message = "staging's Docs Pass cookie never reaches production's host"
  }
  assert {
    condition     = module.parameters.email_from_domain == "thedjwedding.com"
    error_message = "mail goes from the domain"
  }
}

run "production_with_zone" {
  variables {
    environment = "production"
    noindex     = false
    domain      = "thedjwedding.com"
    zone_id     = "Z0123456789ABC"
  }

  assert {
    condition     = join(",", module.cdn.aliases) == "thedjwedding.com" && output.url == "https://thedjwedding.com"
    error_message = "production is the apex"
  }
  assert {
    condition     = module.docs.docs_origin == "https://docs.thedjwedding.com"
    error_message = "production's docs host"
  }
  assert {
    condition     = module.parameters.cookie_domain == "thedjwedding.com"
    error_message = "production's cookie domain is the apex"
  }
}
