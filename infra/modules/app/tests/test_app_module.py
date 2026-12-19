"""Promises of the app module (the API and ops functions), read from the HCL.

No AWS: the code is parsed. Run: python -m unittest discover infra/modules/app/tests
"""

import pathlib
import unittest

import hcl2

MODULE = pathlib.Path(__file__).resolve().parents[1]


def unquote(value):
    return value.strip('"') if isinstance(value, str) else value


def functions() -> dict:
    with open(MODULE / "main.tf") as handle:
        doc = hcl2.load(handle)
    found = {}
    for block in doc.get("resource", []):
        for kind, resources in block.items():
            if unquote(kind) == "aws_lambda_function":
                found.update({unquote(name): body for name, body in resources.items()})
    return found


def variables(function: dict) -> dict:
    return {unquote(k): unquote(v) for k, v in function["environment"][0]["variables"].items()}


class ErrorStatusCodes(unittest.TestCase):
    """The Web Adapter turns the listed statuses into a failed invocation (FunctionError)."""

    def setUp(self):
        self.functions = functions()

    def test_a_failed_ops_command_fails_the_invocation(self):
        self.assertEqual(variables(self.functions["ops"]).get("AWS_LWA_ERROR_STATUS_CODES"), "500")

    def test_an_api_500_stays_a_response(self):
        # As a Lambda error it would reach the viewer as CloudFront's 502.
        self.assertNotIn("AWS_LWA_ERROR_STATUS_CODES", variables(self.functions["api"]))


if __name__ == "__main__":
    unittest.main()
