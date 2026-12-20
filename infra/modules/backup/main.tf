# Hourly portable database backups (ADR-013, Spec 0.3). Ported from the SAM template that
# used to live in ops/db-backup/ (#67, #121), with the same behaviour and settings:
#
#   - a private, encrypted, versioned bucket with Object Lock (governance mode, lock_days as
#     the default retention) where every backup expires after retention_days;
#   - the backup function (ops/db-backup/handler.py in its own image, built per Release by
#     the deploy runner) on a role that reads only its one SSM parameter and writes only
#     under the backup prefix;
#   - a schedule in the stack's schedule group, the scheduler role allowed to invoke it;
#   - two alarms on the stack's alerts topic: a backup failed, no backup for 3 hours.
#
# The credential (/wedding/<env>/backup/database-url) is entered by hand and never created
# here. Details: docs/developer/features/backups.md.

variable "prefix" {
  description = "Name prefix, e.g. wedding-staging-."
  type        = string
}

variable "environment" {
  description = "staging or production; named in the alarms."
  type        = string
}

variable "image_uri" {
  description = "Backup image for the function's first creation only; deploys set every Release after that."
  type        = string
}

variable "permissions_boundary_arn" {
  type = string
}

variable "schedule_group" {
  description = "The stack's EventBridge Scheduler group."
  type        = string
}

variable "scheduler_role_name" {
  description = "The stack's scheduler role; it is granted invoke on this one function."
  type        = string
}

variable "scheduler_role_arn" {
  type = string
}

variable "alerts_topic_arn" {
  description = "The stack's alerts topic (wedding-<env>-alerts)."
  type        = string
}

variable "parameter_name" {
  description = "SSM SecureString with the backup role's session-pooler URL, entered by hand."
  type        = string
}

variable "schedule_expression" {
  description = "How often to back up, e.g. rate(1 hour), rate(30 minutes), cron(0 */6 * * ? *)."
  type        = string
  default     = "rate(1 hour)"
}

variable "retention_days" {
  description = "Days to keep each backup before S3 deletes it."
  type        = number

  validation {
    condition     = var.retention_days >= 1
    error_message = "retention_days must be at least 1."
  }
}

variable "lock_days" {
  description = "Days each backup is locked against deletion or overwrite (Object Lock, governance mode)."
  type        = number

  validation {
    condition     = var.lock_days >= 1
    error_message = "lock_days must be at least 1 (Object Lock needs a retention period)."
  }
}

variable "schemas" {
  description = "Comma-separated schemas to dump."
  type        = string
  default     = "public"
}

variable "reserved_concurrency" {
  description = "Reserved concurrency (1 keeps runs from overlapping); null leaves it unreserved (a new account's quota refuses any reservation)."
  type        = number
  default     = null
}

variable "log_retention_days" {
  type    = number
  default = 30
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  account_id    = data.aws_caller_identity.current.account_id
  ssm_arn       = "arn:aws:ssm:${data.aws_region.current.region}:${local.account_id}:parameter"
  bucket_name   = "${var.prefix}backups-${local.account_id}"
  backup_prefix = "db-backups/"
}

# --- Bucket -----------------------------------------------------------------------

resource "aws_s3_bucket" "backups" {
  bucket              = local.bucket_name
  object_lock_enabled = true
}

resource "aws_s3_bucket_public_access_block" "backups" {
  bucket                  = aws_s3_bucket.backups.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "backups" {
  bucket = aws_s3_bucket.backups.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "backups" {
  bucket = aws_s3_bucket.backups.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "backups" {
  bucket = aws_s3_bucket.backups.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_object_lock_configuration" "backups" {
  bucket = aws_s3_bucket.backups.id
  rule {
    default_retention {
      mode = "GOVERNANCE"
      days = var.lock_days
    }
  }
  depends_on = [aws_s3_bucket_versioning.backups]
}

resource "aws_s3_bucket_lifecycle_configuration" "backups" {
  bucket = aws_s3_bucket.backups.id
  rule {
    id     = "expire-old-backups"
    status = "Enabled"
    filter {
      prefix = local.backup_prefix
    }
    expiration {
      days = var.retention_days
    }
    noncurrent_version_expiration {
      noncurrent_days = 1
    }
  }
  depends_on = [aws_s3_bucket_versioning.backups]
}

data "aws_iam_policy_document" "bucket" {
  statement {
    sid       = "TlsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.backups.arn, "${aws_s3_bucket.backups.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "backups" {
  bucket     = aws_s3_bucket.backups.id
  policy     = data.aws_iam_policy_document.bucket.json
  depends_on = [aws_s3_bucket_public_access_block.backups]
}

# --- Function and its role ----------------------------------------------------------

resource "aws_cloudwatch_log_group" "backup" {
  name              = "/aws/lambda/${var.prefix}backup"
  retention_in_days = var.log_retention_days
}

data "aws_iam_policy_document" "trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "function" {
  name                 = "${var.prefix}backup"
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  permissions_boundary = var.permissions_boundary_arn
}

data "aws_iam_policy_document" "function" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.backup.arn}:*"]
  }

  # Its one credential; the API and ops roles are denied this path (modules/app).
  statement {
    sid       = "ReadTheBackupCredential"
    actions   = ["ssm:GetParameter"]
    resources = ["${local.ssm_arn}${var.parameter_name}"]
  }

  # Write only: it can neither read nor delete a backup.
  statement {
    sid       = "WriteBackups"
    actions   = ["s3:PutObject", "s3:AbortMultipartUpload"]
    resources = ["${aws_s3_bucket.backups.arn}/${local.backup_prefix}*"]
  }
}

resource "aws_iam_role_policy" "function" {
  name   = "backup"
  role   = aws_iam_role.function.id
  policy = data.aws_iam_policy_document.function.json
}

resource "aws_lambda_function" "backup" {
  function_name                  = "${var.prefix}backup"
  role                           = aws_iam_role.function.arn
  package_type                   = "Image"
  image_uri                      = var.image_uri
  architectures                  = ["x86_64"]
  memory_size                    = 512
  timeout                        = 600
  reserved_concurrent_executions = var.reserved_concurrency

  ephemeral_storage {
    size = 2048
  }

  environment {
    variables = {
      APP_ENV            = var.environment
      RELEASE            = "unreleased"
      BACKUP_BUCKET      = aws_s3_bucket.backups.id
      BACKUP_PREFIX      = local.backup_prefix
      BACKUP_SCHEMAS     = var.schemas
      DATABASE_URL_PARAM = var.parameter_name
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.backup.name
  }

  # The deploy steps set the image and RELEASE for every Release, as for the API.
  lifecycle {
    ignore_changes = [image_uri, environment[0].variables["RELEASE"]]
  }

  depends_on = [aws_iam_role_policy.function]
}

# --- Schedule -----------------------------------------------------------------------

data "aws_iam_policy_document" "scheduler_invoke" {
  statement {
    sid       = "InvokeTheBackup"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.backup.arn]
  }
}

resource "aws_iam_role_policy" "scheduler_invoke" {
  name   = "invoke-backup"
  role   = var.scheduler_role_name
  policy = data.aws_iam_policy_document.scheduler_invoke.json
}

resource "aws_scheduler_schedule" "backup" {
  name                = "${var.prefix}backup"
  group_name          = var.schedule_group
  schedule_expression = var.schedule_expression

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.backup.arn
    role_arn = var.scheduler_role_arn

    retry_policy {
      maximum_retry_attempts = 2
    }
  }
}

# --- Alarms -------------------------------------------------------------------------
# They name the Environment and the alarm, never anything about the data (ADR-021).

resource "aws_cloudwatch_metric_alarm" "backup_failed" {
  alarm_name          = "${var.prefix}backup-failed"
  alarm_description   = "${var.environment}: a database backup failed. RUNBOOK: The backup alarm fired."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.backup.function_name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alerts_topic_arn]
}

resource "aws_cloudwatch_metric_alarm" "backup_missing" {
  alarm_name          = "${var.prefix}backup-missing"
  alarm_description   = "${var.environment}: no database backup has run for 3 hours. RUNBOOK: The backup alarm fired."
  namespace           = "AWS/Lambda"
  metric_name         = "Invocations"
  dimensions          = { FunctionName = aws_lambda_function.backup.function_name }
  statistic           = "Sum"
  period              = 10800
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [var.alerts_topic_arn]
}

output "bucket" {
  value = aws_s3_bucket.backups.id
}

output "function_name" {
  value = aws_lambda_function.backup.function_name
}
