variable "github_owner" {
  description = "GitHub user or organisation that owns the repository."
  type        = string
  default     = "jaishankarh"
}

variable "github_repository" {
  description = "Repository name, without the owner."
  type        = string
  default     = "dj-wedding-planner-hub"
}

# GitHub puts these immutable ids into the subject's `repo` claim
# (repo:<owner>@<owner id>/<repository>@<repository id>), so a deleted and recreated
# account or repository with the same name is never trusted (#80). Not secret:
# `gh api repos/<owner>/<repository> --jq '.owner.id, .id'`.
variable "github_owner_id" {
  description = "Numeric GitHub id of the owner."
  type        = string
  default     = "7228666"
}

variable "github_repository_id" {
  description = "Numeric GitHub id of the repository."
  type        = string
  default     = "1495441903"
}

# The wedding domain (#225): registered at GoDaddy, its DNS in the Route 53 zone below
# (dns.tf). Not secret; the stacks get it from the WEDDING_DOMAIN repository variable.
variable "domain" {
  description = "The wedding domain, registered at GoDaddy; its DNS is the Route 53 zone this root makes."
  type        = string
  default     = "thedjwedding.com"
}

# The family mailbox, typed in at apply time (TF_VAR_dmarc_report_email) and never written
# in the repo. Empty publishes DMARC with no reports.
variable "dmarc_report_email" {
  description = "Where DMARC aggregate reports go (the family mailbox); empty means no reports."
  type        = string
  default     = ""
}
