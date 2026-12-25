# Receiving email on the wedding domain (Spec 5.3, #289). SES allows ONE active receipt rule set per
# region per account, and staging and production share this account: the set, both environments'
# rules and their MX records live here, so no stack's apply can switch off the other's receiving, and
# no deploy role can change any of it (guards.tf, BootstrapOnly).
#
# Each environment has its own addresses (production @<domain>, staging @staging.<domain>), so real
# replies can never reach staging. A rule needs that stack's bucket and Lambda permission
# (modules/inbound_mail), so it is made only once the stack has been deployed: the stack writes
# /wedding/<env>/inbound-mail/bucket. Re-apply this root after an environment's first deploy with it.
# `codes@` has no rule: SES refuses mail to it.

locals {
  inbound_hosts = { production = var.domain, staging = "staging.${var.domain}" }
  inbound = {
    for environment, host in local.inbound_hosts : environment => host
    if length(data.aws_ssm_parameters_by_path.inbound[environment].names) > 0
  }
}

# Only the bucket's name is under this path: nothing secret reaches this state.
data "aws_ssm_parameters_by_path" "inbound" {
  for_each        = toset(["production", "staging"])
  path            = "/wedding/${each.key}/inbound-mail"
  with_decryption = false
}

resource "aws_ses_receipt_rule_set" "wedding" {
  rule_set_name = "wedding-inbound"
}

resource "aws_ses_active_receipt_rule_set" "wedding" {
  rule_set_name = aws_ses_receipt_rule_set.wedding.rule_set_name
}

resource "aws_ses_receipt_rule" "inbound" {
  for_each      = local.inbound
  name          = "wedding-${each.key}-inbound"
  rule_set_name = aws_ses_receipt_rule_set.wedding.rule_set_name
  recipients    = [for box in ["rsvp", "invites", "updates"] : "${box}@${each.value}"]
  enabled       = true
  scan_enabled  = true # spam and virus verdicts

  # The raw message first, then the ops function, which reads it.
  s3_action {
    bucket_name       = "wedding-${each.key}-inbound-mail-${local.account_id}"
    object_key_prefix = "inbound-mail/"
    position          = 1
  }

  lambda_action {
    function_arn    = "arn:aws:lambda:${local.region}:${local.account_id}:function:wedding-${each.key}-ops"
    invocation_type = "Event"
    position        = 2
  }
}

resource "aws_route53_record" "inbound_mx" {
  for_each = local.inbound
  zone_id  = aws_route53_zone.wedding.zone_id
  name     = each.value
  type     = "MX"
  ttl      = 1800
  records  = ["10 inbound-smtp.${local.region}.amazonaws.com"]

  depends_on = [aws_ses_receipt_rule.inbound]
}
