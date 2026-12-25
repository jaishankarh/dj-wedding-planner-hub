# One environment, end to end. staging and production call this module and differ only
# in variables (name prefix, sizes, whether search engines may index it). Everything an
# environment needs is here, so a Tech Deputy can read one file to see what a stack is.
#
# The wedding domain (#225): the hosted zone and the SES identity are the bootstrap's; a
# stack makes its own certificate (us-east-1, the second provider), aliases and records.

terraform {
  required_providers {
    aws = {
      source                = "hashicorp/aws"
      configuration_aliases = [aws.us_east_1]
    }
  }
}

variable "environment" {
  description = "staging or production."
  type        = string

  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be staging or production."
  }
}

variable "noindex" {
  description = "Tell search engines not to index the site (staging)."
  type        = bool
}

variable "ecr_keep_images" {
  description = "Recent Releases the container registry keeps (rollbacks reuse them)."
  type        = number
}

variable "api_reserved_concurrency" {
  description = "Reserved concurrency for the API function; null leaves it unreserved. A new AWS account's Lambda quota (10) can refuse any reservation: request an increase first."
  type        = number
  default     = null
}

variable "ops_reserved_concurrency" {
  type    = number
  default = null
}

variable "domain" {
  description = "The wedding domain (the WEDDING_DOMAIN repository variable); null or empty means none. Production is <domain> and docs.<domain>, staging staging.<domain> and docs.staging.<domain>."
  type        = string
  default     = null
}

variable "zone_id" {
  description = "Route 53 hosted zone of the wedding domain (WEDDING_ZONE_ID, made by the bootstrap); null or empty leaves DNS records to be added by hand."
  type        = string
  default     = null
}

variable "image_uri" {
  description = "Image for the functions' first creation only; deploys set every Release after that."
  type        = string
  default     = "unset"
}

variable "backup_image_uri" {
  description = "Backup image (ops/db-backup) for the backup function's first creation only; deploys set every Release after that."
  type        = string
  default     = "unset"
}

variable "alert_emails" {
  description = "Comma-separated addresses the alerts topic emails (the ALERT_EMAILS repository variable); empty means nobody."
  type        = string
  default     = ""
}

variable "backup_schedule" {
  description = "How often the database is backed up (ADR-013)."
  type        = string
}

variable "backup_retention_days" {
  description = "Days each backup is kept."
  type        = number
}

variable "backup_lock_days" {
  description = "Days each backup is locked against deletion (Object Lock, governance mode)."
  type        = number
}

variable "backup_reserved_concurrency" {
  description = "Reserved concurrency for the backup function (1 keeps runs from overlapping); null leaves it unreserved."
  type        = number
  default     = null
}

locals {
  prefix = "wedding-${var.environment}-"

  # The workflows pass "" when the repository variables are unset: the same as null.
  domain_text = try(lower(trimspace(var.domain)), "")
  domain      = local.domain_text == "" ? null : local.domain_text
  zone_text   = try(trimspace(var.zone_id), "")
  zone_id     = local.zone_text == "" ? null : local.zone_text

  # Production lives at the domain itself, staging under staging.<domain>.
  site_host = local.domain == null ? null : (var.environment == "production" ? local.domain : "staging.${local.domain}")
  docs_host = local.site_host == null ? null : "docs.${local.site_host}"
  # Until the domain exists the app answers on its cloudfront.net name.
  app_origin = local.site_host == null ? "https://${module.cdn.domain_name}" : "https://${local.site_host}"

  # Mail goes from <stream>@<domain>. Until the domain exists the API still needs a value to
  # start; email.invalid is no SES identity, so every send is refused (sign-in codes too).
  email_from_domain = local.domain == null ? "email.invalid" : local.domain

  # Issued before any distribution uses it (the certificate module waits for it).
  certificate_arn = local.site_host == null ? null : module.certificate[0].arn
}

# One certificate per stack, in us-east-1 (CloudFront takes no other), for the site and
# docs hosts; DNS-validated in the zone when there is one.
module "certificate" {
  count  = local.site_host == null ? 0 : 1
  source = "../certificate"
  providers = {
    aws = aws.us_east_1
  }
  domain_name       = local.site_host
  alternative_names = [local.docs_host]
  zone_id           = local.zone_id
}

data "aws_caller_identity" "current" {}

locals {
  alert_emails = [for address in split(",", var.alert_emails) : trimspace(address) if trimspace(address) != ""]
}

locals {
  # The boundary every role this stack creates must carry (infra/bootstrap).
  permissions_boundary_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/wedding-boundary-${var.environment}"
  # The bootstrap's GitHub roles (infra/bootstrap/locals.tf), named in the data keys' policies.
  deploy_role_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/wedding-github-deploy-${var.environment}"
  plan_role_arn   = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/wedding-github-plan"
}

module "registry" {
  source      = "../registry"
  name        = "${local.prefix}app"
  keep_images = var.ecr_keep_images
}

# The backup function's image, built from ops/db-backup per Release (Spec 0.3, #122).
module "backup_registry" {
  source      = "../registry"
  name        = "${local.prefix}backup"
  keep_images = var.ecr_keep_images
}

module "storage" {
  source     = "../storage"
  prefix     = local.prefix
  app_origin = local.app_origin
}

# The ID Proofs and Health Notes keys: only the API role uses them (#158).
module "keys" {
  source          = "../keys"
  prefix          = local.prefix
  account_id      = data.aws_caller_identity.current.account_id
  api_role_arn    = module.app.api_role_arn
  deploy_role_arn = local.deploy_role_arn
  plan_role_arn   = local.plan_role_arn
}

module "email" {
  source = "../email"
  prefix = local.prefix
}

module "scheduler" {
  source                   = "../scheduler"
  prefix                   = local.prefix
  permissions_boundary_arn = local.permissions_boundary_arn
}

module "alerts" {
  source = "../alerts"
  prefix = local.prefix
  emails = local.alert_emails
}

module "backup" {
  source                   = "../backup"
  prefix                   = local.prefix
  environment              = var.environment
  image_uri                = var.backup_image_uri
  permissions_boundary_arn = local.permissions_boundary_arn
  schedule_group           = module.scheduler.schedule_group
  scheduler_role_name      = module.scheduler.role_name
  scheduler_role_arn       = module.scheduler.role_arn
  alerts_topic_arn         = module.alerts.topic_arn
  parameter_name           = module.parameters.backup_url
  schedule_expression      = var.backup_schedule
  retention_days           = var.backup_retention_days
  lock_days                = var.backup_lock_days
  reserved_concurrency     = var.backup_reserved_concurrency
}

# SES delivery, bounce and complaint events to the ops function (Spec 4.5, #192).
module "email_events" {
  source            = "../email_events"
  prefix            = local.prefix
  configuration_set = module.email.configuration_set
  account_id        = data.aws_caller_identity.current.account_id
  ops_function_arn  = module.app.ops_function_arn
  ops_function_name = module.app.ops_function_name
}

# The Email Queue worker: the ops function's `send-queue` command every 5 minutes (Spec 4.5, #189).
module "email_queue" {
  source              = "../email_queue"
  prefix              = local.prefix
  ops_function_arn    = module.app.ops_function_arn
  schedule_group      = module.scheduler.schedule_group
  scheduler_role_name = module.scheduler.role_name
  scheduler_role_arn  = module.scheduler.role_arn
}

# Receiving on the wedding domain (Spec 5.3, #289): this stack's bucket, key and SES's permission to
# invoke the ops function. The receipt rule and MX record are the bootstrap's (one active rule set).
module "inbound_mail" {
  source            = "../inbound_mail"
  prefix            = local.prefix
  account_id        = data.aws_caller_identity.current.account_id
  ops_role_arn      = module.app.ops_role_arn
  ops_function_name = module.app.ops_function_name
}

module "parameters" {
  source                = "../parameters"
  environment           = var.environment
  private_bucket        = module.storage.private_bucket
  public_bucket         = module.storage.public_bucket
  app_origin            = local.app_origin
  docs_origin           = module.docs.docs_origin
  cookie_domain         = local.site_host
  email_from_domain     = local.email_from_domain
  ses_configuration_set = module.email.configuration_set
  id_proofs_key_arn     = module.keys.id_proofs_key_arn
  health_notes_key_arn  = module.keys.health_notes_key_arn
  schedule_group        = module.scheduler.schedule_group
  scheduler_role_arn    = module.scheduler.role_arn
  warm_ping_target_arn  = module.app.api_function_arn
  inbound_mail_bucket   = module.inbound_mail.bucket
  # The domain this stack receives mail on (production the domain, staging staging.<domain>).
  reply_to_domain = local.site_host
}

module "app" {
  source                    = "../app"
  prefix                    = local.prefix
  environment               = var.environment
  image_uri                 = var.image_uri
  api_reserved_concurrency  = var.api_reserved_concurrency
  ops_reserved_concurrency  = var.ops_reserved_concurrency
  permissions_boundary_arn  = local.permissions_boundary_arn
  private_bucket_arn        = module.storage.private_bucket_arn
  public_bucket_arn         = module.storage.public_bucket_arn
  private_key_arn           = module.storage.private_key_arn
  inbound_mail_bucket_arn   = module.inbound_mail.bucket_arn
  inbound_mail_key_arn      = module.inbound_mail.key_arn
  id_proofs_key_arn         = module.keys.id_proofs_key_arn
  health_notes_key_arn      = module.keys.health_notes_key_arn
  ses_configuration_set_arn = module.email.configuration_set_arn
  api_parameter_path        = module.parameters.api_path
  ops_parameter_path        = module.parameters.ops_path
  backup_parameter_path     = module.parameters.backup_path
  schedule_group            = module.scheduler.schedule_group
  scheduler_role_arn        = module.scheduler.role_arn
  scheduler_role_name       = module.scheduler.role_name
}

# Error Alarms: metric filters, alarms and saved queries (#151), publishing to the alerts topic.
module "alarms" {
  source             = "../alarms"
  prefix             = local.prefix
  environment        = var.environment
  alerts_topic_arn   = module.alerts.topic_arn
  api_log_group_name = module.app.api_log_group_name
  ops_log_group_name = module.app.ops_log_group_name
  function_names = {
    api = module.app.api_function_name
    ops = module.app.ops_function_name
  }
}

module "cdn" {
  source                             = "../cdn"
  prefix                             = local.prefix
  public_bucket                      = module.storage.public_bucket
  public_bucket_arn                  = module.storage.public_bucket_arn
  public_bucket_regional_domain_name = module.storage.public_bucket_regional_domain_name
  api_function_name                  = module.app.api_function_name
  api_function_url                   = module.app.api_function_url
  noindex                            = var.noindex
  host                               = local.site_host
  certificate_arn                    = local.certificate_arn
  zone_id                            = local.zone_id
}

module "docs" {
  source           = "../docs"
  prefix           = local.prefix
  environment      = var.environment
  noindex          = var.noindex
  app_origin       = local.app_origin
  docs_domain      = local.docs_host
  certificate_arn  = local.certificate_arn
  zone_id          = local.zone_id
  parameter_prefix = "/wedding/${var.environment}"
}

output "environment" {
  value = var.environment
}

output "url" {
  description = "Where the stack answers: https://<site host> with a domain, else the cloudfront.net address."
  value       = local.app_origin
}

output "cloudfront_url" {
  description = "The app distribution's own address (answers with or without a domain)."
  value       = "https://${module.cdn.domain_name}"
}

output "certificate_validation_records" {
  description = "The certificate's DNS validation records: written to the zone when WEDDING_ZONE_ID is set, else to be added by hand."
  value       = local.site_host == null ? [] : module.certificate[0].validation_records
}

output "docs_url" {
  description = "Where the docs site answers."
  value       = module.docs.url
}

output "docs_bucket" {
  value = module.docs.bucket
}

output "docs_distribution_id" {
  value = module.docs.distribution_id
}

output "ecr_repository" {
  value = module.registry.url
}

output "backup_ecr_repository" {
  value = module.backup_registry.url
}

output "api_function" {
  value = module.app.api_function_name
}

output "ops_function" {
  value = module.app.ops_function_name
}

output "public_bucket" {
  value = module.storage.public_bucket
}

output "upload_endpoint" {
  description = "Where staff browsers upload Ceremony Assets (Spec 3.2); the CSP's connect-src allows it."
  value       = module.storage.public_upload_endpoint
}

output "distribution_id" {
  value = module.cdn.distribution_id
}

output "backup_bucket" {
  value = module.backup.bucket
}

output "backup_function" {
  value = module.backup.function_name
}

output "alerts_topic" {
  value = module.alerts.topic_name
}

output "alert_subscribers" {
  description = "How many addresses the alerts topic emails (0: set ALERT_EMAILS)."
  value       = module.alerts.subscribers
}

output "parameters_entered_by_hand" {
  value = module.parameters.entered_by_hand
}
