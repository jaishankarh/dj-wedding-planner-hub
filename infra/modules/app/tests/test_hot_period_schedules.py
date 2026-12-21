"""Hot Period warm pings: what the API role and the scheduler role may do (Spec 4.5, #185).

Read from the HCL with the bootstrap's IAM model, no AWS.
Run: python -m unittest discover infra/modules/app/tests
"""

import pathlib
import sys
import unittest

import hcl2

INFRA = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(INFRA / "bootstrap" / "tests"))

from iam_model import ACCOUNT_ID, REGION, Root  # noqa: E402

MODULE = INFRA / "modules" / "app"
API = Root(MODULE).role("<var.prefix>api")
GROUP = "<var.schedule_group>"
SCHEDULE = f"arn:aws:scheduler:{REGION}:{ACCOUNT_ID}:schedule/" + GROUP
SCHEDULER_ROLE = "<var.scheduler_role_arn>"
FUNCTION = "<aws_lambda_function.api.arn>"


class TheApiRoleManagesOnlyHotPeriodSchedules(unittest.TestCase):
    def test_it_creates_updates_and_deletes_hot_period_schedules_in_the_group(self):
        for action in ("scheduler:CreateSchedule", "scheduler:UpdateSchedule", "scheduler:DeleteSchedule"):
            self.assertTrue(API.can(action, f"{SCHEDULE}/hot-period-0b1c"), action)

    def test_it_cannot_touch_any_other_schedule(self):
        for action in ("scheduler:CreateSchedule", "scheduler:UpdateSchedule", "scheduler:DeleteSchedule"):
            self.assertFalse(API.can(action, f"{SCHEDULE}/<var.prefix>backup"), action)  # the backup schedule
            self.assertFalse(API.can(action, f"arn:aws:scheduler:{REGION}:{ACCOUNT_ID}:schedule/other-group/hot-period-0b1c"), action)

    def test_it_cannot_manage_groups_or_list_everything(self):
        for action in ("scheduler:CreateScheduleGroup", "scheduler:DeleteScheduleGroup"):
            self.assertFalse(API.can(action), action)

    def test_it_passes_only_the_scheduler_role_and_only_to_the_scheduler(self):
        self.assertTrue(API.can("iam:PassRole", SCHEDULER_ROLE, {"iam:PassedToService": "scheduler.amazonaws.com"}))
        self.assertFalse(API.can("iam:PassRole", SCHEDULER_ROLE, {"iam:PassedToService": "lambda.amazonaws.com"}))
        self.assertFalse(API.can("iam:PassRole", SCHEDULER_ROLE))
        self.assertFalse(API.can("iam:PassRole", "<aws_iam_role.ops.arn>", {"iam:PassedToService": "scheduler.amazonaws.com"}))


class TheSchedulerRoleInvokesTheApiFunctionOnly(unittest.TestCase):
    def policies(self):
        with open(MODULE / "main.tf") as handle:
            doc = hcl2.load(handle)
        return [
            body
            for block in doc.get("resource", [])
            for kind, items in block.items()
            for body in items.values()
            if kind.strip('"') == "aws_iam_role_policy" and "scheduler_role_name" in str(body.get("role"))
        ]

    def test_the_policy_is_on_the_scheduler_role(self):
        self.assertEqual(len(self.policies()), 1)

    def test_it_allows_invoking_the_api_function_and_nothing_else(self):
        with open(MODULE / "main.tf") as handle:
            doc = hcl2.load(handle)
        [invoke] = [
            body
            for block in doc.get("data", [])
            for kind, items in block.items()
            for name, body in items.items()
            if kind.strip('"') == "aws_iam_policy_document" and name.strip('"') == "scheduler_invoke"
        ]
        [statement] = invoke["statement"]
        self.assertEqual([a.strip('"') for a in statement["actions"]], ["lambda:InvokeFunction"])
        self.assertEqual([r.strip('"') for r in statement["resources"]], ["${aws_lambda_function.api.arn}"])


class TheApiReceivesPingsOnTheAdaptersPassThroughPath(unittest.TestCase):
    def test_the_path_is_set_to_events(self):
        with open(MODULE / "main.tf") as handle:
            doc = hcl2.load(handle)
        [api] = [
            body
            for block in doc.get("resource", [])
            for kind, items in block.items()
            for name, body in items.items()
            if kind.strip('"') == "aws_lambda_function" and name.strip('"') == "api"
        ]
        variables = {k.strip('"'): v for k, v in api["environment"][0]["variables"].items()}
        self.assertEqual(variables["AWS_LWA_PASS_THROUGH_PATH"].strip('"'), "/events")


if __name__ == "__main__":
    unittest.main()
