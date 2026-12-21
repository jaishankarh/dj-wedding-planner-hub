# The Email Queue worker's schedule (Spec 4.5, #189): every 5 minutes EventBridge Scheduler invokes the ops
# function with {"command": "send-queue"} (a job entry point on the ops function's image, api/src/wedding_api/
# ops.py), in the stack's schedule group. The scheduler role is granted invoke on this one function only.
# Details: docs/developer/features/sending-account.md.

variable "prefix" {
  type = string
}

variable "ops_function_arn" {
  description = "The ops function the worker runs on."
  type        = string
}

variable "schedule_group" {
  description = "The stack's EventBridge Scheduler group."
  type        = string
}

variable "scheduler_role_name" {
  description = "The stack's scheduler role; it is granted invoke on the ops function only."
  type        = string
}

variable "scheduler_role_arn" {
  type = string
}

variable "schedule_expression" {
  type    = string
  default = "rate(5 minutes)"
}

data "aws_iam_policy_document" "scheduler_invoke" {
  statement {
    sid       = "InvokeTheOpsFunction"
    actions   = ["lambda:InvokeFunction"]
    resources = [var.ops_function_arn]
  }
}

resource "aws_iam_role_policy" "scheduler_invoke" {
  name   = "invoke-email-queue"
  role   = var.scheduler_role_name
  policy = data.aws_iam_policy_document.scheduler_invoke.json
}

resource "aws_scheduler_schedule" "email_queue" {
  name                = "${var.prefix}email-queue"
  group_name          = var.schedule_group
  schedule_expression = var.schedule_expression

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = var.ops_function_arn
    role_arn = var.scheduler_role_arn
    input    = jsonencode({ command = "send-queue" })

    retry_policy {
      maximum_retry_attempts = 1
    }
  }
}
