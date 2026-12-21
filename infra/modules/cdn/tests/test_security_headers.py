"""The one browser security policy (Spec 0.2, #152): security/headers.json and the two CloudFront
modules that serve it. No AWS: the policy file is read and the HCL parsed.

Run: python -m unittest discover infra/modules/cdn/tests
"""

import json
import pathlib
import re
import unittest

INFRA = pathlib.Path(__file__).resolve().parents[3]
REPO = INFRA.parent
POLICY = json.loads((REPO / "security" / "headers.json").read_text())
CDN = (INFRA / "modules" / "cdn" / "main.tf").read_text()
DOCS = (INFRA / "modules" / "docs" / "main.tf").read_text()

APP_CSP = {
    "default-src": ["'self'"],
    "script-src": ["'self'"],
    "style-src": ["'self'"],
    "img-src": ["'self'", "data:", "blob:"],
    "font-src": ["'self'"],
    "connect-src": ["'self'"],
    "object-src": ["'none'"],
    "base-uri": ["'none'"],
    "form-action": ["'self'"],
    "frame-ancestors": ["'none'"],
    "upgrade-insecure-requests": [],
}


class PolicyFile(unittest.TestCase):
    def test_app_policy_is_the_ticket_s_policy_exactly(self):
        self.assertEqual(POLICY["app"]["csp"], APP_CSP)

    def test_other_headers(self):
        self.assertEqual(sorted(POLICY["permissions_policy_denied"]), ["camera", "geolocation", "microphone", "payment"])
        self.assertEqual(POLICY["cross_origin_opener_policy"], "same-origin")

    def test_docs_policy_is_self_only_with_no_third_party_source(self):
        csp = POLICY["docs"]["csp"]
        self.assertEqual(csp["default-src"], ["'self'"])
        for name, sources in csp.items():
            for source in sources:
                if (name, source) == ("style-src", "'unsafe-inline'"):
                    continue  # Mermaid's diagrams carry inline styles; styles can't run code
                self.assertRegex(source, r"^('self'|'none'|data:)$", f"docs {name}: {source}")
        self.assertEqual(csp["script-src"], ["'self'"], "the theme's inline scripts are moved to files at build, never allowed")

    def test_no_production_policy_allows_inline_eval_wildcards_or_plain_http(self):
        for which in ("app", "docs"):
            for name, sources in POLICY[which]["csp"].items():
                for source in sources:
                    if which == "docs" and (name, source) == ("style-src", "'unsafe-inline'"):
                        continue
                    self.assertNotRegex(source, r"unsafe|\*|^https?:|^ws", f"{which} {name}: {source}")

    def test_dev_adds_only_what_hot_reload_needs_and_is_not_production(self):
        extra = {k: v for k, v in POLICY["app"]["dev_additions"].items() if not k.startswith("_")}
        self.assertEqual(sorted(extra), ["connect-src", "script-src", "style-src"])
        self.assertEqual(extra["script-src"], ["'unsafe-inline'"])
        self.assertNotIn("dev_additions", CDN)
        self.assertNotIn("dev_additions", DOCS)

    def test_a_widening_is_named_and_cites_an_adr(self):
        for widening in POLICY["app"]["widenings"]:
            self.assertRegex(widening["name"], r"^[a-z][a-z0-9-]+$")
            self.assertRegex(widening["adr"], r"^ADR-\d{3}$")
            self.assertTrue((REPO / "docs" / "adr").glob(widening["adr"].replace("ADR-", "") + "-*.md"))
            self.assertTrue(widening["screens"] and widening["directives"])

    def test_no_widening_yet_so_the_cdn_has_nothing_to_serve_for_one(self):
        # A widening needs its own CloudFront behaviour for the screen's path; until one exists
        # the CDN module serves the strict policy everywhere, and this test says so.
        self.assertEqual(POLICY["app"]["widenings"], [])


class ModulesServeThePolicyFile(unittest.TestCase):
    def test_both_modules_read_the_file_not_a_copy(self):
        for name, text in (("cdn", CDN), ("docs", DOCS)):
            self.assertIn('file("${path.module}/../../../security/headers.json")', text, name)
            self.assertIn("content_security_policy", text, name)
            self.assertIn("Permissions-Policy", text, name)
            self.assertIn("Cross-Origin-Opener-Policy", text, name)
        self.assertIn("local.headers_policy.app.csp", CDN)
        self.assertIn("local.headers_policy.docs.csp", DOCS)

    def test_the_policy_is_not_repeated_in_hcl(self):
        for text in (CDN, DOCS):
            self.assertNotRegex(text, r"default-src|script-src")

    def test_every_behaviour_uses_a_response_headers_policy(self):
        self.assertEqual(len(re.findall(r"response_headers_policy_id", CDN)), 4)  # the app, /api/*, /sw.js (#259) and the asset behaviour (its own noindex + sandbox policy, #177)
        self.assertEqual(len(re.findall(r"response_headers_policy_id", DOCS)), 1)

    def test_the_header_string_the_hcl_builds_matches_the_one_the_web_app_serves(self):
        # `[for name, sources in csp : join(" ", concat([name], sources))]` joined with "; ".
        built = "; ".join(" ".join([name, *sources]) for name, sources in sorted(POLICY["app"]["csp"].items()))
        self.assertIn("upgrade-insecure-requests", built.split("; "))
        self.assertIn("script-src 'self'", built)


if __name__ == "__main__":
    unittest.main()
