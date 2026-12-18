# The bootstrap root (ADR-027): applied by hand, once, from AWS CloudShell.
# Its state stays local in CloudShell and is copied to the state bucket under
# bootstrap/ by cloudshell.sh (see docs/developer/getting-started.md).
terraform {
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    github = {
      source  = "integrations/github"
      version = "~> 6.0"
    }
  }
}
