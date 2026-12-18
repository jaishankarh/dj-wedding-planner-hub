# One container registry per environment (ADR-020, ADR-027). Production builds and
# pushes its own images; staging never feeds production. Tags are the commit SHA and
# immutable, so a Release can't be overwritten and a rollback finds the exact image.

variable "name" {
  description = "Repository name, e.g. wedding-production-app."
  type        = string
}

variable "keep_images" {
  description = "How many recent images the lifecycle keeps (rollbacks reuse them)."
  type        = number
}

resource "aws_ecr_repository" "this" {
  name                 = var.name
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "this" {
  repository = aws_ecr_repository.this.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the ${var.keep_images} most recent Releases for rollback"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = var.keep_images
      }
      action = { type = "expire" }
    }]
  })
}

output "name" {
  value = aws_ecr_repository.this.name
}

output "url" {
  value = aws_ecr_repository.this.repository_url
}
