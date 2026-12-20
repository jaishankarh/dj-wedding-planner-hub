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

variable "image_uri" {
  description = "Image for the functions' first creation only; deploys set every Release after that."
  type        = string
  default     = "unset"
}

variable "domain" {
  description = "The wedding domain; null until it is registered."
  type        = string
  default     = null
}

variable "docs_certificate_arn" {
  description = "ACM certificate (us-east-1) for the docs host; null until the domain exists."
  type        = string
  default     = null
}

variable "alarm_recipients" {
  description = "Who receives the Error Alarm emails: addresses separated by commas. Set as TF_VAR_alarm_recipients by the deploy workflows from a repository secret; never in the repo."
  type        = string
  default     = ""
  sensitive   = true
}

variable "zone_id" {
  description = "Route 53 hosted zone of the wedding domain; null leaves DNS to be added by hand."
  type        = string
  default     = null
}

# Staging reserves no Lambda concurrency: a new account's quota (10) refuses any
# reservation, and staging holds seed data only (troubleshooting, ReservedConcurrentExecutions).
module "stack" {
  source                   = "../modules/stack"
  environment              = "staging"
  noindex                  = true
  ecr_keep_images          = 10
  api_reserved_concurrency = null
  ops_reserved_concurrency = null
  image_uri                = var.image_uri
  domain                   = var.domain
  docs_certificate_arn     = var.docs_certificate_arn
  zone_id                  = var.zone_id
  alarm_recipients         = var.alarm_recipients
}

output "stack" {
  value = {
    url                        = module.stack.url
    ecr_repository             = module.stack.ecr_repository
    api_function               = module.stack.api_function
    ops_function               = module.stack.ops_function
    public_bucket              = module.stack.public_bucket
    distribution_id            = module.stack.distribution_id
    docs_url                   = module.stack.docs_url
    docs_bucket                = module.stack.docs_bucket
    docs_distribution_id       = module.stack.docs_distribution_id
    parameters_entered_by_hand = module.stack.parameters_entered_by_hand
    alarm_topic_arn            = module.stack.alarm_topic_arn
  }
}
