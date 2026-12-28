"""Promises of receiving on the wedding domain (Spec 5.3, #289), read from the HCL: the bootstrap's
inbound buckets and keys, account-wide receipt rules and MX records, and the stack's Lambda
permission and ops grants. A deploy applies the target commit's stack, so the stack owns nothing
that holds mail: rolling back to a Release without receiving must have nothing of it to destroy.

No AWS: the code is parsed. Run: python -m unittest discover infra/modules/inbound_mail/tests
"""

import pathlib
import sys
import unittest

import hcl2

INFRA = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(INFRA / "bootstrap" / "tests"))

from iam_model import ACCOUNT_ID, REGION, Root  # noqa: E402

MODULES = INFRA / "modules"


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


def typed(path, kind="resource"):
    with open(path) as handle:
        doc = clean(hcl2.load(handle))
    out = {}
    for block in doc.get(kind, []):
        for rtype, named in block.items():
            for name, body in named.items():
                out.setdefault(rtype, {})[name] = body
    return out


STACK_FILE = MODULES / "inbound_mail" / "main.tf"
STACK = typed(STACK_FILE)
STACK_TEXT = STACK_FILE.read_text()
BOOT_FILE = INFRA / "bootstrap" / "inbound.tf"
BOOT = typed(BOOT_FILE)
BOOT_TEXT = BOOT_FILE.read_text()
STATEMENTS = typed(BOOT_FILE, "data").get("aws_iam_policy_document", {})


def statements(name):
    return {s["sid"]: s for s in STATEMENTS[name]["statement"]}


def conditions(statement):
    return {c["variable"]: (c["test"], c["values"]) for c in statement.get("condition", [])}


class NothingARollbackCanDestroy(unittest.TestCase):
    def test_the_stack_holds_no_mail_only_sess_permission_to_invoke(self):
        self.assertEqual(list(STACK), ["aws_lambda_permission"])
        # Nor anywhere else a deploy applies.
        for path in (INFRA / "modules").rglob("*.tf"):
            self.assertNotIn("aws_kms_alias.inbound", path.read_text(), str(path))
            self.assertNotIn('"aws_s3_bucket" "inbound"', path.read_text(), str(path))

    def test_the_buckets_and_keys_are_the_bootstraps_for_both_environments_and_cant_be_destroyed(self):
        for kind in ("aws_s3_bucket", "aws_kms_key"):
            resource = BOOT[kind]["inbound"]
            # Every environment always: not only once its stack is deployed, so a rollback can't remove one.
            self.assertEqual(resource["for_each"], "${local.inbound_hosts}", kind)
            self.assertTrue(resource["lifecycle"][0]["prevent_destroy"], kind)
            self.assertIn('"wedding-env" = each.key', BOOT_TEXT)
        self.assertNotIn("force_destroy", BOOT_TEXT)


class Bucket(unittest.TestCase):
    def test_private_encrypted_and_raw_mail_expires_after_30_days(self):
        block = BOOT["aws_s3_bucket_public_access_block"]["inbound"]
        for setting in ("block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"):
            self.assertTrue(block[setting], setting)
        encryption = BOOT["aws_s3_bucket_server_side_encryption_configuration"]["inbound"]
        self.assertIn("aws:kms", str(encryption))
        [rule] = BOOT["aws_s3_bucket_lifecycle_configuration"]["inbound"]["rule"]
        self.assertEqual(rule["expiration"][0]["days"], 30)
        # A version kept after expiry would keep the mail: the bucket is never versioned.
        self.assertNotIn('aws_s3_bucket_versioning" "inbound', BOOT_TEXT)

    def test_only_ses_writes_from_this_account_and_this_environments_rule(self):
        allow = statements("inbound_bucket")["OnlySesWrites"]
        self.assertEqual(allow["principals"][0]["identifiers"], ["ses.amazonaws.com"])
        self.assertEqual(allow["actions"], ["s3:PutObject"])
        self.assertIn("inbound-mail/*", str(allow["resources"]))
        got = conditions(allow)
        self.assertEqual(got["aws:SourceAccount"], ("StringEquals", ["${local.account_id}"]))
        self.assertEqual(got["aws:SourceArn"], ("StringEquals", ["${local.inbound_rule_arns[each.key]}"]))
        deny = statements("inbound_bucket")["NobodyElseWrites"]
        self.assertEqual(deny["effect"], "Deny")
        self.assertEqual(conditions(deny)["aws:PrincipalServiceName"], ("StringNotEquals", ["ses.amazonaws.com"]))

    def test_only_the_ops_role_reads_and_plain_http_is_refused(self):
        deny = statements("inbound_bucket")["OnlyOpsReads"]
        self.assertEqual(deny["effect"], "Deny")
        self.assertIn("s3:GetObject*", deny["actions"])
        self.assertEqual(
            conditions(deny)["aws:PrincipalArn"],
            ("StringNotEquals", ["arn:aws:iam::${local.account_id}:role/wedding-${each.key}-ops"]),
        )
        self.assertIn("TlsOnly", statements("inbound_bucket"))


class KeyAndInvoke(unittest.TestCase):
    def test_ses_may_only_make_data_keys_and_only_for_this_rule(self):
        ses = statements("inbound_key")["SesEncryptsWhatItStores"]
        self.assertEqual(ses["actions"], ["kms:Decrypt", "kms:GenerateDataKey*"])
        self.assertEqual(conditions(ses)["aws:SourceAccount"], ("StringEquals", ["${local.account_id}"]))
        self.assertEqual(conditions(ses)["aws:SourceArn"], ("ArnLike", ["${local.inbound_rule_arns[each.key]}"]))

    def test_ses_invokes_the_ops_function_only_from_this_accounts_rule(self):
        permission = STACK["aws_lambda_permission"]["ses"]
        self.assertEqual(permission["principal"], "ses.amazonaws.com")
        self.assertEqual(permission["source_account"], "${var.account_id}")
        self.assertEqual(permission["source_arn"], "${local.rule_arn}")


OPS = Root(MODULES / "app").role("<var.prefix>ops")
API = Root(MODULES / "app").role("<var.prefix>api")


class Roles(unittest.TestCase):
    MAIL = "<var.inbound_mail_bucket_arn>/inbound-mail/abc"
    REPLY = "<var.private_bucket_arn>/reply-attachments/r/a"

    def test_the_ops_function_reads_the_mail_and_keeps_attachments_and_nothing_else(self):
        self.assertTrue(OPS.can("s3:GetObject", self.MAIL))
        key = f"arn:aws:kms:{REGION}:{ACCOUNT_ID}:key/inbound"
        aliased = {"kms:ResourceAliases": ["alias/<var.prefix>inbound-mail"]}
        self.assertTrue(OPS.can("kms:Decrypt", key, aliased))
        self.assertFalse(OPS.can("kms:Decrypt", key, {"kms:ResourceAliases": ["alias/<var.prefix>health-notes"]}))
        self.assertFalse(OPS.can("kms:Decrypt", key))
        self.assertTrue(OPS.can("s3:PutObject", self.REPLY))
        self.assertTrue(OPS.can("kms:GenerateDataKey", "<var.private_key_arn>"))
        self.assertFalse(OPS.can("s3:PutObject", self.MAIL))
        self.assertFalse(OPS.can("s3:GetObject", self.REPLY))
        self.assertFalse(OPS.can("s3:PutObject", "<var.private_bucket_arn>/id-proofs/x"))
        self.assertFalse(OPS.can("kms:Decrypt", "<var.private_key_arn>"))

    def test_the_api_cannot_read_the_raw_mail(self):
        self.assertFalse(API.can("s3:GetObject", self.MAIL))


class Bootstrap(unittest.TestCase):
    def test_one_active_rule_set_for_the_whole_account(self):
        self.assertEqual(list(BOOT["aws_ses_receipt_rule_set"]), ["wedding"])
        self.assertEqual(list(BOOT["aws_ses_active_receipt_rule_set"]), ["wedding"])
        # Nothing in a stack may make or activate one: that would switch off the other stack's.
        for path in (INFRA / "modules").rglob("*.tf"):
            self.assertNotIn('resource "aws_ses_', path.read_text(), str(path))

    def test_each_environment_has_its_own_addresses_and_codes_is_never_received(self):
        rule = BOOT["aws_ses_receipt_rule"]["inbound"]
        self.assertIn('for box in ["rsvp", "invites", "updates"]', BOOT_TEXT)
        self.assertNotIn('"codes"', BOOT_TEXT)
        self.assertIn('production = var.domain, staging = "staging.${var.domain}"', BOOT_TEXT)
        self.assertTrue(rule["scan_enabled"])
        self.assertTrue(rule["enabled"])
        [store], [invoke] = rule["s3_action"], rule["lambda_action"]
        self.assertEqual((store["position"], invoke["position"]), (1, 2))
        self.assertEqual(store["object_key_prefix"], "inbound-mail/")
        self.assertEqual(invoke["invocation_type"], "Event")

    def test_the_stack_and_the_bootstrap_name_the_same_things(self):
        self.assertIn('bucket   = "wedding-${each.key}-inbound-mail-${local.account_id}"', BOOT_TEXT)
        self.assertIn('name          = "alias/wedding-${each.key}-inbound-mail"', BOOT_TEXT)
        self.assertIn(':function:wedding-${each.key}-ops"', BOOT_TEXT)
        self.assertIn('name          = "wedding-${each.key}-inbound"', BOOT_TEXT)
        self.assertIn("receipt-rule-set/wedding-inbound:receipt-rule/wedding-${environment}-inbound", BOOT_TEXT)
        self.assertIn("receipt-rule-set/wedding-inbound:receipt-rule/${var.prefix}inbound", STACK_TEXT)
        self.assertIn("${var.prefix}inbound-mail-${var.account_id}", STACK_TEXT)
        self.assertIn("aws_s3_bucket_policy.inbound", str(BOOT["aws_ses_receipt_rule"]["inbound"]["depends_on"]))

    def test_the_mx_points_at_mumbai_and_waits_for_the_rule(self):
        mx = BOOT["aws_route53_record"]["inbound_mx"]
        self.assertEqual(mx["type"], "MX")
        self.assertIn("10 inbound-smtp.${local.region}.amazonaws.com", str(mx["records"]))
        self.assertIn("aws_ses_receipt_rule.inbound", str(mx["depends_on"]))

    def test_no_deploy_role_can_change_receiving(self):
        boot = Root(INFRA / "bootstrap")
        for name in ("wedding-github-deploy-staging", "wedding-github-deploy-production"):
            role = boot.role(name)
            for action in ("ses:SetActiveReceiptRuleSet", "ses:UpdateReceiptRule", "ses:DeleteReceiptRule", "ses:CreateReceiptRuleSet"):
                self.assertFalse(role.can(action, "*"), (name, action))


if __name__ == "__main__":
    unittest.main()
