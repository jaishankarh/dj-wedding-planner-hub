"""Promises of the docs hosting module (Spec 0.4 #95, ADR-026/028), read from the HCL.

No AWS: the code is parsed. Run: python -m unittest discover infra/modules/docs/tests
"""

import json
import pathlib
import unittest

import hcl2

INFRA = pathlib.Path(__file__).resolve().parents[3]
MODULE = INFRA / "modules" / "docs"


def load(path: pathlib.Path) -> dict:
    with open(path) as handle:
        return hcl2.load(handle)


def names(blocks) -> dict:
    """{name: body} over a list of single-key blocks (hcl2 keeps the quotes in names)."""
    return {k.strip('"'): v for b in blocks for k, v in b.items()}


def resources(doc: dict, kind: str) -> dict:
    found = {}
    for block in doc.get("resource", []):
        for key, kinds in block.items():
            if key.strip('"') == kind:
                found.update(names([kinds]))
    return found


DOC = load(MODULE / "main.tf")
TEXT = (MODULE / "main.tf").read_text()


class Bucket(unittest.TestCase):
    def test_bucket_is_fully_private_and_encrypted_and_tls_only(self):
        block = list(resources(DOC, "aws_s3_bucket_public_access_block").values())
        self.assertEqual(len(block), 1)
        for flag in ("block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"):
            self.assertIn(block[0][flag], (True, "${true}"), flag)
        self.assertEqual(len(resources(DOC, "aws_s3_bucket_server_side_encryption_configuration")), 1)
        self.assertIn('"aws:SecureTransport"', TEXT)

    def test_only_this_distribution_may_read_it(self):
        self.assertIn('identifiers = ["cloudfront.amazonaws.com"]', TEXT)
        self.assertIn("aws_cloudfront_distribution.this.arn", TEXT)
        self.assertNotIn('identifiers = ["*"]\n    }\n    condition {\n      test     = "StringEquals"', TEXT)
        self.assertEqual(len(resources(DOC, "aws_cloudfront_origin_access_control")), 1)


class Edge(unittest.TestCase):
    def test_function_runs_in_front_of_every_request_with_the_key_store(self):
        function = list(resources(DOC, "aws_cloudfront_function").values())[0]
        self.assertEqual(function["runtime"].strip('"'), "cloudfront-js-2.0")
        self.assertIn("key_value_store_associations", function)
        dist = list(resources(DOC, "aws_cloudfront_distribution").values())[0]
        behavior = dist["default_cache_behavior"][0]
        self.assertEqual(behavior["function_association"][0]["event_type"].strip('"'), "viewer-request")
        self.assertNotIn("ordered_cache_behavior", dist, "no path may bypass the edge function")

    def test_config_placeholders_are_all_filled_from_edge_js(self):
        for placeholder in ("__ENVIRONMENT__", "__DOCS_ORIGIN__", "__APP_ORIGIN__"):
            self.assertIn(f'"{placeholder}"', TEXT)
        self.assertIn("edge/edge.js", TEXT)

    def test_edge_js_still_has_the_placeholders(self):
        source = (INFRA.parent / "docs-site" / "edge" / "edge.js").read_text()
        for placeholder in ("__ENVIRONMENT__", "__DOCS_ORIGIN__", "__APP_ORIGIN__"):
            self.assertIn(placeholder, source)


class Headers(unittest.TestCase):
    def test_hsts_and_noindex_like_the_app_cdn(self):
        self.assertIn("strict_transport_security", TEXT)
        self.assertIn("31536000", TEXT)
        self.assertIn("noindex, nofollow", TEXT)
        self.assertIn("var.noindex", TEXT)


class Variables(unittest.TestCase):
    def test_domain_certificate_and_dns_are_optional_variables(self):
        variables = names(DOC["variable"])
        for name in ("docs_domain", "certificate_arn", "zone_id"):
            self.assertIn(name, variables)
            self.assertIn("default", variables[name], name)

    def test_publish_facts_are_written_for_the_workflow(self):
        for name in ("docs/bucket", "docs/distribution-id", "docs/key-value-store-arn"):
            self.assertIn(name, TEXT)


class Roots(unittest.TestCase):
    def test_staging_and_production_differ_only_by_variables(self):
        stack = {}
        for env in ("staging", "production"):
            root = load(INFRA / env / "main.tf")
            call = names(root["module"])["stack"]
            stack[env] = {k for k in call if k != "environment"}
        self.assertEqual(stack["staging"], stack["production"])
        stack_vars = set(names(load(INFRA / "modules" / "stack" / "main.tf")["variable"]))
        for name in ("domain", "zone_id"):
            self.assertIn(name, stack_vars)
            self.assertIn(name, stack["staging"])
        # The stack makes the certificate itself (#225); it is no longer entered by hand.
        self.assertNotIn("docs_certificate_arn", stack_vars)

    def test_stack_calls_the_docs_module(self):
        self.assertIn("docs", names(load(INFRA / "modules" / "stack" / "main.tf")["module"]))


if __name__ == "__main__":
    unittest.main()
