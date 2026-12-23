# Unsubscribe and suppression are SES's own (ADR-029, 2026-12-23). Both are settings of the whole
# account, which staging and production share, so they live here and no deploy can change them
# (guards.tf).

# An address that hard bounces or complains is put on SES's account suppression list; SES then
# accepts but never delivers further mail to it, from either environment.
resource "aws_sesv2_account_suppression_attributes" "this" {
  suppressed_reasons = ["BOUNCE", "COMPLAINT"]
}

# SES allows an account one contact list, so each environment has its own topic on it: what a
# person stops on staging's test mail doesn't stop production's invitations. The names are shown
# to people on SES's unsubscribe page, which lists both topics.
locals {
  ses_contact_list = "wedding"
  ses_topics       = { production = "invitations", staging = "staging-test" }

  # Each environment's API and ops functions read the list and topic from their own SSM paths.
  # Until this root is applied there are no parameters, and mail goes without list management.
  ses_list_parameters = merge([
    for environment, topic in local.ses_topics : merge([
      for path in ["/wedding/${environment}", "/wedding/${environment}/ops"] : {
        "${path}/ses-contact-list"  = local.ses_contact_list
        "${path}/ses-contact-topic" = topic
      }
    ]...)
  ]...)
}

resource "aws_sesv2_contact_list" "wedding" {
  contact_list_name = local.ses_contact_list
  description       = "Who stopped the wedding's invitation emails"

  topic {
    topic_name                  = local.ses_topics.production
    display_name                = "Wedding invitations"
    default_subscription_status = "OPT_IN"
  }

  topic {
    topic_name                  = local.ses_topics.staging
    display_name                = "Test emails (not sent to guests)"
    default_subscription_status = "OPT_IN"
  }

  # Deleting the list forgets everyone who unsubscribed.
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_ssm_parameter" "ses_list" {
  for_each = local.ses_list_parameters
  name     = each.key
  type     = "String"
  value    = each.value
}
