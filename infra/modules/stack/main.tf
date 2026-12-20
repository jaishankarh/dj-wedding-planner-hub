# One environment, end to end. staging and production call this module and differ only
# in variables (name prefix, sizes, whether search engines may index it). Everything an
# environment needs is here, so a Tech Deputy can read one file to see what a stack is.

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
  description = "The wedding domain (e.g. example.com); null until it is registered. Production's docs host is docs.<domain>, staging's docs.staging.<domain>."
  type        = string
  default     = null
}

variable "docs_certificate_arn" {
  description = "ACM certificate (us-east-1) covering the docs host; null until the domain exists."
  type        = string
  default     = null
}

variable "zone_id" {
  description = "Route 53 hosted zone of the wedding domain; null leaves DNS records to be added by hand."
  type        = string
  default     = null
}

variable "alarm_recipients" {
  description = "Who receives the Error Alarm emails: addresses separated by commas, from configuration outside the repo. Empty applies the stack with no subscriptions."
  type        = string
  default     = ""
  sensitive   = true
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

  # Production lives at the domain itself, staging under staging.<domain>.
  site_host = var.domain == null ? null : (var.environment == "production" ? var.domain : "staging.${var.domain}")
  docs_host = local.site_host == null ? null : "docs.${local.site_host}"
  # Until the domain exists the app answers on its cloudfront.net name.
  app_origin = local.site_host == null ? "https://${module.cdn.domain_name}" : "https://${local.site_host}"

  # Mail goes from <stream>@<domain>. Until the domain exists the API still needs a value to
  # start; email.invalid is no SES identity, so every send is refused (sign-in codes too).
  email_from_domain = var.domain == null ? "email.invalid" : var.domain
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
  source = "../storage"
  prefix = local.prefix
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

module "parameters" {
  source               = "../parameters"
  environment          = var.environment
  private_bucket       = module.storage.private_bucket
  public_bucket        = module.storage.public_bucket
  app_origin           = local.app_origin
  docs_origin          = module.docs.docs_origin
  cookie_domain        = var.domain
  email_from_domain    = local.email_from_domain
  id_proofs_key_arn    = module.keys.id_proofs_key_arn
  health_notes_key_arn = module.keys.health_notes_key_arn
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
  id_proofs_key_arn         = module.keys.id_proofs_key_arn
  health_notes_key_arn      = module.keys.health_notes_key_arn
  ses_configuration_set_arn = module.email.configuration_set_arn
  api_parameter_path        = module.parameters.api_path
  ops_parameter_path        = module.parameters.ops_path
  backup_parameter_path     = module.parameters.backup_path
}

# Error Alarms: the topic, metric filters, alarms and saved queries (#151).
module "alarms" {
  source             = "../alarms"
  prefix             = local.prefix
  environment        = var.environment
  recipients         = var.alarm_recipients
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
}

module "docs" {
  source           = "../docs"
  prefix           = local.prefix
  environment      = var.environment
  noindex          = var.noindex
  app_origin       = local.app_origin
  docs_domain      = local.docs_host
  certificate_arn  = var.docs_certificate_arn
  zone_id          = var.zone_id
  parameter_prefix = "/wedding/${var.environment}"
}

output "environment" {
  value = var.environment
}

output "url" {
  description = "Where the stack answers until a domain is set."
  value       = "https://${module.cdn.domain_name}"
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

output "distribution_id" {
  value = module.cdn.distribution_id
}

output "alarm_topic_arn" {
  description = "The Error Alarms' SNS topic (Spec 0.2). Spec 0.3's backup alarms use the separate alerts topic (`alerts_topic`)."
  value       = module.alarms.topic_arn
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
