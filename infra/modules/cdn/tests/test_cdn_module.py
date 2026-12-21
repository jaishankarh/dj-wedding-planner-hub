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
        behaviours = {unquote(b["path_pattern"]): b for b in self.dist["ordered_cache_behavior"]}
        self.assertNotIn("function_association", behaviours["/api/*"], "the API is never rewritten")
        self.assertNotIn("function_association", behaviours["/ceremony-assets/*"], "assets never get the app shell")


def labelled(kind: str) -> dict:
    return resources(DOC, kind)


class CeremonyAssetPath(unittest.TestCase):
    """Spec 3.2 (#177): /ceremony-assets/* from the public bucket, cached at most an hour,
    never indexed, never run as the app."""

    def setUp(self):
        dist = list(resources(DOC, "aws_cloudfront_distribution").values())[0]
        self.behaviour = {unquote(b["path_pattern"]): b for b in dist["ordered_cache_behavior"]}["/ceremony-assets/*"]

    def test_served_from_the_public_bucket_read_only(self):
        self.assertEqual(unquote(self.behaviour["target_origin_id"]), "public-bucket")
        self.assertEqual([unquote(m) for m in self.behaviour["allowed_methods"]], ["GET", "HEAD"])
        self.assertEqual(unquote(self.behaviour["viewer_protocol_policy"]), "redirect-to-https")

    def test_cached_for_at_most_one_hour_so_a_deleted_file_stops_within_the_hour(self):
        label = unquote(self.behaviour["cache_policy_id"]).split(".")[1]
        policy = labelled("aws_cloudfront_cache_policy")[label]
        self.assertLessEqual(int(policy["max_ttl"]), 3600)
        self.assertLessEqual(int(policy["default_ttl"]), 3600)
        settings = policy["parameters_in_cache_key_and_forwarded_to_origin"][0]
        self.assertEqual(unquote(settings["query_strings_config"][0]["query_string_behavior"]), "none")
        self.assertEqual(unquote(settings["cookies_config"][0]["cookie_behavior"]), "none")

    def test_adds_noindex_and_a_sandbox_csp_on_top_of_the_security_headers(self):
        label = unquote(self.behaviour["response_headers_policy_id"]).split(".")[1]
        policy = labelled("aws_cloudfront_response_headers_policy")[label]
        security = policy["security_headers_config"][0]
        self.assertEqual(unquote(security["content_security_policy"][0]["content_security_policy"]), "sandbox")
        self.assertIn(security["content_security_policy"][0]["override"], (True, "${true}"))
        for header in ("strict_transport_security", "content_type_options", "frame_options", "referrer_policy"):
            self.assertIn(header, security)
        items = {unquote(i["header"]): i for i in policy["custom_headers_config"][0]["items"]}
        self.assertEqual(unquote(items["X-Robots-Tag"]["value"]), "noindex")
        self.assertIn(items["X-Robots-Tag"]["override"], (True, "${true}"))


class ServiceWorker(unittest.TestCase):
    """Spec 8.2 (#259): CloudFront never caches the service worker, so a deploy reaches every
    phone's next update check; it carries the app's own security headers, untouched by the
    single-page-app fallback."""

    def setUp(self):
        dist = list(resources(DOC, "aws_cloudfront_distribution").values())[0]
        self.behaviour = {unquote(b["path_pattern"]): b for b in dist["ordered_cache_behavior"]}["/sw.js"]

    def test_never_cached_by_cloudfront(self):
        self.assertEqual(unquote(self.behaviour["cache_policy_id"]), "${local.caching_disabled}")

    def test_from_the_public_bucket_with_the_app_headers(self):
        self.assertEqual(unquote(self.behaviour["target_origin_id"]), "public-bucket")
        self.assertEqual([unquote(m) for m in self.behaviour["allowed_methods"]], ["GET", "HEAD"])
        self.assertEqual(unquote(self.behaviour["response_headers_policy_id"]),
                         "${aws_cloudfront_response_headers_policy.this.id}")
        self.assertNotIn("function_association", self.behaviour)


class PublicBucketUploads(unittest.TestCase):
    """Spec 3.2 (#177): browsers upload straight to the public bucket, from the app only."""

    def setUp(self):
        self.storage = load(INFRA / "modules" / "storage" / "main.tf")

    def test_cors_allows_post_from_the_app_origin_only(self):
        (cors,) = resources(self.storage, "aws_s3_bucket_cors_configuration").values()
        self.assertEqual(unquote(cors["bucket"]), "${aws_s3_bucket.public.id}")
        (rule,) = cors["cors_rule"]
        self.assertEqual([unquote(m) for m in rule["allowed_methods"]], ["POST"])
        self.assertEqual([unquote(o) for o in rule["allowed_origins"]], ["${var.app_origin}"])
        self.assertNotIn("*", [unquote(h) for h in rule.get("allowed_headers", [])] + [unquote(o) for o in rule["allowed_origins"]])

    def test_the_stack_gives_storage_the_app_origin_and_names_the_upload_endpoint(self):
        stack = (STACK / "main.tf").read_text()
        self.assertRegex(stack, r'module "storage" \{[^}]*app_origin\s*=\s*local\.app_origin')
        outputs = {unquote(k) for block in self.storage.get("output", []) for k in block}
        self.assertIn("public_upload_endpoint", outputs)


if __name__ == "__main__":
    unittest.main()
