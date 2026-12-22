# The plan role reads configuration to run `tofu plan` on pull requests. It can
# read both state files (plans run with -lock=false) and decrypt them, and it
# cannot read any data: objects, parameters, secrets or log lines.

data "aws_iam_policy_document" "plan_permissions" {
  source_policy_documents = [data.aws_iam_policy_document.guard_common.json]

  statement {
    sid       = "ReadStateFiles"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:ListBucket"]
    resources = [local.state_bucket_arn, "${local.state_bucket_arn}/staging/*", "${local.state_bucket_arn}/production/*"]
  }

  # The state's key provider asks for a new data key every time tofu opens the state, a plan too.
  statement {
    sid       = "DecryptState"
    effect    = "Allow"
    actions   = ["kms:Decrypt", "kms:DescribeKey", "kms:GenerateDataKey"]
    resources = [aws_kms_key.state.arn]
  }

  statement {
    sid           = "NoObjectReads"
    effect        = "Deny"
    actions       = ["s3:GetObject*"]
    not_resources = ["${local.state_bucket_arn}/staging/*", "${local.state_bucket_arn}/production/*"]
  }

  statement {
    sid           = "NoOtherDecryption"
    effect        = "Deny"
    actions       = ["kms:Decrypt"]
    not_resources = [aws_kms_key.state.arn]
  }

  statement {
    sid    = "NoDataReads"
    effect = "Deny"
    actions = [
      "ssm:GetParameter*", "secretsmanager:GetSecretValue",
      "logs:GetLogEvents", "logs:FilterLogEvents", "logs:StartQuery", "logs:StartLiveTail", "logs:GetLogRecord",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "plan" {
  name   = "plan-read-state"
  role   = aws_iam_role.plan.id
  policy = data.aws_iam_policy_document.plan_permissions.json
}

resource "aws_iam_role_policy_attachment" "plan_read" {
  role       = aws_iam_role.plan.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}
