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
    def test_no_topic_of_its_own_alarms_publish_to_the_alerts_topic_passed_in(self):
        self.assertEqual(resources(DOC, "aws_sns_topic"), {})
        self.assertEqual(resources(DOC, "aws_sns_topic_subscription"), {})
        self.assertIn('variable "alerts_topic_arn"', SOURCE)
        for kind in ("log", "lambda"):
            alarm = resources(DOC, "aws_cloudwatch_metric_alarm")[kind]
            self.assertIn("var.alerts_topic_arn", alarm["alarm_actions"][0])

    def test_no_recipients_variable_or_second_topic_output(self):
        self.assertNotIn("recipients", SOURCE)
        self.assertNotIn('output "topic_arn"', SOURCE)

    def test_no_email_address_is_committed_anywhere_in_infra(self):
        offenders = []
        for path in INFRA.rglob("*"):
            if path.suffix in (".tf", ".json", ".tfvars", ".md") and path.is_file() and ".terraform" not in path.parts:
                for found in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", path.read_text()):
                    if not found.endswith((".invalid", "@example.com", "@example.org")):
                        offenders.append(f"{path.relative_to(INFRA)}: {found}")
        self.assertEqual(offenders, [])


class MetricFilters(unittest.TestCase):
    def test_each_pattern_comes_from_the_shared_file_and_reads_the_right_log_group(self):
        api, ops = "${var.api_log_group_name}", "${var.ops_log_group_name}"
        # resource -> (pattern in filters.json, log group)
        wanted = {
            "api_errors": ("api_errors", api),
            "client_errors": ("client_errors", api),
            "email_send_failed": ("email_send_failed", api),
            # The queue worker and SES's Reject events log to the ops function's group (#192).
            "email_send_failed_ops": ("email_send_failed", ops),
        }
        filters = resources(DOC, "aws_cloudwatch_log_metric_filter")
        self.assertEqual(set(filters), set(wanted))
        self.assertEqual({pattern for pattern, _ in wanted.values()}, set(FILTERS))
        for name, body in filters.items():
            pattern, group = wanted[name]
            self.assertEqual(unquote(body["pattern"]), f"${{local.filters.{pattern}}}")
            self.assertEqual(unquote(body["log_group_name"]), group)
            self.assertEqual(unquote(body["metric_transformation"][0]["value"]), "1")

    def test_both_failed_send_filters_feed_the_one_alarm_and_it_waits_for_them(self):
        filters = resources(DOC, "aws_cloudwatch_log_metric_filter")
        metrics = {filters[n]["metric_transformation"][0]["name"] for n in ("email_send_failed", "email_send_failed_ops")}
        self.assertEqual(len(metrics), 1)
        self.assertIn("aws_cloudwatch_log_metric_filter.email_send_failed_ops", SOURCE.split('resource "aws_cloudwatch_metric_alarm" "log"')[1])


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
        self.assertIn("var.alerts_topic_arn", alarm["alarm_actions"][0])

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
        self.assertIn("var.alerts_topic_arn", alarm["alarm_actions"][0])

    def test_each_description_names_a_saved_query_that_exists(self):
        queries = {unquote(body["name"]) for body in resources(DOC, "aws_cloudwatch_query_definition").values()}
        names = dict(re.findall(r'(\w+)\s*= "\$\{var\.prefix\}([^"]+)"', SOURCE.split("query_names = {")[1].split("\n  }")[0]))
        self.assertEqual(len(names), 4)
        alarm_text = SOURCE.split("log_alarms = {")[1].split("lambda_alarms")[0]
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
    def test_the_stack_passes_the_alerts_topic_and_every_function(self):
        stack = (INFRA / "modules" / "stack" / "main.tf").read_text()
        self.assertIn('source             = "../alarms"', stack)
        self.assertIn("alerts_topic_arn   = module.alerts.topic_arn", stack)
        self.assertIn("api = module.app.api_function_name", stack)
        self.assertIn("ops = module.app.ops_function_name", stack)
        self.assertNotIn("alarm_recipients", stack)

    def test_no_second_recipient_list_anywhere(self):
        files = [REPO / ".github" / "workflows" / n for n in ("ci.yml", "deploy-staging.yml", "deploy-branch-staging.yml", "deploy-production.yml")]
        files += [INFRA / env / "main.tf" for env in ("staging", "production")]
        for path in files:
            text = path.read_text()
            self.assertNotIn("alarm_recipients", text, path.name)
            self.assertNotIn("ALARM_RECIPIENTS", text, path.name)

    def test_the_plan_gets_the_alert_emails_so_it_shows_no_subscription_change(self):
        ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
        self.assertIn("TF_VAR_alert_emails: ${{ vars.ALERT_EMAILS }}", ci)


class NewFunctions(unittest.TestCase):
    """A function added to the map gets its alarms with no other change (for_each, not api/ops)."""

    def test_the_lambda_alarms_are_generated_from_the_function_map(self):
        self.assertNotRegex(SOURCE.split("lambda_alarms = ")[1].split("resource ")[0], r'"(api|ops)-')
        alarm = resources(DOC, "aws_cloudwatch_metric_alarm")["lambda"]
        self.assertEqual(alarm["for_each"], "${local.lambda_alarms}")
        generated = simulate({"api": "f-api", "ops": "f-ops", "reports": "f-reports"})
        self.assertEqual(
            sorted(generated),
            sorted(f"{k}-lambda-{m}" for k in ("api", "ops", "reports") for m in ("errors", "throttles")),
        )

    def test_both_metrics_are_per_function_not_hard_coded(self):
        block = SOURCE.split("lambda_alarms = ")[1].split("resource ")[0]
        self.assertIn("for key, function_name in var.function_names", block)
        self.assertIn('"${key}-lambda-errors"', block)
        self.assertIn('"${key}-lambda-throttles"', block)


def simulate(functions: dict) -> list:
    """The alarm keys the for-expression yields for a function map (mirrors the module's two entries)."""
    return [f"{key}-lambda-{kind}" for key in functions for kind in ("errors", "throttles")]


if __name__ == "__main__":
    unittest.main()
