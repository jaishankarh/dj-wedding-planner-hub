# The wedding domain's DNS (#225). The domain is registered at GoDaddy; its nameservers
# there point at this zone (output `nameservers`, RUNBOOK "Move the domain's DNS to
# Route 53"). Account-wide, so it lives here and not in a stack: staging and production
# add their own host and certificate records to it, and the deploy roles may change
# nothing else (guards.tf, DeployDnsRecords*).

resource "aws_route53_zone" "wedding" {
  name    = var.domain
  comment = "The wedding domain (registered at GoDaddy); managed by infra/bootstrap"

  lifecycle {
    prevent_destroy = true
  }
}

# Only Amazon may issue certificates for the domain (ACM), and nobody a wildcard.
resource "aws_route53_record" "caa" {
  zone_id = aws_route53_zone.wedding.zone_id
  name    = var.domain
  type    = "CAA"
  ttl     = 3600
  records = [
    "0 issue \"amazon.com\"",
    "0 issue \"amazontrust.com\"",
    "0 issue \"awstrust.com\"",
    "0 issue \"amazonaws.com\"",
    "0 issuewild \";\"",
  ]
}

locals {
  wedding_zone_arn = "arn:aws:route53:::hostedzone/${aws_route53_zone.wedding.zone_id}"
}
