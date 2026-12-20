# The staging stack (ADR-020, ADR-027). Applied only by GitHub Actions; the state lives in
# the bootstrap's bucket, encrypted on the runner with the bootstrap's KMS key.
#
#   tofu init -backend-config="bucket=<TOFU_STATE_BUCKET>"
#
# Both stacks call the same module and differ only in the values below.

terraform {
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # The bucket is passed at init (-backend-config) so the account id stays out of the repo.
  backend "s3" {
    key          = "staging/terraform.tfstate"
    region       = "ap-south-1"
    use_lockfile = true
    encrypt      = true
  }

  # Client-side state encryption: state is encrypted before it leaves the runner.
  encryption {
    key_provider "aws_kms" "state" {
      kms_key_id = "alias/wedding-tofu-state"
      key_spec   = "AES_256"
      region     = "ap-south-1"
    }
    method "aes_gcm" "state" {
      keys = key_provider.aws_kms.state
    }
    state {
      method   = method.aes_gcm.state
      enforced = true
    }
    plan {
      method   = method.aes_gcm.state
      enforced = true
    }
  }
}

provider "aws" {
  region = "ap-south-1"

  default_tags {
    tags = {
      "wedding-env" = "staging"
      project       = "dj-wedding-planner-hub"
    }
  }
}

# CloudFront takes certificates from us-east-1 only: the stack's certificate (#225) is the
# one thing made there. Same tags, so the deploy roles' tag rules hold for it too.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      "wedding-env" = "staging"
      project       = "dj-wedding-planner-hub"
    }
  }
}

variable "image_uri" {
  description = "Image for the functions' first creation only; deploys set every Release after that."
  type        = string
  default     = "unset"
}

variable "backup_image_uri" {
  description = "Backup image for the backup function's first creation only; deploys set every Release after that."
  type        = string
  default     = "unset"
}

# The wedding domain and its zone (#225): the WEDDING_DOMAIN and WEDDING_ZONE_ID repository
# variables, passed by every deploy workflow and tofu-plan as TF_VAR_domain and
# TF_VAR_zone_id. Empty (unset) means no domain: the stack answers on cloudfront.net.
variable "domain" {
  description = "The wedding domain (thedjwedding.com); empty or null means none."
  type        = string
  default     = null
}

variable "zone_id" {
  description = "Route 53 hosted zone of the wedding domain (the bootstrap's wedding_zone_id output); empty or null leaves DNS records to be added by hand."
  type        = string
  default     = null
}

# Staging reserves no Lambda concurrency: a new account's quota (10) refuses any
# reservation, and staging holds seed data only (troubleshooting, ReservedConcurrentExecutions).
variable "alert_emails" {
  description = "Comma-separated addresses for the alerts topic: the ALERT_EMAILS repository variable, passed by the deploy workflows as TF_VAR_alert_emails. Never written in the repo."
  type        = string
  default     = ""
}

module "stack" {
  source = "../modules/stack"
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  environment              = "staging"
  noindex                  = true
  ecr_keep_images          = 10
  api_reserved_concurrency = null
  ops_reserved_concurrency = null
  image_uri                = var.image_uri
  backup_image_uri         = var.backup_image_uri
  domain                   = var.domain
  zone_id                  = var.zone_id
  alert_emails             = var.alert_emails

  # Backups (ADR-013): hourly; seed data only, so kept 7 days and locked 1 (easy to tear down).
  backup_schedule             = "rate(1 hour)"
  backup_retention_days       = 7
  backup_lock_days            = 1
  backup_reserved_concurrency = null
}

output "stack" {
  value = {
    url                        = module.stack.url
    cloudfront_url             = module.stack.cloudfront_url
    ecr_repository             = module.stack.ecr_repository
    backup_ecr_repository      = module.stack.backup_ecr_repository
    api_function               = module.stack.api_function
    ops_function               = module.stack.ops_function
    public_bucket              = module.stack.public_bucket
    distribution_id            = module.stack.distribution_id
    docs_url                   = module.stack.docs_url
    docs_bucket                = module.stack.docs_bucket
    docs_distribution_id       = module.stack.docs_distribution_id
    backup_bucket              = module.stack.backup_bucket
    backup_function            = module.stack.backup_function
    alerts_topic               = module.stack.alerts_topic
    alert_subscribers          = module.stack.alert_subscribers
    parameters_entered_by_hand = module.stack.parameters_entered_by_hand
  }
}

output "certificate_validation_records" {
  description = "Add these to DNS by hand only when WEDDING_ZONE_ID is unset; otherwise the stack writes them."
  value       = module.stack.certificate_validation_records
}
