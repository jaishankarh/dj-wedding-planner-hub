"""Promises of the alarms module (Spec 0.2, #151; ADR-021), read from the HCL. No AWS.

Run: python -m unittest discover infra/modules/alarms/tests
(api/tests/test_alarm_filters.py proves the metric filter patterns against real log lines.)
"""

import json
import pathlib
import re
import unittest

import hcl2

INFRA = pathlib.Path(__file__).resolve().parents[3]
MODULE = INFRA / "modules" / "alarms"
REPO = INFRA.parent


def load(path: pathlib.Path) -> dict:
    with open(path) as handle:
        return hcl2.load(handle)


def unquote(value):
    return value.strip('"') if isinstance(value, str) else value


def resources(doc: dict, kind: str) -> dict:
    found = {}
    for block in doc.get("resource", []):
        for key, kinds in block.items():
            if unquote(key) == kind:
                found.update({unquote(k): v for k, v in kinds.items()})
    return found


DOC = load(MODULE / "main.tf")
SOURCE = (MODULE / "main.tf").read_text()
FILTERS = {k: v for k, v in json.loads((MODULE / "filters.json").read_text()).items() if not k.startswith("_")}


class Topic(unittest.TestCase):
    def test_one_topic_named_for_the_environment_and_exported(self):
        topics = resources(DOC, "aws_sns_topic")
        self.assertEqual(list(topics), ["alarms"])
        self.assertEqual(unquote(topics["alarms"]["name"]), "${var.prefix}alarms")
        self.assertIn('output "topic_arn"', SOURCE)

    def test_subscriptions_are_emails_counted_from_the_recipients_variable(self):
        subscription = resources(DOC, "aws_sns_topic_subscription")["email"]
        self.assertEqual(unquote(subscription["protocol"]), "email")
        self.assertIn("local.addresses", subscription["count"])
        self.assertIn("local.addresses[count.index]", subscription["endpoint"])

    def test_no_recipients_still_applies(self):
        recipients = next(v for v in DOC["variable"] if '"recipients"' in v)['"recipients"']
        self.assertEqual(recipients["default"], '""', "an empty default: a stack with no recipients applies")
        self.assertIn(recipients["sensitive"], (True, "${true}"), "addresses never print in a plan")

    def test_no_email_address_is_committed_anywhere_in_infra(self):
        offenders = []
        for path in INFRA.rglob("*"):
            if path.suffix in (".tf", ".json", ".tfvars", ".md") and path.is_file() and ".terraform" not in path.parts:
                for found in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", path.read_text()):
                    if not found.endswith((".invalid", "@example.com", "@example.org")):
                        offenders.append(f"{path.relative_to(INFRA)}: {found}")
        self.assertEqual(offenders, [])


class MetricFilters(unittest.TestCase):
    def test_each_pattern_comes_from_the_shared_file_and_reads_the_api_log_group(self):
        filters = resources(DOC, "aws_cloudwatch_log_metric_filter")
        self.assertEqual(set(filters), set(FILTERS))
        for name, body in filters.items():
            self.assertEqual(unquote(body["pattern"]), f"${{local.filters.{name}}}")
            self.assertEqual(unquote(body["log_group_name"]), "${var.api_log_group_name}")
            self.assertEqual(unquote(body["metric_transformation"][0]["value"]), "1")


class Alarms(unittest.TestCase):
    def test_log_alarms_thresholds_in_five_minutes(self):
        wanted = {"api_errors": 5, "email_send_failed": 1, "client_errors": 10}
        for key, threshold in wanted.items():
            block = re.search(rf"\b{key} = \{{(.*?)\n    \}}", SOURCE, re.S).group(1)
            self.assertIn(f"threshold   = {threshold}\n", block, key)
        alarm = resources(DOC, "aws_cloudwatch_metric_alarm")["log"]
        self.assertEqual(alarm["period"], 300)
        self.assertEqual(alarm["evaluation_periods"], 1)
        self.assertEqual(unquote(alarm["statistic"]), "Sum")
        self.assertEqual(unquote(alarm["comparison_operator"]), "GreaterThanOrEqualToThreshold")
        self.assertEqual(unquote(alarm["treat_missing_data"]), "notBreaching")
        self.assertIn("aws_sns_topic.alarms.arn", alarm["alarm_actions"][0])

    def test_alarm_names_are_unique_and_prefixed(self):
        names = re.findall(r'^\s+name\s+= "([a-z-]+)"$', SOURCE, re.M)
        names += [f"{key}-lambda-errors" for key in ("api", "ops")] + [f"{key}-lambda-throttles" for key in ("api", "ops")]
        self.assertEqual(len(names), len(set(names)), names)
        self.assertIn('"${key}-lambda-errors"', SOURCE)
        self.assertIn('"${key}-lambda-throttles"', SOURCE)

    def test_every_function_gets_an_errors_and_a_throttles_alarm_at_one_in_five_minutes(self):
        alarm = resources(DOC, "aws_cloudwatch_metric_alarm")["lambda"]
        self.assertIn("var.function_names", SOURCE.split("lambda_alarms")[1])
        self.assertEqual(unquote(alarm["namespace"]), "AWS/Lambda")
        self.assertEqual((alarm["period"], alarm["evaluation_periods"], alarm["threshold"]), (300, 1, 1))
        self.assertIn('metric        = "Errors"', SOURCE)
        self.assertIn('metric        = "Throttles"', SOURCE)
        self.assertIn("aws_sns_topic.alarms.arn", alarm["alarm_actions"][0])

    def test_each_description_names_a_saved_query_that_exists(self):
        queries = {unquote(body["name"]) for body in resources(DOC, "aws_cloudwatch_query_definition").values()}
        names = dict(re.findall(r'(\w+)\s*= "\$\{var\.prefix\}([^"]+)"', SOURCE.split("query_names = {")[1].split("\n  }")[0]))
        self.assertEqual(len(names), 4)
        alarm_text = SOURCE.split("log_alarms = {")[1].split("resource \"aws_sns_topic\"")[0]
        referenced = set(re.findall(r"local\.query_names\.(\w+)", alarm_text))
        self.assertTrue(referenced and referenced <= set(names), referenced)
        self.assertEqual(len(queries), 4)


class SavedQueries(unittest.TestCase):
    def test_the_four_runbook_queries_exist_on_the_right_log_groups(self):
        queries = resources(DOC, "aws_cloudwatch_query_definition")
        self.assertEqual(set(queries), {"errors_by_route", "request_id", "refused_permissions", "client_errors_screen"})
        text = " ".join(q["query_string"] for q in queries.values())
        for event in ("request", "permission refused", "client error"):
            self.assertIn(f'event = \\"{event}\\"' if '\\"' in text else f'event = "{event}"', text)
        self.assertIn("request_id like", queries["request_id"]["query_string"])
        self.assertIn("by screen, release", queries["client_errors_screen"]["query_string"])


class Wiring(unittest.TestCase):
    def test_both_stacks_get_the_module_and_pass_recipients_through(self):
        stack = (INFRA / "modules" / "stack" / "main.tf").read_text()
        self.assertIn('source             = "../alarms"', stack)
        self.assertIn("recipients         = var.alarm_recipients", stack)
        self.assertIn("api = module.app.api_function_name", stack)
        self.assertIn("ops = module.app.ops_function_name", stack)
        for env in ("staging", "production"):
            root = (INFRA / env / "main.tf").read_text()
            self.assertIn("alarm_recipients         = var.alarm_recipients", root)
            self.assertRegex(root, r'variable "alarm_recipients" \{[^}]*default\s+= ""')

    def test_the_deploy_workflows_and_the_plan_pass_recipients_from_secrets(self):
        wanted = {
            "deploy-staging.yml": "ALARM_RECIPIENTS_STAGING",
            "deploy-branch-staging.yml": "ALARM_RECIPIENTS_STAGING",
            "deploy-production.yml": "ALARM_RECIPIENTS_PRODUCTION",
        }
        for name, secret in wanted.items():
            text = (REPO / ".github" / "workflows" / name).read_text()
            self.assertIn(f"TF_VAR_alarm_recipients: ${{{{ secrets.{secret} }}}}", text, name)
        ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
        self.assertIn("secrets.ALARM_RECIPIENTS_STAGING", ci)
        self.assertIn("secrets.ALARM_RECIPIENTS_PRODUCTION", ci)


if __name__ == "__main__":
    unittest.main()
