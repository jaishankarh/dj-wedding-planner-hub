# Everything lives in Mumbai (ADR-012, ADR-013). There is no other AWS provider.
provider "aws" {
  region = local.region

  default_tags {
    tags = {
      app           = "wedding"
      "wedding-env" = "shared"
      managed-by    = "opentofu-bootstrap"
    }
  }
}

# Reads its token from the GITHUB_TOKEN environment variable, typed in at
# apply time and never stored. Needs only the repo's "Actions: write" permission.
provider "github" {
  owner = var.github_owner
}

data "aws_caller_identity" "current" {}
