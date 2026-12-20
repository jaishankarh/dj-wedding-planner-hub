# The wedding domain as an SES identity in Mumbai (#225, ADR-011, ADR-029), shared by both
# stacks: mail goes from <stream>@<domain> (the stacks' email-from-domain parameter). Easy
# DKIM, a custom MAIL FROM (mail.<domain>) so SPF aligns, and DMARC at p=none to start.
# A new account's SES is in the sandbox: request production access (RUNBOOK).

resource "aws_sesv2_email_identity" "wedding" {
  email_identity = var.domain

  dkim_signing_attributes {
    next_signing_key_length = "RSA_2048_BIT"
  }
}

resource "aws_route53_record" "dkim" {
  count   = 3
  zone_id = aws_route53_zone.wedding.zone_id
  name    = "${aws_sesv2_email_identity.wedding.dkim_signing_attributes[0].tokens[count.index]}._domainkey.${var.domain}"
  type    = "CNAME"
  ttl     = 1800
  records = ["${aws_sesv2_email_identity.wedding.dkim_signing_attributes[0].tokens[count.index]}.dkim.amazonses.com"]
}

resource "aws_sesv2_email_identity_mail_from_attributes" "wedding" {
  email_identity         = aws_sesv2_email_identity.wedding.email_identity
  mail_from_domain       = "mail.${var.domain}"
  behavior_on_mx_failure = "USE_DEFAULT_VALUE"
}

resource "aws_route53_record" "mail_from_mx" {
  zone_id = aws_route53_zone.wedding.zone_id
  name    = "mail.${var.domain}"
  type    = "MX"
  ttl     = 1800
  records = ["10 feedback-smtp.${local.region}.amazonses.com"]
}

resource "aws_route53_record" "mail_from_spf" {
  zone_id = aws_route53_zone.wedding.zone_id
  name    = "mail.${var.domain}"
  type    = "TXT"
  ttl     = 1800
  records = ["v=spf1 include:amazonses.com ~all"]
}

locals {
  # p=none: watch the reports first; tighten to quarantine once mail is known to align.
  dmarc = trimspace(var.dmarc_report_email) == "" ? "v=DMARC1; p=none" : "v=DMARC1; p=none; rua=mailto:${trimspace(var.dmarc_report_email)}"
}

resource "aws_route53_record" "dmarc" {
  zone_id = aws_route53_zone.wedding.zone_id
  name    = "_dmarc.${var.domain}"
  type    = "TXT"
  ttl     = 1800
  records = [local.dmarc]
}
