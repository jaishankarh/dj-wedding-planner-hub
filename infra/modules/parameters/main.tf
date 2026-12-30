# SSM Parameter Store names under /wedding/<environment>/ (ADR-020). Values that are
# not secret come from the stack. SecureStrings are never created here, so no secret
# reaches code or state: the builder enters them by hand (#68).
#
# The API reads every parameter directly under /wedding/<environment>/ at cold start
# (api/src/wedding_api/settings.py: the last path segment names the setting). The ops
# function reads only /wedding/<environment>/ops/, so the migrator credential is never
# readable by the API function. The backup credential is under /wedding/<environment>/backup/,
# readable by the backup function alone (Spec 0.3).

variable "environment" {
  type = string
}

variable "private_bucket" {
  type = string
}

variable "public_bucket" {
  type = string
}

variable "email_from_domain" {
  description = "Domain mail is sent from: the wedding domain, else the placeholder email.invalid (SES then refuses every send)."
  type        = string
}

variable "ses_configuration_set" {
  description = "The environment's SES configuration set (modules/email)."
  type        = string
}

variable "id_proofs_key_arn" {
  type = string
}

variable "health_notes_key_arn" {
  type = string
}

variable "schedule_group" {
  description = "The EventBridge Scheduler group the Hot Periods' warm-ping schedules live in (modules/scheduler)."
  type        = string
}

variable "scheduler_role_arn" {
  description = "The role Scheduler assumes to invoke the API function; the API passes it to each schedule."
  type        = string
}

variable "warm_ping_target_arn" {
  description = "The API function's ARN: what each warm-ping schedule invokes."
  type        = string
}

variable "inbound_mail_bucket" {
  description = "The bucket SES stores received mail in (modules/inbound_mail)."
  type        = string
}

variable "reply_to_domain" {
  description = "The domain this environment receives mail on, named in Reply-To (<domain>, staging.<domain>); null without a domain."
  type        = string
  default     = null
}

variable "app_origin" {
  description = "The app's public origin: https://<domain> (staging.<domain>), else the cloudfront.net name."
  type        = string
}

variable "docs_origin" {
  description = "The docs site's origin: https://docs.<site host>, else the placeholder https://docs.invalid."
  type        = string
}

variable "cookie_domain" {
  description = "This environment's site host (<domain>, staging.<domain>), so the Docs Pass cookie reaches its docs host and never the other environment's; null without a domain."
  type        = string
  default     = null
}

locals {
  prefix = "/wedding/${var.environment}"
}

resource "aws_ssm_parameter" "private_bucket" {
  name  = "${local.prefix}/private-bucket"
  type  = "String"
  value = var.private_bucket
}

resource "aws_ssm_parameter" "public_bucket" {
  name  = "${local.prefix}/public-bucket"
  type  = "String"
  value = var.public_bucket
}

# With EMAIL_PROVIDER=aws the API refuses to start without it, so it is always written. The ops
# function reads its own copy under ops/ for the Email Queue worker (Spec 4.5).
resource "aws_ssm_parameter" "email_from_domain" {
  for_each = toset([local.prefix, "${local.prefix}/ops"])
  name     = "${each.value}/email-from-domain"
  type     = "String"
  value    = var.email_from_domain
}

# The SES configuration set (Spec 4.5, #192): every send names it, so SES publishes its delivery, bounce
# and complaint events. Read by the API and, for the Email Queue worker, the ops function.
resource "aws_ssm_parameter" "ses_configuration_set" {
  for_each = toset([local.prefix, "${local.prefix}/ops"])
  name     = "${each.value}/ses-configuration-set"
  type     = "String"
  value    = var.ses_configuration_set
}

# The ID Proofs and Health Notes keys (#158): with the AWS storage and sealed data providers
# the API refuses to start without them. ARNs are not secret; using a key needs its key policy.
resource "aws_ssm_parameter" "id_proofs_key_arn" {
  name  = "${local.prefix}/id-proofs-key-arn"
  type  = "String"
  value = var.id_proofs_key_arn
}

resource "aws_ssm_parameter" "health_notes_key_arn" {
  name  = "${local.prefix}/health-notes-key-arn"
  type  = "String"
  value = var.health_notes_key_arn
}

# The Hot Periods' warm pings (Spec 4.5, #185): with the AWS scheduler provider the API refuses to
# start without all three. None is secret; the API may create schedules only in this group, only
# named hot-period-*, and pass only this role (modules/app).
resource "aws_ssm_parameter" "schedule_group" {
  name  = "${local.prefix}/schedule-group"
  type  = "String"
  value = var.schedule_group
}

resource "aws_ssm_parameter" "scheduler_role_arn" {
  name  = "${local.prefix}/scheduler-role-arn"
  type  = "String"
  value = var.scheduler_role_arn
}

resource "aws_ssm_parameter" "warm_ping_target_arn" {
  name  = "${local.prefix}/warm-ping-target-arn"
  type  = "String"
  value = var.warm_ping_target_arn
}

# Receiving on the wedding domain (Spec 5.3, #289). The API and the queue worker (ops) set
# Reply-To: rsvp@<reply-to-domain>; the `triage-inbound` job reads the raw mail and puts a Reply's
# attachments in the private bucket.
resource "aws_ssm_parameter" "reply_to_domain" {
  for_each = var.reply_to_domain == null ? toset([]) : toset([local.prefix, "${local.prefix}/ops"])
  name     = "${each.value}/reply-to-domain"
  type     = "String"
  value    = var.reply_to_domain
}

resource "aws_ssm_parameter" "ops_inbound_mail_bucket" {
  name  = "${local.prefix}/ops/inbound-mail-bucket"
  type  = "String"
  value = var.inbound_mail_bucket
}

resource "aws_ssm_parameter" "ops_private_bucket" {
  name  = "${local.prefix}/ops/private-bucket"
  type  = "String"
  value = var.private_bucket
}

# How the bootstrap learns this stack can receive (infra/bootstrap/inbound.tf): nothing secret is
# ever put under this path, which the functions don't read.
resource "aws_ssm_parameter" "inbound_mail_marker" {
  name  = "${local.prefix}/inbound-mail/bucket"
  type  = "String"
  value = var.inbound_mail_bucket
}

# The API refuses to start without these two (settings.py). Only the stack knows them,
# so it writes them: they are never entered by hand (#106).
resource "aws_ssm_parameter" "app_origin" {
  name  = "${local.prefix}/app-origin"
  type  = "String"
  value = var.app_origin
}

# The Email Queue worker's copy (Spec 4.5): Bulk emails hold Household Links and card addresses on it.
resource "aws_ssm_parameter" "ops_app_origin" {
  name  = "${local.prefix}/ops/app-origin"
  type  = "String"
  value = var.app_origin
}

resource "aws_ssm_parameter" "docs_origin" {
  name  = "${local.prefix}/docs-origin"
  type  = "String"
  value = var.docs_origin
}

resource "aws_ssm_parameter" "docs_cookie_domain" {
  count = var.cookie_domain == null ? 0 : 1
  name  = "${local.prefix}/docs-cookie-domain"
  type  = "String"
  value = var.cookie_domain
}

# Google Cloud Translation (Spec 4.2, #166). The project id is not secret: written here with the
# placeholder "unset" (the API then starts and every translation waits, so Guests see English) and
# set by hand once the Google Cloud project exists; OpenTofu never overwrites it. The ops function
# reads its own copy under ops/ for the catalogue sync. The service account key is a SecureString
# entered by hand under both paths and never declared here, so it never reaches code or state.
resource "aws_ssm_parameter" "google_project_id" {
  for_each = toset([local.prefix, "${local.prefix}/ops"])
  name     = "${each.value}/google-project-id"
  type     = "String"
  value    = "unset"

  lifecycle {
    ignore_changes = [value]
  }
}

# Google place search (Spec 6.1, #301). The Google Maps Platform API key is written here with the
# placeholder "unset" (the API then starts and place search says it is unavailable) and replaced by
# hand once the key exists, as a SecureString (the human-only setup ticket). OpenTofu never overwrites
# the value or the type the person chose. Read by the API only (the ops function never searches places).
resource "aws_ssm_parameter" "google_maps_key" {
  name  = "${local.prefix}/google-maps-key"
  type  = "String"
  value = "unset"

  lifecycle {
    ignore_changes = [value, type]
  }
}

# Bill Reading (Spec 7.2, #256; ADR-025): Bedrock's India inference profile id (in.anthropic.…),
# not secret. Written with the placeholder "unset" (the API starts and every bill waits for entry by
# hand) and set by hand once Claude is enabled on the India profile (#258); never overwritten here.
resource "aws_ssm_parameter" "bill_reader_profile_id" {
  name  = "${local.prefix}/bill-reader-profile-id"
  type  = "String"
  value = "unset"

  lifecycle {
    ignore_changes = [value]
  }
}

# Headcount suggestions (Spec 6c.1, #310; ADR-018): the Claude model's id, its India inference profile
# id (in.<model id>) and, only to allow a fallback outside India, a global profile id (global.anthropic.…).
# None is secret. Written with the placeholder "unset" (only the baseline shows) and set by hand (#312);
# never overwritten here. The fallback one is also the IAM switch (modules/app): the API may call that
# profile only once it is set and the stack is applied again.
resource "aws_ssm_parameter" "headcount" {
  for_each = toset(["headcount-model-id", "headcount-profile-id", "headcount-fallback-profile-id"])
  name     = "${local.prefix}/${each.value}"
  type     = "String"
  value    = "unset"

  lifecycle {
    ignore_changes = [value]
  }
}

output "headcount_fallback_profile_id" {
  description = "The value a person has entered (`unset` until then): modules/app grants the fallback only when it names a global profile."
  value       = nonsensitive(aws_ssm_parameter.headcount["headcount-fallback-profile-id"].value)
}

output "api_path" {
  description = "Path the API function reads (non-recursive)."
  value       = local.prefix
}

output "ops_path" {
  description = "Path the ops function reads (non-recursive)."
  value       = "${local.prefix}/ops"
}

output "backup_path" {
  description = "Path of the backup credential, readable by the backup function alone (modules/backup)."
  value       = "${local.prefix}/backup"
}

output "backup_url" {
  description = "The backup role's session-pooler URL (SecureString, entered by hand)."
  value       = "${local.prefix}/backup/database-url"
}

output "entered_by_hand" {
  description = "Parameters the builder enters in SSM (#68, getting-started); never in code or state. The API won't start without them."
  value = {
    app_url            = "${local.prefix}/database-url"
    migrator_url       = "${local.prefix}/ops/migrator-database-url"
    docs_pass_key      = "${local.prefix}/docs-pass-key (SecureString, 32+ characters, different in each environment)"
    code_hash_key      = "${local.prefix}/code-hash-key (SecureString, 32+ characters, never reused)"
    link_hash_key      = "${local.prefix}/link-hash-key (SecureString, 32+ characters, not the code hash key, never changed once links are sent)"
    super_admin        = "${local.prefix}/super-admin-email and super-admin-name, and again under ${local.prefix}/ops/"
    backup_url         = "${local.prefix}/backup/database-url (SecureString: the wedding_backup role's session pooler URL, port 5432)"
    staging_mailboxes  = "staging only: ${local.prefix}/family-mailbox and email-allow-list, and again under ${local.prefix}/ops/"
    gmail_oauth        = "optional, once the Google Cloud OAuth client exists (#194): ${local.prefix}/google-oauth-client-id and google-oauth-client-secret (SecureString), both or neither, and both again under ${local.prefix}/ops/. The refresh token is written by Connect Gmail, never by hand"
    google_maps        = "${local.prefix}/google-maps-key (SecureString: the Google Maps Platform API key, replacing the placeholder unset; the API path only)"
    bill_reading       = "${local.prefix}/bill-reader-profile-id (replace the placeholder unset with the India inference profile id, in.anthropic.…)"
    headcount_ai       = "${local.prefix}/headcount-model-id (anthropic.…) and headcount-profile-id (in.anthropic.…), replacing unset; headcount-fallback-profile-id (global.anthropic.…) only to allow a fallback outside India"
    google_translation = "${local.prefix}/google-project-id (replace the placeholder unset) and google-translation-key (SecureString: the service account's JSON key), and both again under ${local.prefix}/ops/"
  }
}

output "cookie_domain" {
  value = var.cookie_domain
}

output "email_from_domain" {
  value = var.email_from_domain
}
