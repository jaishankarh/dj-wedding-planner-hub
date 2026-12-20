# EventBridge Scheduler: the schedule group and execution role per environment, so
# later slices only add schedules and job functions (Spec 0.1, story 60).

variable "prefix" {
  type = string
}

variable "permissions_boundary_arn" {
  type = string
}

data "aws_iam_policy_document" "trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_scheduler_schedule_group" "this" {
  name = "${var.prefix}schedules"
}

# No permissions here: a module that adds a schedule adds the one invoke it needs
# (modules/backup: invoke-backup; modules/app: invoke-api, for the Hot Periods' warm pings).
resource "aws_iam_role" "scheduler" {
  name                 = "${var.prefix}scheduler"
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  permissions_boundary = var.permissions_boundary_arn
}

output "schedule_group" {
  value = aws_scheduler_schedule_group.this.name
}

output "role_arn" {
  value = aws_iam_role.scheduler.arn
}

output "role_name" {
  value = aws_iam_role.scheduler.name
}
