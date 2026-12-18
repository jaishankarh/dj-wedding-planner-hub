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

variable "image_uri" {
  description = "Image for the functions' first creation only; deploys set every Release after that."
  type        = string
  default     = "unset"
}

locals {
  prefix = "wedding-${var.environment}-"
}

data "aws_caller_identity" "current" {}

locals {
  # The boundary every role this stack creates must carry (infra/bootstrap).
  permissions_boundary_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/wedding-boundary-${var.environment}"
}

module "registry" {
  source      = "../registry"
  name        = "${local.prefix}app"
  keep_images = var.ecr_keep_images
}

module "storage" {
  source = "../storage"
  prefix = local.prefix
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

module "parameters" {
  source         = "../parameters"
  environment    = var.environment
  private_bucket = module.storage.private_bucket
  public_bucket  = module.storage.public_bucket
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
  ses_configuration_set_arn = module.email.configuration_set_arn
  api_parameter_path        = module.parameters.api_path
  ops_parameter_path        = module.parameters.ops_path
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

output "environment" {
  value = var.environment
}

output "url" {
  description = "Where the stack answers until a domain is set."
  value       = "https://${module.cdn.domain_name}"
}

output "ecr_repository" {
  value = module.registry.url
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

output "parameters_entered_by_hand" {
  value = module.parameters.entered_by_hand
}
