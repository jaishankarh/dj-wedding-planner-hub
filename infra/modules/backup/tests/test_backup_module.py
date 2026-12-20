"""Promises of the backup module (Spec 0.3, #121), read from the HCL.

No AWS: the code is parsed. Run: python -m unittest discover infra/modules/backup/tests
"""

import pathlib
import re
import unittest

import hcl2

MODULES = pathlib.Path(__file__).resolve().parents[2]
INFRA = MODULES.parent
REPO = INFRA.parent


def unquote(value):
    if isinstance(value, str) and len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def clean(node):
    if isinstance(node, dict):
        return {unquote(k): clean(v) for k, v in node.items() if k != "__is_block__"}
    if isinstance(node, list):
        return [clean(v) for v in node]
    return unquote(node)


def load(path: pathlib.Path) -> dict:
    with open(path) as handle:
        return clean(hcl2.load(handle))


def typed(doc: dict, kind: str) -> dict:
    out: dict = {}
    for block in doc.get(kind, []):
        for rtype, named in block.items():
            for name, body in named.items():
                out.setdefault(rtype, {})[name] = body
    return out


BACKUP = load(MODULES / "backup" / "main.tf")
RESOURCES = typed(BACKUP, "resource")
DATA = typed(BACKUP, "data")
STACK = load(MODULES / "stack" / "main.tf")
APP = load(MODULES / "app" / "main.tf")


def resource(kind: str, name: str = "this") -> dict:
    return RESOURCES[kind][name]


def statements(document: dict) -> list:
    return document.get("statement", [])


def module_call(doc: dict, name: str) -> dict:
    for block in doc.get("module", []):
        if name in block:
            return block[name]
    raise AssertionError(f"module {name} not called")


def flat(value) -> str:
    return str(value)


class Bucket(unittest.TestCase):
    def test_object_lock_is_on_in_governance_mode_with_the_lock_days_as_default(self):
        self.assertIs(resource("aws_s3_bucket", "backups")["object_lock_enabled"], True)
        rule = resource("aws_s3_bucket_object_lock_configuration", "backups")["rule"][0]
        retention = rule["default_retention"][0]
        self.assertEqual(retention["mode"], "GOVERNANCE")
        self.assertEqual(retention["days"], "${var.lock_days}")

    def test_versioned_encrypted_and_private(self):
        versioning = resource("aws_s3_bucket_versioning", "backups")["versioning_configuration"][0]
        self.assertEqual(versioning["status"], "Enabled")
        sse = resource("aws_s3_bucket_server_side_encryption_configuration", "backups")["rule"][0]
        self.assertEqual(sse["apply_server_side_encryption_by_default"][0]["sse_algorithm"], "AES256")
        block = resource("aws_s3_bucket_public_access_block", "backups")
        for key in ("block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"):
            self.assertIs(block[key], True, key)

    def test_backups_expire_after_the_retention_days(self):
        rule = resource("aws_s3_bucket_lifecycle_configuration", "backups")["rule"][0]
        self.assertEqual(rule["status"], "Enabled")
        self.assertEqual(rule["filter"][0]["prefix"], "${local.backup_prefix}")
        self.assertEqual(rule["expiration"][0]["days"], "${var.retention_days}")

    def test_only_tls_reaches_the_bucket(self):
        policy = DATA["aws_iam_policy_document"]["bucket"]
        deny = [s for s in statements(policy) if s.get("effect") == "Deny"]
        self.assertTrue(any(
            c["variable"] == "aws:SecureTransport" and c["values"] == ["false"]
            for s in deny for c in s.get("condition", [])
        ))
        self.assertEqual(resource("aws_s3_bucket_policy", "backups")["policy"],
                         "${data.aws_iam_policy_document.bucket.json}")

    def test_lock_and_retention_are_checked(self):
        variables = {k: v for block in BACKUP["variable"] for k, v in block.items()}
        self.assertIn("validation", variables["lock_days"])
        self.assertIn("validation", variables["retention_days"])


class FunctionRole(unittest.TestCase):
    def setUp(self):
        self.policy = DATA["aws_iam_policy_document"]["function"]

    def test_reads_exactly_its_one_parameter(self):
        ssm = [s for s in statements(self.policy) if any(a.startswith("ssm:") for a in s["actions"])]
        self.assertEqual(len(ssm), 1)
        self.assertEqual(ssm[0]["actions"], ["ssm:GetParameter"])
        self.assertEqual(ssm[0]["resources"], ["${local.ssm_arn}${var.parameter_name}"])

    def test_writes_only_under_the_backup_prefix(self):
        s3 = [s for s in statements(self.policy) if any(a.startswith("s3:") for a in s["actions"])]
        self.assertEqual(len(s3), 1)
        self.assertNotIn("s3:GetObject", s3[0]["actions"])
        self.assertNotIn("s3:DeleteObject", s3[0]["actions"])
        self.assertIn("s3:PutObject", s3[0]["actions"])
        self.assertEqual(s3[0]["resources"], ["${aws_s3_bucket.backups.arn}/${local.backup_prefix}*"])

    def test_nothing_else_but_its_own_logs(self):
        services = {a.split(":")[0] for s in statements(self.policy) for a in s["actions"]}
        self.assertEqual(services, {"ssm", "s3", "logs"})

    def test_carries_the_stacks_permissions_boundary(self):
        self.assertEqual(resource("aws_iam_role", "function")["permissions_boundary"], "${var.permissions_boundary_arn}")

    def test_the_function_reads_the_parameter_and_writes_to_the_bucket(self):
        function = resource("aws_lambda_function", "backup")
        env = function["environment"][0]["variables"]
        self.assertEqual(env["DATABASE_URL_PARAM"], "${var.parameter_name}")
        self.assertEqual(env["BACKUP_BUCKET"], "${aws_s3_bucket.backups.id}")
        self.assertEqual(env["BACKUP_SCHEMAS"], "${var.schemas}")
        self.assertNotIn("DATABASE_URL", env)
        self.assertEqual(function["function_name"], "${var.prefix}backup")
        # The deploy owns the image and RELEASE, as for the API function.
        self.assertIn("image_uri", flat(function["lifecycle"][0]["ignore_changes"]))


class Schedule(unittest.TestCase):
    def test_runs_in_the_stacks_schedule_group_with_retries(self):
        schedule = resource("aws_scheduler_schedule", "backup")
        self.assertEqual(schedule["group_name"], "${var.schedule_group}")
        self.assertEqual(schedule["schedule_expression"], "${var.schedule_expression}")
        target = schedule["target"][0]
        self.assertEqual(target["arn"], "${aws_lambda_function.backup.arn}")
        self.assertEqual(target["retry_policy"][0]["maximum_retry_attempts"], 2)

    def test_the_scheduler_role_may_invoke_only_this_function(self):
        policy = DATA["aws_iam_policy_document"]["scheduler_invoke"]
        self.assertEqual(len(statements(policy)), 1)
        self.assertEqual(statements(policy)[0]["actions"], ["lambda:InvokeFunction"])
        self.assertEqual(statements(policy)[0]["resources"], ["${aws_lambda_function.backup.arn}"])
        self.assertEqual(resource("aws_iam_role_policy", "scheduler_invoke")["role"], "${var.scheduler_role_name}")


class Alarms(unittest.TestCase):
    def test_a_failed_backup_alarms_on_the_alerts_topic(self):
        alarm = resource("aws_cloudwatch_metric_alarm", "backup_failed")
        self.assertEqual(alarm["metric_name"], "Errors")
        self.assertEqual(alarm["alarm_actions"], ["${var.alerts_topic_arn}"])
        self.assertEqual(alarm["treat_missing_data"], "notBreaching")
        self.assertIn("${var.environment}", alarm["alarm_description"])

    def test_no_backup_for_three_hours_alarms_on_the_alerts_topic(self):
        alarm = resource("aws_cloudwatch_metric_alarm", "backup_missing")
        self.assertEqual(alarm["metric_name"], "Invocations")
        self.assertEqual(alarm["period"], 10800)
        self.assertEqual(alarm["comparison_operator"], "LessThanThreshold")
        self.assertEqual(alarm["treat_missing_data"], "breaching")
        self.assertEqual(alarm["alarm_actions"], ["${var.alerts_topic_arn}"])
        self.assertIn("${var.environment}", alarm["alarm_description"])

    def test_alarm_names_follow_the_stack_convention(self):
        for name in ("backup_failed", "backup_missing"):
            self.assertTrue(resource("aws_cloudwatch_metric_alarm", name)["alarm_name"].startswith("${var.prefix}"))


class AlertsTopic(unittest.TestCase):
    def test_one_topic_per_stack_with_an_email_subscription_per_address(self):
        alerts = typed(load(MODULES / "alerts" / "main.tf"), "resource")
        self.assertEqual(alerts["aws_sns_topic"]["this"]["name"], "${var.prefix}alerts")
        subscription = alerts["aws_sns_topic_subscription"]["email"]
        self.assertEqual(subscription["protocol"], "email")
        self.assertIn("var.emails", flat(subscription["for_each"]))

    def test_addresses_come_from_the_root_variable_never_the_repo(self):
        email = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}")
        for path in INFRA.rglob("*.tf"):
            text = path.read_text()
            for found in email.findall(text):
                self.assertTrue(found.endswith(("example.com", "amazonaws.com")), f"{found} in {path}")
        for root in ("staging", "production"):
            stack = module_call(load(INFRA / root / "main.tf"), "stack")
            self.assertEqual(stack["alert_emails"], "${var.alert_emails}")


class Stacks(unittest.TestCase):
    def test_both_stacks_instantiate_the_module_through_the_stack(self):
        backup = module_call(STACK, "backup")
        self.assertEqual(backup["source"], "../backup")
        self.assertEqual(backup["alerts_topic_arn"], "${module.alerts.topic_arn}")
        self.assertEqual(backup["schedule_group"], "${module.scheduler.schedule_group}")
        self.assertEqual(backup["scheduler_role_name"], "${module.scheduler.role_name}")
        self.assertEqual(backup["parameter_name"], "${module.parameters.backup_url}")
        self.assertEqual(backup["permissions_boundary_arn"], "${local.permissions_boundary_arn}")

    def test_the_function_runs_its_own_image_from_its_own_repository(self):
        """#122: the deploy runner builds ops/db-backup per Release into wedding-<env>-backup
        (deploy_runner.REGISTRY_TARGETS) and passes it as backup_image_uri for the first creation."""
        self.assertEqual(module_call(STACK, "backup")["image_uri"], "${var.backup_image_uri}")
        registry = module_call(STACK, "backup_registry")
        self.assertEqual(registry["source"], "../registry")
        self.assertEqual(registry["name"], "${local.prefix}backup")
        for root in ("staging", "production"):
            doc = load(INFRA / root / "main.tf")
            self.assertEqual(module_call(doc, "stack")["backup_image_uri"], "${var.backup_image_uri}")
            self.assertIn("backup_ecr_repository", (INFRA / root / "main.tf").read_text())
        runner = (REPO / "api" / "src" / "wedding_api" / "deploy_runner.py").read_text()
        self.assertIn('"module.stack.module.backup_registry"', runner)

    def test_production_keeps_30_days_and_locks_7(self):
        stack = module_call(load(INFRA / "production" / "main.tf"), "stack")
        self.assertEqual(stack["backup_schedule"], "rate(1 hour)")
        self.assertEqual(stack["backup_retention_days"], 30)
        self.assertEqual(stack["backup_lock_days"], 7)

    def test_staging_keeps_7_days_and_locks_1(self):
        stack = module_call(load(INFRA / "staging" / "main.tf"), "stack")
        self.assertEqual(stack["backup_schedule"], "rate(1 hour)")
        self.assertEqual(stack["backup_retention_days"], 7)
        self.assertEqual(stack["backup_lock_days"], 1)

    def test_the_stacks_name_the_backup_bucket_and_function(self):
        for root in ("staging", "production"):
            text = (INFRA / root / "main.tf").read_text()
            for output in ("backup_bucket", "backup_function", "alerts_topic"):
                self.assertIn(f"{output} ", text, f"{root} output {output}")


class Parameters(unittest.TestCase):
    def setUp(self):
        self.parameters = typed(load(MODULES / "parameters" / "main.tf"), "resource").get("aws_ssm_parameter", {})
        self.outputs = {k: v for block in load(MODULES / "parameters" / "main.tf")["output"] for k, v in block.items()}

    def test_the_credential_is_one_level_below_the_prefix_and_entered_by_hand(self):
        self.assertEqual(self.outputs["backup_url"]["value"], "${local.prefix}/backup/database-url")
        self.assertIn("${local.prefix}/backup/database-url", flat(self.outputs["entered_by_hand"]["value"]))

    def test_no_secure_string_is_created(self):
        for name, body in self.parameters.items():
            self.assertNotEqual(body["type"], "SecureString", name)
        for path in INFRA.rglob("*.tf"):
            self.assertNotIn("SecureString\"", path.read_text().replace("SecureString,", ""), path)

    def test_the_api_and_ops_roles_are_denied_the_backup_credential(self):
        docs = typed(APP, "data")["aws_iam_policy_document"]
        for role in ("api", "ops"):
            denied = [s for s in statements(docs[role]) if s.get("effect") == "Deny"]
            resources = [r for s in denied if "ssm:*" in s["actions"] for r in s["resources"]]
            self.assertIn("${local.ssm_arn}${var.backup_parameter_path}", resources, role)
            self.assertIn("${local.ssm_arn}${var.backup_parameter_path}/*", resources, role)
        self.assertEqual(module_call(STACK, "app")["backup_parameter_path"], "${module.parameters.backup_path}")


class NoSam(unittest.TestCase):
    def test_the_sam_template_is_gone_and_nothing_names_sam(self):
        self.assertFalse((REPO / "ops" / "db-backup" / "template.yaml").exists())
        for path in [*(REPO / "ops").rglob("*"), *INFRA.rglob("*.tf"), *(REPO / ".github").rglob("*.yml")]:
            if path.is_file() and path.suffix in (".py", ".md", ".tf", ".yml", ".sh", ".txt", "") and "tests" not in path.parts:
                text = path.read_text(errors="ignore")
                self.assertNotIn("sam deploy", text, path)
                self.assertNotIn("AWS::Serverless", text, path)


if __name__ == "__main__":
    unittest.main()
