"""Promises of the SES delivery events module, read from the HCL (Spec 4.5, #192).

No AWS: the code is parsed. Run: python -m unittest discover infra/modules/email_events/tests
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


MAIN = load(MODULES / "email_events" / "main.tf")
RESOURCES = typed(MAIN, "resource")
STACK = load(MODULES / "stack" / "main.tf")
SENDERS = (MODULES / "email_events" / "main.tf").read_text()


class Events(unittest.TestCase):
    def test_ses_publishes_delivery_and_subscription_events_to_the_default_bus(self):
        destination = RESOURCES["aws_sesv2_configuration_set_event_destination"]["events"]
        self.assertEqual(destination["configuration_set_name"], "${var.configuration_set}")
        [block] = destination["event_destination"]
        self.assertEqual(block["matching_event_types"], ["DELIVERY", "BOUNCE", "COMPLAINT", "REJECT", "DELIVERY_DELAY", "SUBSCRIPTION"])
        self.assertIn(":event-bus/default", block["event_bridge_destination"][0]["event_bus_arn"])

    def test_the_rule_matches_only_this_stacks_configuration_set(self):
        # Both environments share the default bus: an unscoped rule would hand staging's events to production.
        self.assertIn('source = ["aws.ses"]', SENDERS)
        self.assertIn('tags = { "ses:configuration-set" = [var.configuration_set] }', SENDERS)

    def test_it_targets_the_ops_function_and_only_this_rule_may_invoke_it(self):
        self.assertEqual(RESOURCES["aws_cloudwatch_event_target"]["ops"]["arn"], "${var.ops_function_arn}")
        permission = RESOURCES["aws_lambda_permission"]["events"]
        self.assertEqual(permission["action"], "lambda:InvokeFunction")
        self.assertEqual(permission["principal"], "events.amazonaws.com")
        self.assertEqual(permission["function_name"], "${var.ops_function_name}")
        self.assertEqual(permission["source_arn"], "${aws_cloudwatch_event_rule.events.arn}")

    def test_the_stack_wires_it_to_its_own_configuration_set_and_the_ops_function(self):
        call = typed(STACK, "module")["email_events"]
        self.assertEqual(call["configuration_set"], "${module.email.configuration_set}")
        self.assertEqual(call["ops_function_arn"], "${module.app.ops_function_arn}")


if __name__ == "__main__":
    unittest.main()
