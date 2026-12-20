# Own KMS keys for ID Proofs and Health Notes (Spec 0.2, #158; ADR-005, ADR-023, ADR-024).
# One key per purpose, per Environment, rotated yearly. Use of a key is granted only here:
#   - the account root may administer (never use), so IAM policies can manage the keys even
#     if the deploy role is lost, but no IAM policy can ever grant use of one;
#   - the API role encrypts, decrypts and generates data keys, only with its key's purpose in
#     the encryption context (the sealed data provider and S3 SSE-KMS both send it);
#   - the deploy role administers the key (it creates and updates it) but can't use it;
#   - the plan role reads the key's configuration for `tofu plan`;
#   - nobody else: not the ops function, not the database backup job, not the account.
# A database backup therefore holds Health Notes only as sealed bytes.

variable "prefix" {
  description = "Name prefix, e.g. wedding-staging-."
  type        = string
}

variable "account_id" {
  description = "This account: its root administers the keys through IAM (never uses them)."
  type        = string
}

variable "api_role_arn" {
  description = "The API function's role: the only one that uses the keys."
  type        = string
}

variable "deploy_role_arn" {
  description = "The environment's deploy role (bootstrap): administers the keys, never uses them."
  type        = string
}

variable "plan_role_arn" {
  description = "The read-only plan role (bootstrap): reads the keys' configuration for tofu plan."
  type        = string
}

locals {
  # Administration without use. Listed one by one: kms:Create* would include CreateGrant,
  # which could hand out use of the key.
  administer_actions = [
    "kms:CreateAlias", "kms:DeleteAlias", "kms:UpdateAlias",
    "kms:Describe*", "kms:Get*", "kms:List*",
    "kms:PutKeyPolicy", "kms:UpdateKeyDescription",
    "kms:EnableKey", "kms:DisableKey", "kms:EnableKeyRotation", "kms:DisableKeyRotation", "kms:RotateKeyOnDemand",
    "kms:TagResource", "kms:UntagResource",
    "kms:RevokeGrant", "kms:RetireGrant",
    "kms:ScheduleKeyDeletion", "kms:CancelKeyDeletion",
  ]
  read_actions = ["kms:Describe*", "kms:Get*", "kms:List*"]
  use_actions  = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"]
}

data "aws_iam_policy_document" "id_proofs" {
  statement {
    sid       = "AccountAdministersOnly"
    actions   = local.administer_actions
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.account_id}:root"]
    }
  }

  statement {
    sid       = "DeployRoleAdministers"
    actions   = local.administer_actions
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = [var.deploy_role_arn]
    }
  }

  statement {
    sid       = "PlanRoleReads"
    actions   = local.read_actions
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = [var.plan_role_arn]
    }
  }

  statement {
    sid       = "ApiUsesForIdProofsOnly"
    actions   = local.use_actions
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = [var.api_role_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:purpose"
      values   = ["id_proofs"]
    }
  }
}

data "aws_iam_policy_document" "health_notes" {
  statement {
    sid       = "AccountAdministersOnly"
    actions   = local.administer_actions
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.account_id}:root"]
    }
  }

  statement {
    sid       = "DeployRoleAdministers"
    actions   = local.administer_actions
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = [var.deploy_role_arn]
    }
  }

  statement {
    sid       = "PlanRoleReads"
    actions   = local.read_actions
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = [var.plan_role_arn]
    }
  }

  statement {
    sid       = "ApiUsesForHealthNotesOnly"
    actions   = local.use_actions
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = [var.api_role_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:purpose"
      values   = ["health_notes"]
    }
  }
}

resource "aws_kms_key" "id_proofs" {
  description             = "${var.prefix}id-proofs: ID Proofs (ADR-005, ADR-024)"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.id_proofs.json
}

resource "aws_kms_alias" "id_proofs" {
  name          = "alias/${var.prefix}id-proofs"
  target_key_id = aws_kms_key.id_proofs.key_id
}

resource "aws_kms_key" "health_notes" {
  description             = "${var.prefix}health-notes: Health Notes (ADR-023, ADR-024)"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.health_notes.json
}

resource "aws_kms_alias" "health_notes" {
  name          = "alias/${var.prefix}health-notes"
  target_key_id = aws_kms_key.health_notes.key_id
}

output "id_proofs_key_arn" {
  value = aws_kms_key.id_proofs.arn
}

output "health_notes_key_arn" {
  value = aws_kms_key.health_notes.arn
}
