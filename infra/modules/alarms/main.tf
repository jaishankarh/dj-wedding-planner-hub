# Error Alarms (Spec 0.2, #151; ADR-021): metric filters on the logging module's JSON lines,
# CloudWatch alarms, and the saved Logs Insights queries the alarm emails point to. The alarms
# publish to the Environment's one alerts topic (modules/alerts, Spec 0.3), passed in as
# var.alerts_topic_arn; its subscribers are the ALERT_EMAILS repository variable. Nothing here
# holds an email address or its own topic.
#
# The patterns are in filters.json, shared with api/tests/test_alarm_filters.py, which proves
# each one matches a line the logging module really writes and does not match an ordinary one.

variable "prefix" {
  description = "Name prefix, wedding-<environment>-."
  type        = string
}

variable "environment" {
  description = "staging or production."
  type        = string
}

variable "alerts_topic_arn" {
  description = "The Environment's alerts topic (modules/alerts): every alarm here publishes to it."
  type        = string
}

variable "api_log_group_name" {
  description = "The API function's log group: the lines the metric filters read (client error reports are written by the API too)."
  type        = string
}

variable "ops_log_group_name" {
  description = "The ops function's log group: searched by the saved queries, and read for failed email sends."
  type        = string
}

variable "function_names" {
  description = "Every app function, by a short key (api, ops, and any added later): each gets an errors alarm and a throttles alarm."
  type        = map(string)
}

locals {
  filters   = jsondecode(file("${path.module}/filters.json"))
  namespace = "Wedding/${var.environment}"

  query_names = {
    errors_by_route      = "${var.prefix}errors in the last hour by route"
    request_id           = "${var.prefix}one request ID across components"
    refused_permissions  = "${var.prefix}refused Permission checks"
    client_errors_screen = "${var.prefix}client errors by screen and Release"
  }

  open_hint = "Open CloudWatch, Logs Insights, Queries (Mumbai, ap-south-1) and run the saved query"

  # Alarms read from the logging module's lines, each with its threshold per five minutes.
  log_alarms = {
    api_errors = {
      name        = "api-error-lines"
      metric      = "ApiErrors"
      threshold   = 5
      description = "The API logged 5 or more error lines in 5 minutes. ${local.open_hint} \"${local.query_names.errors_by_route}\" (time range: 1 hour)."
    }
    email_send_failed = {
      name        = "email-send-failed"
      metric      = "EmailSendFailed"
      threshold   = 1
      description = "An email failed to send (sign-in codes, invitations or updates may not have left). ${local.open_hint} \"${local.query_names.request_id}\" after filtering on the event, or the RUNBOOK section Failed email sends."
    }
    client_errors = {
      name        = "client-errors"
      metric      = "ClientErrors"
      threshold   = 10
      description = "Browsers reported 10 or more client errors in 5 minutes. ${local.open_hint} \"${local.query_names.client_errors_screen}\" (time range: 1 hour)."
    }
  }

  lambda_alarms = merge([
    for key, function_name in var.function_names : {
      "${key}-lambda-errors" = {
        function_name = function_name
        metric        = "Errors"
        what          = "failed invocations"
      }
      "${key}-lambda-throttles" = {
        function_name = function_name
        metric        = "Throttles"
        what          = "throttled invocations (visitors the function could not serve)"
      }
    }
  ]...)
}

# --- Metric filters on the functions' JSON lines ------------------------------------

resource "aws_cloudwatch_log_metric_filter" "api_errors" {
  name           = "${var.prefix}api-errors"
  log_group_name = var.api_log_group_name
  pattern        = local.filters.api_errors

  metric_transformation {
    namespace = local.namespace
    name      = local.log_alarms.api_errors.metric
    value     = "1"
  }
}

resource "aws_cloudwatch_log_metric_filter" "email_send_failed" {
  name           = "${var.prefix}email-send-failed"
  log_group_name = var.api_log_group_name
  pattern        = local.filters.email_send_failed

  metric_transformation {
    namespace = local.namespace
    name      = local.log_alarms.email_send_failed.metric
    value     = "1"
  }
}

# The ops function sends too (the queue worker) and records SES Rejects (#192): same metric.
resource "aws_cloudwatch_log_metric_filter" "email_send_failed_ops" {
  name           = "${var.prefix}email-send-failed-ops"
  log_group_name = var.ops_log_group_name
  pattern        = local.filters.email_send_failed

  metric_transformation {
    namespace = local.namespace
    name      = local.log_alarms.email_send_failed.metric
    value     = "1"
  }
}

resource "aws_cloudwatch_log_metric_filter" "client_errors" {
  name           = "${var.prefix}client-errors"
  log_group_name = var.api_log_group_name
  pattern        = local.filters.client_errors

  metric_transformation {
    namespace = local.namespace
    name      = local.log_alarms.client_errors.metric
    value     = "1"
  }
}

# --- Alarms --------------------------------------------------------------------------

resource "aws_cloudwatch_metric_alarm" "log" {
  for_each = local.log_alarms

  alarm_name          = "${var.prefix}${each.value.name}"
  alarm_description   = each.value.description
  namespace           = local.namespace
  metric_name         = each.value.metric
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = each.value.threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alerts_topic_arn]

  depends_on = [
    aws_cloudwatch_log_metric_filter.api_errors,
    aws_cloudwatch_log_metric_filter.email_send_failed,
    aws_cloudwatch_log_metric_filter.email_send_failed_ops,
    aws_cloudwatch_log_metric_filter.client_errors,
  ]
}

resource "aws_cloudwatch_metric_alarm" "lambda" {
  for_each = local.lambda_alarms

  alarm_name          = "${var.prefix}${each.key}"
  alarm_description   = "${each.value.function_name}: 1 or more ${each.value.what} in 5 minutes. ${local.open_hint} \"${local.query_names.errors_by_route}\" (time range: 1 hour) and the function's log group."
  namespace           = "AWS/Lambda"
  metric_name         = each.value.metric
  dimensions          = { FunctionName = each.value.function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alerts_topic_arn]
}

# --- Saved Logs Insights queries (the RUNBOOK's steps use these names) ---------------

resource "aws_cloudwatch_query_definition" "errors_by_route" {
  name            = local.query_names.errors_by_route
  log_group_names = [var.api_log_group_name, var.ops_log_group_name]
  query_string    = <<-EOT
    fields @timestamp
    | filter event = "request" and status >= 500
    | stats count(*) as errors by route, status
    | sort errors desc
  EOT
}

resource "aws_cloudwatch_query_definition" "request_id" {
  name            = local.query_names.request_id
  log_group_names = [var.api_log_group_name, var.ops_log_group_name]
  query_string    = <<-EOT
    fields @timestamp, component, level, event, route, status
    | filter request_id like /^REQUEST-ID-OR-REFERENCE/
    | sort @timestamp asc
    | limit 200
  EOT
}

resource "aws_cloudwatch_query_definition" "refused_permissions" {
  name            = local.query_names.refused_permissions
  log_group_names = [var.api_log_group_name]
  query_string    = <<-EOT
    fields @timestamp
    | filter event = "permission refused"
    | stats count(*) as refusals by permission, route
    | sort refusals desc
  EOT
}

resource "aws_cloudwatch_query_definition" "client_errors_screen" {
  name            = local.query_names.client_errors_screen
  log_group_names = [var.api_log_group_name]
  query_string    = <<-EOT
    fields @timestamp
    | filter event = "client error"
    | stats count(*) as errors by screen, release
    | sort errors desc
  EOT
}

output "query_names" {
  description = "The saved Logs Insights queries."
  value       = local.query_names
}
