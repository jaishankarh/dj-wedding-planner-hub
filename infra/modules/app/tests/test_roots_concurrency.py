"""What each root reserves for its Lambda functions, read from the HCL.

A new AWS account's Lambda quota is 10 and AWS keeps 10 unreserved, so any reservation
fails the apply (the first staging deploy, 2026-12-20). Staging holds seed data only and
reserves nothing. Production reserves nothing either until the quota is raised (ADR-013,
2026-12-23).
"""

import pathlib
import unittest

import hcl2

INFRA = pathlib.Path(__file__).resolve().parents[3]


def stack_call(root: str) -> dict:
    with open(INFRA / root / "main.tf") as handle:
        for block in hcl2.load(handle).get("module", []):
            for name, body in block.items():
                if name.strip('"') == "stack":
                    return body
    raise AssertionError(f"{root} calls no stack module")


class Concurrency(unittest.TestCase):
    def test_staging_reserves_nothing_so_a_new_account_can_apply_it(self):
        stack = stack_call("staging")
        self.assertIsNone(stack["api_reserved_concurrency"])
        self.assertIsNone(stack["ops_reserved_concurrency"])

    def test_production_reserves_nothing_until_the_quota_is_raised(self):
        stack = stack_call("production")
        self.assertIsNone(stack["api_reserved_concurrency"])
        self.assertIsNone(stack["ops_reserved_concurrency"])
        self.assertIsNone(stack["backup_reserved_concurrency"])


if __name__ == "__main__":
    unittest.main()
