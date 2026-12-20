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
