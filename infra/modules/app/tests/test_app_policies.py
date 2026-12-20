"""The app module's IAM policies around the ID Proofs and Health Notes keys (Spec 0.2, #158).

Read from the HCL with the bootstrap's IAM model, no AWS.
Run: python -m unittest discover infra/modules/app/tests
"""

import pathlib
import sys
import unittest

INFRA = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(INFRA / "bootstrap" / "tests"))

from iam_model import Root  # noqa: E402

MODULE = Root(INFRA / "modules" / "app")
API = MODULE.role("<var.prefix>api")
OPS = MODULE.role("<var.prefix>ops")
KEYS = {"id_proofs": "<var.id_proofs_key_arn>", "health_notes": "<var.health_notes_key_arn>"}
USE = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"]


def purpose(value: str) -> dict:
    return {"kms:EncryptionContext:purpose": value}


class DataKeys(unittest.TestCase):
    def test_the_api_uses_each_key_with_its_own_purpose_only(self):
        for own, key in KEYS.items():
            other = "health_notes" if own == "id_proofs" else "id_proofs"
            for action in USE:
                self.assertTrue(API.can(action, key, purpose(own)), (own, action))
                self.assertFalse(API.can(action, key), (own, action, "no purpose"))
                self.assertFalse(API.can(action, key, purpose(other)), (own, action, other))

    def test_the_api_cannot_manage_the_keys(self):
        for own, key in KEYS.items():
            for action in ("kms:PutKeyPolicy", "kms:CreateGrant", "kms:ScheduleKeyDeletion", "kms:ReEncryptFrom"):
                self.assertFalse(API.can(action, key, purpose(own)), (own, action))

    def test_the_ops_function_gets_no_use_of_the_keys(self):
        for own, key in KEYS.items():
            for action in USE + ["kms:DescribeKey", "kms:CreateGrant"]:
                self.assertFalse(OPS.can(action, key, purpose(own)), (own, action))


if __name__ == "__main__":
    unittest.main()
