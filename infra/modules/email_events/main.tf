# SES delivery status (Spec 4.5, #192): the stack's configuration set publishes Delivery, Bounce, Complaint,
# Reject, Delivery Delay and Subscription (unsubscribe, ADR-029) events to EventBridge, and a rule invokes the ops function with each (its job
# entry point, api/src/wedding_api/email_events.py). SES publishes only to the account's default event bus,
# which both environments share, so the rule matches its own configuration set's events only.
# Details: docs/developer/features/sending-account.md.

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

variable "configuration_set" {
  description = "The stack's SES configuration set (modules/email)."
  type        = string
}

variable "account_id" {
  type = string
}

variable "ops_function_arn" {
  type = string
}

variable "ops_function_name" {
  type = string
}

data "aws_region" "current" {}

resource "aws_sesv2_configuration_set_event_destination" "events" {
  configuration_set_name = var.configuration_set
  event_destination_name = "${var.prefix}ses-events"

  event_destination {
    enabled              = true
    matching_event_types = ["DELIVERY", "BOUNCE", "COMPLAINT", "REJECT", "DELIVERY_DELAY", "SUBSCRIPTION"]

    event_bridge_destination {
      event_bus_arn = "arn:aws:events:${data.aws_region.current.region}:${var.account_id}:event-bus/default"
    }
  }
}

resource "aws_cloudwatch_event_rule" "events" {
  name        = "${var.prefix}ses-events"
  description = "SES delivery status of ${var.configuration_set} to the ops function"
  event_pattern = jsonencode({
    source = ["aws.ses"]
    detail = { mail = { tags = { "ses:configuration-set" = [var.configuration_set] } } }
  })
}

resource "aws_cloudwatch_event_target" "ops" {
  rule = aws_cloudwatch_event_rule.events.name
  arn  = var.ops_function_arn
}

resource "aws_lambda_permission" "events" {
  statement_id  = "ses-events"
  action        = "lambda:InvokeFunction"
  function_name = var.ops_function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.events.arn
}
