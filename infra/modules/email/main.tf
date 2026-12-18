# SES configuration set per environment (ADR-011: bulk is Email only, from SES). The
# domain identity (DKIM, SPF, DMARC) joins when the domain variable is set.

variable "prefix" {
  type = string
}

resource "aws_sesv2_configuration_set" "this" {
  configuration_set_name = "${var.prefix}ses"

  delivery_options {
    tls_policy = "REQUIRE"
  }

  reputation_options {
    reputation_metrics_enabled = true
  }

  sending_options {
    sending_enabled = true
  }
}

output "configuration_set" {
  value = aws_sesv2_configuration_set.this.configuration_set_name
}

output "configuration_set_arn" {
  value = aws_sesv2_configuration_set.this.arn
}
