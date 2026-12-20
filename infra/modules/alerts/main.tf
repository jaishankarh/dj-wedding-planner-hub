# The stack's alerts topic (Spec 0.3, ADR-021): one SNS topic per environment that emails
# the builder and every Tech Deputy. The backup alarms publish here first; Spec 0.2's API
# error and SES alarms reuse it without new subscriptions.
#
# The addresses come from the ALERT_EMAILS repository variable through the deploy
# workflows (TF_VAR_alert_emails), never the repository; they land only in the encrypted
# state. Each address confirms its subscription from the email AWS sends it.

variable "prefix" {
  type = string
}

variable "emails" {
  description = "Addresses to email; empty leaves the topic with no subscribers."
  type        = list(string)
  default     = []
}

resource "aws_sns_topic" "this" {
  name = "${var.prefix}alerts"
}

resource "aws_sns_topic_subscription" "email" {
  for_each  = toset(var.emails)
  topic_arn = aws_sns_topic.this.arn
  protocol  = "email"
  endpoint  = each.value
}

output "topic_arn" {
  value = aws_sns_topic.this.arn
}

output "topic_name" {
  value = aws_sns_topic.this.name
}

output "subscribers" {
  description = "How many addresses are subscribed (0 means nobody is told of an alarm)."
  value       = length(var.emails)
}
