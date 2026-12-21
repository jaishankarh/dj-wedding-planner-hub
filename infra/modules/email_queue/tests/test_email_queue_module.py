"""Promises of the Email Queue worker's schedule module, read from the HCL (Spec 4.5, #189).

No AWS: the code is parsed. Run: python -m unittest discover infra/modules/email_queue/tests
"""

import pathlib
import unittest

import hcl2

MODULES = pathlib.Path(__file__).resolve().parents[2]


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


def load(path):
    with open(path) as handle:
        return clean(hcl2.load(handle))


def typed(doc, kind):
    out = {}
    for block in doc.get(kind, []):
        for rtype, named in block.items():
            for name, body in named.items():
                out.setdefault(rtype, {})[name] = body
    return out


MAIN = load(MODULES / "email_queue" / "main.tf")
RESOURCES, DATA = typed(MAIN, "resource"), typed(MAIN, "data")
STACK = load(MODULES / "stack" / "main.tf")


class Schedule(unittest.TestCase):
    def test_it_runs_the_send_queue_command_every_five_minutes_in_the_stacks_group(self):
        schedule = RESOURCES["aws_scheduler_schedule"]["email_queue"]
        self.assertEqual(schedule["schedule_expression"], "${var.schedule_expression}")
        self.assertEqual(typed(MAIN, "variable")["schedule_expression"]["default"], "rate(5 minutes)")
        self.assertEqual(schedule["group_name"], "${var.schedule_group}")
        target = schedule["target"][0]
        self.assertEqual(target["arn"], "${var.ops_function_arn}")
        self.assertIn("send-queue", target["input"])

    def test_the_scheduler_role_may_invoke_only_the_ops_function(self):
        [statement] = DATA["aws_iam_policy_document"]["scheduler_invoke"]["statement"]
        self.assertEqual(statement["actions"], ["lambda:InvokeFunction"])
        self.assertEqual(statement["resources"], ["${var.ops_function_arn}"])
        self.assertEqual(RESOURCES["aws_iam_role_policy"]["scheduler_invoke"]["role"], "${var.scheduler_role_name}")

    def test_the_stack_wires_it_to_the_ops_function_and_the_scheduler(self):
        call = typed(STACK, "module")["email_queue"]
        self.assertEqual(call["ops_function_arn"], "${module.app.ops_function_arn}")
        self.assertEqual(call["scheduler_role_name"], "${module.scheduler.role_name}")
        self.assertEqual(call["schedule_group"], "${module.scheduler.schedule_group}")


if __name__ == "__main__":
    unittest.main()
