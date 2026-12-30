# The API function and the ops function (Spec 0.1). Both run the same container image
# (the Lambda Web Adapter serves the API; the ops entrypoint runs migrate, seed and
# reset-and-seed). They differ in credentials:
#   - the API reads /wedding/<env>/ and can never read /wedding/<env>/ops/;
#   - the ops function reads only /wedding/<env>/ops/ (the migrator credential);
#   - only the API uses the ID Proofs and Health Notes keys (modules/keys); ops is denied them.
# The deploy steps own the function image and RELEASE; an apply never reverts a Release.

variable "prefix" {
  type = string
}

variable "environment" {
  type = string
}

variable "image_uri" {
  description = "ECR image for the first creation only. The deploy steps point the functions at each Release; OpenTofu ignores this afterwards."
  type        = string
  default     = "unset"
}

variable "api_reserved_concurrency" {
  description = "Reserved concurrency for the API function (null leaves it unreserved)."
  type        = number
  default     = null
}

variable "ops_reserved_concurrency" {
  description = "Reserved concurrency for the ops function (null leaves it unreserved)."
  type        = number
  default     = null
}

variable "ops_image_command" {
  description = "Image command of the ops function: the Lambda handler in api/src/wedding_api/ops_lambda.py."
  type        = list(string)
  default     = ["wedding_api.ops_lambda.handler"]
}

variable "permissions_boundary_arn" {
  type = string
}

variable "private_bucket_arn" {
  type = string
}

variable "public_bucket_arn" {
  type = string
}

variable "private_key_arn" {
  type = string
}

variable "inbound_mail_bucket_arn" {
  description = "The bucket SES stores received mail in (the bootstrap's; named by modules/inbound_mail)."
  type        = string
}

variable "id_proofs_key_arn" {
  description = "The ID Proofs KMS key (modules/keys)."
  type        = string
}

variable "health_notes_key_arn" {
  description = "The Health Notes KMS key (modules/keys)."
  type        = string
}

variable "ses_configuration_set_arn" {
  type = string
}

variable "api_parameter_path" {
  type = string
}

variable "ops_parameter_path" {
  type = string
}

variable "backup_parameter_path" {
  description = "Where the backup credential lives; both roles are denied it (modules/backup reads it)."
  type        = string
}

variable "schedule_group" {
  description = "The stack's schedule group (modules/scheduler): the API manages Hot Period schedules in it, named hot-period-*, and no others."
  type        = string
}

variable "scheduler_role_arn" {
  description = "The scheduler role the API passes to each Hot Period schedule."
  type        = string
}

variable "scheduler_role_name" {
  description = "The scheduler role's name: it is granted invoke on the API function only."
  type        = string
}

variable "headcount_fallback_profile_id" {
  description = "Bedrock's global inference profile for Headcount suggestions, when India is unavailable (modules/parameters); `unset` (or anything else than global.anthropic.…) grants nothing."
  type        = string
  default     = "unset"
}

variable "log_retention_days" {
  type    = number
  default = 30
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region
  ssm_arn    = "arn:aws:ssm:${local.region}:${local.account_id}:parameter"
  # The Gmail account's refresh token (Spec 4.5, #188): one SecureString the Super Admin's Connect Gmail writes and
  # Disconnect deletes. Not created here (so the token never reaches code or state); only these two roles touch it.
  gmail_refresh_token_parameter = "${var.api_parameter_path}/gmail/refresh-token"
  # The key Magic Links are hashed with (entered by hand under the API's path). The queue worker reads exactly this
  # one of the API's parameters, to put Household Links in Bulk emails (Spec 4.5, #191).
  link_hash_key_parameter = "${var.api_parameter_path}/link-hash-key"
  # The account's one SES contact list (bootstrap, ADR-029): a Bulk Invitation is sent naming it.
  ses_contact_list_arn = "arn:aws:ses:${local.region}:${local.account_id}:contact-list/wedding"
  # Bedrock's India geographic inference profiles (ADR-025); they run in ap-south-1 and ap-south-2.
  india_profiles = "arn:aws:bedrock:${local.region}:${local.account_id}:inference-profile/in.anthropic.*"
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

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${var.prefix}api"
  retention_in_days = var.log_retention_days
}

resource "aws_cloudwatch_log_group" "ops" {
  name              = "/aws/lambda/${var.prefix}ops"
  retention_in_days = var.log_retention_days
}

# --- API role ---------------------------------------------------------------------

resource "aws_iam_role" "api" {
  name                 = "${var.prefix}api"
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  permissions_boundary = var.permissions_boundary_arn
}

data "aws_iam_policy_document" "api" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }

  statement {
    sid       = "ReadOwnParameters"
    actions   = ["ssm:GetParametersByPath", "ssm:GetParameter", "ssm:GetParameters"]
    resources = ["${local.ssm_arn}${var.api_parameter_path}", "${local.ssm_arn}${var.api_parameter_path}/*"]
  }

  # The migrator credential lives under the ops path; the API can never read it.
  statement {
    sid       = "NeverTheMigratorCredential"
    effect    = "Deny"
    actions   = ["ssm:*"]
    resources = ["${local.ssm_arn}${var.ops_parameter_path}", "${local.ssm_arn}${var.ops_parameter_path}/*"]
  }

  # Nor the backup credential (Spec 0.3): only the backup function reads it.
  statement {
    sid       = "NeverTheBackupCredential"
    effect    = "Deny"
    actions   = ["ssm:*"]
    resources = ["${local.ssm_arn}${var.backup_parameter_path}", "${local.ssm_arn}${var.backup_parameter_path}/*"]
  }

  # Connect Gmail writes the refresh token and Disconnect deletes it: exactly this one parameter, nothing else.
  statement {
    sid       = "PutAndDeleteTheGmailRefreshToken"
    actions   = ["ssm:PutParameter", "ssm:DeleteParameter"]
    resources = ["${local.ssm_arn}${local.gmail_refresh_token_parameter}"]
  }

  statement {
    sid       = "Buckets"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"]
    resources = [var.private_bucket_arn, "${var.private_bucket_arn}/*", var.public_bucket_arn, "${var.public_bucket_arn}/*"]
  }

  statement {
    sid       = "PrivateBucketKey"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = [var.private_key_arn]
  }

  # The ID Proofs and Health Notes keys, each only with its own purpose in the encryption
  # context (the key policies in modules/keys say the same and are what count).
  statement {
    sid       = "IdProofsKey"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"]
    resources = [var.id_proofs_key_arn]
    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:purpose"
      values   = ["id_proofs"]
    }
  }

  statement {
    sid       = "HealthNotesKey"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"]
    resources = [var.health_notes_key_arn]
    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:purpose"
      values   = ["health_notes"]
    }
  }

  statement {
    sid       = "ManageHotPeriodSchedules"
    actions   = ["scheduler:CreateSchedule", "scheduler:UpdateSchedule", "scheduler:DeleteSchedule"]
    resources = ["arn:aws:scheduler:${local.region}:${local.account_id}:schedule/${var.schedule_group}/hot-period-*"]
  }

  # The role Scheduler assumes to invoke the API function, and only handed to Scheduler.
  statement {
    sid       = "PassTheSchedulerRole"
    actions   = ["iam:PassRole"]
    resources = [var.scheduler_role_arn]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["scheduler.amazonaws.com"]
    }
  }

  statement {
    sid       = "SendMail"
    actions   = ["ses:SendEmail", "ses:SendRawEmail"]
    resources = [var.ses_configuration_set_arn, "arn:aws:ses:${local.region}:${local.account_id}:identity/*", local.ses_contact_list_arn]
  }

  # Bill Reading (Spec 7.2, #256; ADR-025) and Headcount suggestions (Spec 6c.1, #310; ADR-018), which
  # these two statements also cover: Claude only through Bedrock's India inference profile
  # (in.anthropic.*), called in Mumbai. The profile runs its model in Mumbai or Hyderabad, so the
  # model ARNs in both are allowed, but only when the call came through an India profile: never a
  # model called directly, another profile or another region. Converse is authorized as InvokeModel.
  statement {
    sid       = "BillReadingIndiaProfile"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.india_profiles]
  }

  statement {
    sid       = "BillReadingIndiaModels"
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:aws:bedrock:ap-south-1::foundation-model/anthropic.*", "arn:aws:bedrock:ap-south-2::foundation-model/anthropic.*"]
    condition {
      test     = "StringLike"
      variable = "bedrock:InferenceProfileArn"
      values   = [local.india_profiles]
    }
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "api"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

# Headcount suggestions may fall back outside India (ADR-018 §4): de-identified aggregates only, to the
# one global profile a person named, and only when the Super Admin's setting also allows it (the API
# checks that). The model ARNs carry no region when the profile routes globally. Bill images never
# leave India (ADR-025): the Bill Reader refuses any profile but India's.
locals {
  headcount_fallback_profile = "arn:aws:bedrock:${local.region}:${local.account_id}:inference-profile/${var.headcount_fallback_profile_id}"
}

data "aws_iam_policy_document" "api_headcount_fallback" {
  statement {
    sid       = "HeadcountFallbackProfile"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.headcount_fallback_profile]
  }

  statement {
    sid       = "HeadcountFallbackModels"
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:aws:bedrock:${local.region}::foundation-model/anthropic.*", "arn:aws:bedrock:::foundation-model/anthropic.*"]
    condition {
      test     = "StringEquals"
      variable = "bedrock:InferenceProfileArn"
      values   = [local.headcount_fallback_profile]
    }
  }
}

resource "aws_iam_role_policy" "api_headcount_fallback" {
  count  = startswith(var.headcount_fallback_profile_id, "global.anthropic.") ? 1 : 0
  name   = "api-headcount-fallback"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api_headcount_fallback.json
}

# --- Ops role ---------------------------------------------------------------------

resource "aws_iam_role" "ops" {
  name                 = "${var.prefix}ops"
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  permissions_boundary = var.permissions_boundary_arn
}

data "aws_iam_policy_document" "ops" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.ops.arn}:*"]
  }

  statement {
    sid       = "ReadMigratorCredential"
    actions   = ["ssm:GetParametersByPath", "ssm:GetParameter", "ssm:GetParameters"]
    resources = ["${local.ssm_arn}${var.ops_parameter_path}", "${local.ssm_arn}${var.ops_parameter_path}/*"]
  }

  # Migrations and seeding never open ID Proofs or Health Notes (the key policies don't name
  # this role either).
  statement {
    sid       = "NeverTheDataKeys"
    effect    = "Deny"
    actions   = ["kms:*"]
    resources = [var.id_proofs_key_arn, var.health_notes_key_arn]
  }

  statement {
    sid       = "NeverTheBackupCredential"
    effect    = "Deny"
    actions   = ["ssm:*"]
    resources = ["${local.ssm_arn}${var.backup_parameter_path}", "${local.ssm_arn}${var.backup_parameter_path}/*"]
  }

  # The Email Queue worker sends through the Gmail account, so it reads the refresh token (this one parameter).
  statement {
    sid       = "ReadTheGmailRefreshToken"
    actions   = ["ssm:GetParameter"]
    resources = ["${local.ssm_arn}${local.gmail_refresh_token_parameter}"]
  }

  statement {
    sid       = "ReadTheLinkHashKey"
    actions   = ["ssm:GetParameter"]
    resources = ["${local.ssm_arn}${local.link_hash_key_parameter}"]
  }

  # The `triage-inbound` job (Spec 5.3, #289): read the raw mail SES stored, keep a Reply's
  # attachments in the private bucket. Only staging deletes (mail from off its allow-list).
  statement {
    sid       = "ReadReceivedMail"
    actions   = ["s3:GetObject"]
    resources = ["${var.inbound_mail_bucket_arn}/inbound-mail/*"]
  }

  dynamic "statement" {
    for_each = var.environment == "staging" ? [1] : []
    content {
      sid       = "DropRefusedStagingMail"
      actions   = ["s3:DeleteObject"]
      resources = ["${var.inbound_mail_bucket_arn}/inbound-mail/*"]
    }
  }

  # Its key is the bootstrap's and its id unknown here: whichever key has this environment's alias.
  statement {
    sid       = "OpenReceivedMail"
    actions   = ["kms:Decrypt"]
    resources = ["arn:aws:kms:${local.region}:${local.account_id}:key/*"]
    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "kms:ResourceAliases"
      values   = ["alias/${var.prefix}inbound-mail"]
    }
  }

  statement {
    sid       = "KeepReplyAttachments"
    actions   = ["s3:PutObject"]
    resources = ["${var.private_bucket_arn}/reply-attachments/*"]
  }

  statement {
    sid       = "EncryptReplyAttachments"
    actions   = ["kms:GenerateDataKey"]
    resources = [var.private_key_arn]
  }

  # The Email Queue worker (Spec 4.5) hands queued emails over from here, as the API does.
  statement {
    sid       = "SendMail"
    actions   = ["ses:SendEmail", "ses:SendRawEmail"]
    resources = [var.ses_configuration_set_arn, "arn:aws:ses:${local.region}:${local.account_id}:identity/*", local.ses_contact_list_arn]
  }
}

resource "aws_iam_role_policy" "ops" {
  name   = "ops"
  role   = aws_iam_role.ops.id
  policy = data.aws_iam_policy_document.ops.json
}

# --- Functions --------------------------------------------------------------------

resource "aws_lambda_function" "api" {
  function_name                  = "${var.prefix}api"
  role                           = aws_iam_role.api.arn
  package_type                   = "Image"
  image_uri                      = var.image_uri
  architectures                  = ["x86_64"]
  memory_size                    = 1024
  timeout                        = 29
  reserved_concurrent_executions = var.api_reserved_concurrency

  environment {
    variables = {
      APP_ENV    = var.environment
      RELEASE    = "unreleased"
      SSM_PREFIX = "${var.api_parameter_path}/"
      # Where Connect Gmail keeps the refresh token (the API role may put and delete exactly this parameter).
      GMAIL_REFRESH_TOKEN_PARAMETER = local.gmail_refresh_token_parameter
      # Warm pings (Spec 4.5) arrive as non-HTTP events; the Web Adapter forwards them here (api/src/wedding_api/events.py).
      AWS_LWA_PASS_THROUGH_PATH = "/events"
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.api.name
  }

  # The deploy steps set the image and RELEASE for every Release.
  lifecycle {
    ignore_changes = [image_uri, environment[0].variables["RELEASE"]]
  }

  depends_on = [aws_iam_role_policy.api]
}

resource "aws_lambda_function" "ops" {
  function_name                  = "${var.prefix}ops"
  role                           = aws_iam_role.ops.arn
  package_type                   = "Image"
  image_uri                      = var.image_uri
  architectures                  = ["x86_64"]
  memory_size                    = 512
  timeout                        = 300
  reserved_concurrent_executions = var.ops_reserved_concurrency

  image_config {
    command = var.ops_image_command
  }

  environment {
    variables = {
      APP_ENV                       = var.environment
      RELEASE                       = "unreleased"
      SSM_PREFIX                    = "${var.ops_parameter_path}/"
      GMAIL_REFRESH_TOKEN_PARAMETER = local.gmail_refresh_token_parameter
      LINK_HASH_KEY_PARAMETER       = local.link_hash_key_parameter
      # The Web Adapter turns the ops server's 500 into a failed invocation (FunctionError),
      # so a failed command stops the deploy. Ops only: on the API it would turn every
      # 500 into a Lambda error, which CloudFront shows as a 502.
      AWS_LWA_ERROR_STATUS_CODES = "500"
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.ops.name
  }

  lifecycle {
    ignore_changes = [image_uri, environment[0].variables["RELEASE"]]
  }

  depends_on = [aws_iam_role_policy.ops]
}

# CloudFront reaches the API through its Function URL with origin access control, so
# the URL needs AWS_IAM auth and nothing else can call it unsigned.
resource "aws_lambda_function_url" "api" {
  function_name      = aws_lambda_function.api.function_name
  authorization_type = "AWS_IAM"
}

# The scheduler role may invoke the API function and nothing else here (the backup function has its own, modules/backup).
data "aws_iam_policy_document" "scheduler_invoke" {
  statement {
    sid       = "InvokeTheApiForWarmPings"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.api.arn]
  }
}

resource "aws_iam_role_policy" "scheduler_invoke" {
  name   = "invoke-api"
  role   = var.scheduler_role_name
  policy = data.aws_iam_policy_document.scheduler_invoke.json
}

output "api_function_arn" {
  description = "The API function's ARN: what the Hot Periods' warm-ping schedules invoke."
  value       = aws_lambda_function.api.arn
}

output "api_function_name" {
  value = aws_lambda_function.api.function_name
}

output "ops_function_arn" {
  value = aws_lambda_function.ops.arn
}

output "ops_function_name" {
  value = aws_lambda_function.ops.function_name
}

output "api_log_group_name" {
  description = "The API function's log group (the Error Alarms' metric filters read it)."
  value       = aws_cloudwatch_log_group.api.name
}

output "ops_log_group_name" {
  value = aws_cloudwatch_log_group.ops.name
}

output "api_function_url" {
  value = aws_lambda_function_url.api.function_url
}

output "api_role_arn" {
  description = "The API function's role: the only user of the ID Proofs and Health Notes keys."
  value       = aws_iam_role.api.arn
}
