"""Promises of the keys module (Spec 0.2, #158; ADR-024): the ID Proofs and Health Notes keys.

Read from the HCL, no AWS. Each key policy is evaluated per principal with the bootstrap's
small IAM model. Run: python -m unittest discover infra/modules/keys/tests
"""

import pathlib
import sys
import unittest

INFRA = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(INFRA / "bootstrap" / "tests"))

from iam_model import Policy, Root  # noqa: E402

MODULE = Root(INFRA / "modules" / "keys")

API = "<var.api_role_arn>"
DEPLOY = "<var.deploy_role_arn>"
PLAN = "<var.plan_role_arn>"
OPS = "arn:aws:iam::111122223333:role/wedding-staging-ops"
BACKUP = "arn:aws:iam::111122223333:role/wedding-production-db-backup"
ROOT = "arn:aws:iam::<var.account_id>:root"

KEYS = {"id_proofs": "id_proofs", "health_notes": "health_notes"}
USE = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey", "kms:ReEncryptFrom", "kms:ReEncryptTo",
       "kms:GenerateDataKeyWithoutPlaintext", "kms:CreateGrant"]
ADMINISTER = ["kms:PutKeyPolicy", "kms:EnableKeyRotation", "kms:ScheduleKeyDeletion", "kms:DescribeKey",
              "kms:GetKeyPolicy", "kms:TagResource", "kms:UpdateKeyDescription"]
READ = ["kms:DescribeKey", "kms:GetKeyPolicy", "kms:GetKeyRotationStatus", "kms:ListResourceTags"]


def key_policy(name: str) -> list:
    body = MODULE.resources["aws_kms_key"][name]
    return MODULE._document(body["policy"])


def as_principal(statements: list, principal: str) -> Policy:
    """The statements that name this principal (an AWS principal or *)."""
    mine = []
    for s in statements:
        ids = [i for p in s.principals if p.get("type") in ("AWS", "*") for i in p.get("identifiers", [])]
        if principal in ids or "*" in ids:
            mine.append(s)
    return Policy(mine)


def purpose(value: str) -> dict:
    return {"kms:EncryptionContext:purpose": value}


class Keys(unittest.TestCase):
    def test_each_purpose_has_its_own_key_with_rotation_on(self):
        keys = MODULE.resources["aws_kms_key"]
        self.assertEqual(set(keys), set(KEYS))
        for name, body in keys.items():
            self.assertIs(body.get("enable_key_rotation"), True, name)

    def test_aliases_name_the_keys_per_environment(self):
        aliases = {MODULE.resolve(a["name"]) for a in MODULE.resources["aws_kms_alias"].values()}
        self.assertEqual(aliases, {"alias/<var.prefix>id-proofs", "alias/<var.prefix>health-notes"})


class KeyPolicies(unittest.TestCase):
    def test_the_api_role_uses_each_key_only_with_its_own_purpose_in_the_context(self):
        for key, own in KEYS.items():
            api = as_principal(key_policy(key), API)
            for action in ("kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"):
                self.assertTrue(api.can(action, "*", purpose(own)), (key, action))
                self.assertFalse(api.can(action, "*"), (key, action, "no purpose"))
                other = "health_notes" if own == "id_proofs" else "id_proofs"
                self.assertFalse(api.can(action, "*", purpose(other)), (key, action, other))

    def test_the_api_role_can_do_nothing_else_with_the_keys(self):
        for key, own in KEYS.items():
            api = as_principal(key_policy(key), API)
            for action in ["kms:ReEncryptFrom", "kms:CreateGrant", "kms:PutKeyPolicy", "kms:ScheduleKeyDeletion",
                           "kms:GenerateDataKeyWithoutPlaintext", "kms:DisableKey"]:
                self.assertFalse(api.can(action, "*", purpose(own)), (key, action))

    def test_the_deploy_role_administers_but_never_uses_the_keys(self):
        for key, own in KEYS.items():
            deploy = as_principal(key_policy(key), DEPLOY)
            for action in ADMINISTER:
                self.assertTrue(deploy.can(action), (key, action))
            for action in USE:
                self.assertFalse(deploy.can(action, "*", purpose(own)), (key, action))

    def test_the_plan_role_reads_the_configuration_only(self):
        for key, own in KEYS.items():
            plan = as_principal(key_policy(key), PLAN)
            for action in READ:
                self.assertTrue(plan.can(action), (key, action))
            for action in USE + ["kms:PutKeyPolicy", "kms:ScheduleKeyDeletion"]:
                self.assertFalse(plan.can(action, "*", purpose(own)), (key, action))

    def test_the_account_administers_through_iam_but_never_uses_the_keys(self):
        # The root statement delegates to IAM, so a lost deploy role can't leave a key unmanageable.
        # It holds administration only: no IAM policy can ever grant use of a key.
        for key, own in KEYS.items():
            root = as_principal(key_policy(key), ROOT)
            for action in ADMINISTER:
                self.assertTrue(root.can(action), (key, action))
            for action in USE + ["kms:ReEncrypt*", "kms:GenerateDataKeyPair", "kms:GenerateDataKeyPairWithoutPlaintext"]:
                self.assertFalse(root.can(action, "*", purpose(own)), (key, action))

    def test_nobody_else_is_named_not_the_ops_or_backup_roles(self):
        for key, own in KEYS.items():
            for principal in (OPS, BACKUP, "*"):
                policy = as_principal(key_policy(key), principal)
                for action in USE + ADMINISTER:
                    self.assertFalse(policy.can(action, "*", purpose(own)), (key, principal, action))

    def test_only_the_api_role_is_ever_allowed_a_use_action(self):
        for key, own in KEYS.items():
            for s in key_policy(key):
                if s.effect != "Allow":
                    continue
                uses = [a for a in USE if Policy([s]).can(a, "*", purpose(own))]
                if uses:
                    ids = [i for p in s.principals for i in p.get("identifiers", [])]
                    self.assertEqual(ids, [API], (key, uses))


if __name__ == "__main__":
    unittest.main()
