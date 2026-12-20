# Values the staging/production roots and the workflows need. None are secret.

output "state_bucket" {
  description = "S3 bucket holding the staging and production state."
  value       = aws_s3_bucket.state.bucket
}

output "state_keys" {
  description = "State file key per environment."
  value = {
    staging    = local.staging_state_key
    production = local.production_state_key
  }
}

output "state_kms_key_arn" {
  description = "KMS key for OpenTofu client-side state encryption."
  value       = aws_kms_key.state.arn
}

output "state_kms_alias" {
  value = aws_kms_alias.state.name
}

output "role_arns" {
  description = "Roles the GitHub workflows assume with aws-actions/configure-aws-credentials."
  value = {
    plan                = aws_iam_role.plan.arn
    deploy_staging      = aws_iam_role.deploy_staging.arn
    deploy_production   = aws_iam_role.deploy_production.arn
    logs_staging        = aws_iam_role.logs_staging.arn
    logs_production     = aws_iam_role.logs_production.arn
    staging_boundary    = aws_iam_policy.staging_boundary.arn
    production_boundary = aws_iam_policy.production_boundary.arn
  }
}

output "trusted_workflows" {
  description = "Which workflow file and ref each role trusts (subject claims)."
  value = {
    plan              = [local.sub_pull_request_ci]
    deploy_staging    = [local.sub_staging_main, local.sub_staging_branch]
    deploy_production = [local.sub_production]
    logs_staging      = [local.sub_read_logs]
    logs_production   = [local.sub_read_logs]
  }
}

output "wedding_zone_id" {
  description = "Route 53 zone of the wedding domain: the WEDDING_ZONE_ID repository variable."
  value       = aws_route53_zone.wedding.zone_id
}

output "nameservers" {
  description = "The four nameservers to enter at GoDaddy (RUNBOOK, Move the domain's DNS to Route 53)."
  value       = aws_route53_zone.wedding.name_servers
}

output "ses_identity" {
  description = "The SES identity mail is sent from (both stacks), and its MAIL FROM domain."
  value = {
    domain    = aws_sesv2_email_identity.wedding.email_identity
    mail_from = aws_sesv2_email_identity_mail_from_attributes.wedding.mail_from_domain
  }
}
