"""Promises of the app's CloudFront module (ticket #101), read from the HCL.

No AWS: the code is parsed. Run: python -m unittest discover infra/modules/cdn/tests
"""

import pathlib
import unittest

import hcl2

INFRA = pathlib.Path(__file__).resolve().parents[3]
MODULE = INFRA / "modules" / "cdn"
STACK = INFRA / "modules" / "stack"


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


class SinglePageAppFallback(unittest.TestCase):
    def setUp(self):
        functions = resources(DOC, "aws_cloudfront_function")
        self.assertEqual(len(functions), 1, "one viewer-request function on the app distribution")
        (self.label, self.function), = functions.items()
        self.dist = list(resources(DOC, "aws_cloudfront_distribution").values())[0]

    def test_function_is_named_with_the_environment_prefix(self):
        self.assertEqual(unquote(self.function["name"]), "${var.prefix}app-routes")
        stack = (STACK / "main.tf").read_text()
        self.assertIn('prefix = "wedding-${var.environment}-"', stack)

    def test_runs_the_offline_tested_code_on_cloudfront_js_2(self):
        self.assertEqual(unquote(self.function["runtime"]), "cloudfront-js-2.0")
        self.assertIn(self.function["publish"], (True, "${true}"))
        self.assertIn("edge/app-routes.js", self.function["code"])
        self.assertTrue((MODULE / "edge" / "app-routes.js").exists())

    def test_runs_on_viewer_request_for_the_web_app_only(self):
        association = self.dist["default_cache_behavior"][0]["function_association"][0]
        self.assertEqual(unquote(association["event_type"]), "viewer-request")
        self.assertEqual(unquote(association["function_arn"]),
                         f"${{aws_cloudfront_function.{self.label}.arn}}")
        api = self.dist["ordered_cache_behavior"][0]
        self.assertEqual(unquote(api["path_pattern"]), "/api/*")
        self.assertNotIn("function_association", api, "the API is never rewritten")


if __name__ == "__main__":
    unittest.main()
