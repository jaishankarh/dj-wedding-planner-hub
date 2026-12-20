"""The wedding domain wired through the stacks (#225), read from the HCL.

Certificates (us-east-1, DNS-validated) and the app's aliases only when a domain is set;
DNS records only when a zone is set too; with neither, the stack is what it was. The plan
itself, with mock providers, is checked by domain.tftest.hcl next to this file.
No AWS. Run: python -m unittest discover infra/modules/stack/tests
"""

import pathlib
import re
import unittest

import hcl2

INFRA = pathlib.Path(__file__).resolve().parents[3]
MODULES = INFRA / "modules"


def unquote(value):
    if isinstance(value, str) and len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1]
    return value


def clean(node):
    """Strip python-hcl2's quoting and block markers."""
    if isinstance(node, dict):
        return {unquote(k): clean(v) for k, v in node.items() if k != "__is_block__"}
    if isinstance(node, list):
        return [clean(v) for v in node]
    return unquote(node)


def load(path: pathlib.Path) -> dict:
    with open(path) as handle:
        return clean(hcl2.load(handle))


def named(blocks) -> dict:
    return {unquote(k): v for b in blocks for k, v in b.items()}


def resources(doc: dict, kind: str) -> dict:
    found = {}
    for block in doc.get("resource", []):
        for key, kinds in block.items():
            if unquote(key) == kind:
                found.update({unquote(k): v for k, v in kinds.items()})
    return found


STACK = load(MODULES / "stack" / "main.tf")
STACK_TEXT = (MODULES / "stack" / "main.tf").read_text()
CDN = load(MODULES / "cdn" / "main.tf")
CERT = load(MODULES / "certificate" / "main.tf") if (MODULES / "certificate" / "main.tf").exists() else {}


class Roots(unittest.TestCase):
    def test_each_root_has_a_us_east_1_provider_tagged_like_its_default(self):
        for env in ("staging", "production"):
            root = load(INFRA / env / "main.tf")
            providers = [p["aws"] for p in root["provider"] if "aws" in p]
            default = [p for p in providers if "alias" not in p]
            us = [p for p in providers if unquote(p.get("alias")) == "us_east_1"]
            self.assertEqual(len(default), 1, env)
            self.assertEqual(len(us), 1, env)
            self.assertEqual(unquote(us[0]["region"]), "us-east-1")
            self.assertEqual(us[0]["default_tags"], default[0]["default_tags"], env)
            # python-hcl2 mangles a providers map, so this one is read as text.
            text = (INFRA / env / "main.tf").read_text()
            self.assertRegex(text, r"providers = \{\s+aws\s+= aws\s+aws\.us_east_1 = aws\.us_east_1\s+\}")

    def test_certificate_arn_is_no_longer_an_input(self):
        for path in (INFRA / "staging" / "main.tf", INFRA / "production" / "main.tf", MODULES / "stack" / "main.tf"):
            self.assertNotIn("docs_certificate_arn", path.read_text(), path)

    def test_domain_and_zone_default_to_none(self):
        for env in ("staging", "production"):
            variables = named(load(INFRA / env / "main.tf")["variable"])
            for name in ("domain", "zone_id"):
                self.assertIn(variables[name]["default"], (None, ""), (env, name))


class Stack(unittest.TestCase):
    def test_takes_the_us_east_1_provider(self):
        aws = STACK["terraform"][0]["required_providers"][0]["aws"]
        self.assertEqual(aws["configuration_aliases"], ["${aws.us_east_1}"])

    def test_empty_domain_and_zone_mean_none(self):
        # The workflows pass "" when the repository variables are unset.
        self.assertRegex(STACK_TEXT, r'domain\s+=\s+local\.domain_text == "" \? null : local\.domain_text')
        self.assertRegex(STACK_TEXT, r'zone_id\s+=\s+local\.zone_text == "" \? null : local\.zone_text')
        self.assertNotRegex(STACK_TEXT, r"=\s*var\.domain\b(?!\))")
        self.assertNotRegex(STACK_TEXT, r"=\s*var\.zone_id\b")

    def test_one_certificate_in_us_east_1_for_the_site_and_docs_hosts_only_with_a_domain(self):
        call = named(STACK["module"])["certificate"]
        self.assertEqual(call["source"], "../certificate")
        self.assertEqual(call["count"], "${local.site_host == null ? 0 : 1}")
        self.assertEqual(call["providers"], {"aws": "${aws.us_east_1}"})
        self.assertEqual(call["domain_name"], "${local.site_host}")
        self.assertEqual(call["alternative_names"], ["${local.docs_host}"])
        self.assertEqual(call["zone_id"], "${local.zone_id}")

    def test_hosts(self):
        self.assertIn('site_host = local.domain == null ? null : (var.environment == "production" ? local.domain : "staging.${local.domain}")', STACK_TEXT)
        self.assertIn('docs_host = local.site_host == null ? null : "docs.${local.site_host}"', STACK_TEXT)

    def test_app_and_docs_distributions_get_the_certificate_and_zone(self):
        modules = named(STACK["module"])
        self.assertEqual(modules["cdn"]["host"], "${local.site_host}")
        self.assertEqual(modules["cdn"]["zone_id"], "${local.zone_id}")
        self.assertEqual(modules["cdn"]["certificate_arn"], "${local.certificate_arn}")
        self.assertEqual(modules["docs"]["certificate_arn"], "${local.certificate_arn}")
        self.assertEqual(modules["docs"]["zone_id"], "${local.zone_id}")
        self.assertIn("certificate_arn = local.site_host == null ? null : module.certificate[0].arn", STACK_TEXT)

    def test_docs_pass_cookie_stays_on_this_environments_hosts(self):
        # staging.<domain> as the cookie domain never reaches production's <domain>.
        self.assertEqual(named(STACK["module"])["parameters"]["cookie_domain"], "${local.site_host}")

    def test_mail_is_sent_from_the_domain(self):
        self.assertIn('email_from_domain = local.domain == null ? "email.invalid" : local.domain', STACK_TEXT)

    def test_url_is_the_domain_once_set(self):
        outputs = named(STACK["output"])
        self.assertEqual(outputs["url"]["value"], "${local.app_origin}")
        self.assertIn("cloudfront_url", outputs)
        self.assertIn("certificate_validation_records", outputs)


class AppDistribution(unittest.TestCase):
    dist = list(resources(CDN, "aws_cloudfront_distribution").values())[0] if CDN else {}
    text = (MODULES / "cdn" / "main.tf").read_text()

    def test_inputs_are_optional(self):
        variables = named(CDN["variable"])
        for name in ("host", "certificate_arn", "zone_id"):
            self.assertIn("default", variables[name], name)
            self.assertIsNone(variables[name]["default"], name)

    def test_alias_only_with_a_host(self):
        self.assertEqual(self.dist["aliases"], "${local.has_host ? [var.host] : []}")
        self.assertIn("has_host = var.host != null", self.text)

    def test_certificate_is_sni_and_tls_1_2_with_a_host_default_otherwise(self):
        certs = [d["viewer_certificate"] for d in self.dist["dynamic"] if "viewer_certificate" in d]
        self.assertEqual(len(certs), 2)
        self.assertIn("acm_certificate_arn      = var.certificate_arn", self.text)
        self.assertIn('ssl_support_method       = "sni-only"', self.text)
        self.assertIn('minimum_protocol_version = "TLSv1.2_2021"', self.text)
        self.assertIn("for_each = local.has_host ? [1] : []", self.text)
        self.assertIn("for_each = local.has_host ? [] : [1]", self.text)

    def test_a_and_aaaa_alias_records_only_with_a_zone(self):
        record = resources(CDN, "aws_route53_record")["app"]
        self.assertEqual(record["for_each"], '${local.has_host && var.zone_id != null ? toset(["A", "AAAA"]) : toset([])}')
        self.assertEqual(record["name"], "${var.host}")
        alias = record["alias"][0]
        self.assertEqual(alias["name"], "${aws_cloudfront_distribution.this.domain_name}")
        self.assertEqual(alias["zone_id"], "${aws_cloudfront_distribution.this.hosted_zone_id}")


class Certificate(unittest.TestCase):
    def test_dns_validated_and_replaced_before_destroyed(self):
        cert = resources(CERT, "aws_acm_certificate")["this"]
        self.assertEqual(cert["validation_method"], "DNS")
        self.assertEqual(cert["domain_name"], "${var.domain_name}")
        self.assertEqual(cert["subject_alternative_names"], "${var.alternative_names}")
        self.assertIs(cert["lifecycle"][0]["create_before_destroy"], True)

    def test_validation_records_only_with_a_zone(self):
        record = resources(CERT, "aws_route53_record")["validation"]
        self.assertTrue(record["for_each"].startswith("${var.zone_id == null ? {} :"), record["for_each"])
        self.assertEqual(record["zone_id"], "${var.zone_id}")

    def test_waits_for_issue_and_hands_on_only_an_issued_certificate(self):
        validation = resources(CERT, "aws_acm_certificate_validation")["this"]
        self.assertEqual(validation["certificate_arn"], "${aws_acm_certificate.this.arn}")
        outputs = named(CERT["output"])
        self.assertEqual(outputs["arn"]["value"], "${aws_acm_certificate_validation.this.certificate_arn}")
        self.assertIn("validation_records", outputs)

    def test_no_region_is_written_in_the_module(self):
        text = (MODULES / "certificate" / "main.tf").read_text()
        self.assertIsNone(re.search(r"region\s*=", text), "the stack passes the us-east-1 provider")


if __name__ == "__main__":
    unittest.main()
