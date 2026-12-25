"""Least privilege of the functions' IAM roles and the scheduler's, read from the HCL (#157).

The policies are rendered offline by the bootstrap's IAM model (infra/bootstrap/tests/
iam_model.py), with the module inputs the stack passes for staging. A widened policy (the API
reaching the migrator credential, a wildcard action on data, a scheduler that can do more than
invoke its targets) fails CI's `tofu-validate`.

Run: python -m unittest discover infra/modules/app/tests
"""

import pathlib
import sys
import unittest

MODULES = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(MODULES.parent / "bootstrap" / "tests"))

from iam_model import ACCOUNT_ID, REGION, Root  # noqa: E402

PREFIX = "wedding-staging-"
API_PATH = "/wedding/staging"  # module.parameters.api_path
OPS_PATH = "/wedding/staging/ops"  # module.parameters.ops_path
SSM = f"arn:aws:ssm:{REGION}:{ACCOUNT_ID}:parameter"
SSM_READS = ("ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath")

# Services that hold or open the wedding's data: no function gets a wildcard action or
# resource on them.
DATA_SERVICES = ("s3", "ssm", "kms", "ses", "secretsmanager", "dynamodb", "rds", "rds-data", "logs")

APP = Root(
    MODULES / "app",
    {
        "prefix": PREFIX,
        "environment": "staging",
        "api_parameter_path": API_PATH,
        "ops_parameter_path": OPS_PATH,
        "private_bucket_arn": "arn:aws:s3:::wedding-staging-private",
        "public_bucket_arn": "arn:aws:s3:::wedding-staging-public",
        "private_key_arn": f"arn:aws:kms:{REGION}:{ACCOUNT_ID}:key/private",
        "ses_configuration_set_arn": f"arn:aws:ses:{REGION}:{ACCOUNT_ID}:configuration-set/wedding-staging-mail",
        "permissions_boundary_arn": f"arn:aws:iam::{ACCOUNT_ID}:policy/wedding-boundary-staging",
    },
)
SCHEDULER = Root(
    MODULES / "scheduler",
    {"prefix": PREFIX, "permissions_boundary_arn": f"arn:aws:iam::{ACCOUNT_ID}:policy/wedding-boundary-staging"},
)
FUNCTION_ROLES = {"api": APP.role(f"{PREFIX}api"), "ops": APP.role(f"{PREFIX}ops")}


def allows(role):
    return [s for s in role.policy.statements if s.effect == "Allow"]


class ApiNeverTheMigratorCredential(unittest.TestCase):
    def setUp(self):
        self.api = FUNCTION_ROLES["api"]

    def test_the_api_reads_its_own_parameters(self):
        for action in SSM_READS:
            self.assertTrue(self.api.can(action, f"{SSM}{API_PATH}/database-url"), action)

    def test_the_api_is_denied_every_ops_parameter(self):
        for resource in (f"{SSM}{OPS_PATH}", f"{SSM}{OPS_PATH}/migrator-database-url", f"{SSM}{OPS_PATH}/super-admin-email"):
            for action in (*SSM_READS, "ssm:PutParameter", "ssm:DeleteParameter"):
                self.assertFalse(self.api.can(action, resource), f"{action} {resource}")

    def test_the_denial_is_explicit_so_no_later_allow_can_widen_it(self):
        denied = [s for s in self.api.policy.statements if s.effect == "Deny"]
        self.assertTrue(any(f"{SSM}{OPS_PATH}/*" in s.resources and "ssm:*" in s.actions for s in denied))

    def test_the_ops_function_reads_only_the_ops_parameters(self):
        ops = FUNCTION_ROLES["ops"]
        self.assertTrue(ops.can("ssm:GetParametersByPath", f"{SSM}{OPS_PATH}"))
        self.assertFalse(ops.can("ssm:GetParameter", f"{SSM}{API_PATH}/code-hash-key"))
        self.assertFalse(ops.can("ssm:GetParameter", f"{SSM}{API_PATH}/database-url"))


class SendingWithListManagement(unittest.TestCase):
    """ADR-029: a Bulk Invitation names the account's contact list; neither function may change it."""

    def test_both_senders_may_send_with_the_contact_list_and_nothing_else_on_it(self):
        contact_list = f"arn:aws:ses:{REGION}:{ACCOUNT_ID}:contact-list/wedding"
        for name, role in FUNCTION_ROLES.items():
            self.assertTrue(role.can("ses:SendEmail", contact_list), name)
            for action in ("ses:UpdateContact", "ses:DeleteContact", "ses:DeleteContactList", "ses:UpdateContactList"):
                self.assertFalse(role.can(action, contact_list), f"{name} {action}")


class LinkHashKey(unittest.TestCase):
    """Bulk emails (#191): the queue worker reads the one key Household Links are hashed with."""

    KEY = f"{SSM}{API_PATH}/link-hash-key"

    def test_the_ops_function_reads_that_one_api_parameter_and_cannot_write_it(self):
        ops = FUNCTION_ROLES["ops"]
        self.assertTrue(ops.can("ssm:GetParameter", self.KEY))
        self.assertFalse(ops.can("ssm:PutParameter", self.KEY))
        self.assertFalse(ops.can("ssm:DeleteParameter", self.KEY))
        self.assertFalse(ops.can("ssm:GetParametersByPath", f"{SSM}{API_PATH}"))


class GmailRefreshToken(unittest.TestCase):
    """Connect Gmail (#188): the API may put and delete exactly one parameter; the queue worker may read it."""

    TOKEN = f"{SSM}{API_PATH}/gmail/refresh-token"

    def test_the_api_may_put_and_delete_that_one_parameter(self):
        for action in ("ssm:PutParameter", "ssm:DeleteParameter"):
            self.assertTrue(FUNCTION_ROLES["api"].can(action, self.TOKEN), action)

    def test_the_api_may_put_and_delete_nothing_else(self):
        for resource in (f"{SSM}{API_PATH}/code-hash-key", f"{SSM}{API_PATH}/gmail/other", f"{SSM}{API_PATH}/gmail", f"{SSM}{API_PATH}/*"):
            for action in ("ssm:PutParameter", "ssm:DeleteParameter"):
                self.assertFalse(FUNCTION_ROLES["api"].can(action, resource), f"{action} {resource}")

    def test_the_ops_function_reads_that_one_parameter_and_cannot_write_it(self):
        ops = FUNCTION_ROLES["ops"]
        self.assertTrue(ops.can("ssm:GetParameter", self.TOKEN))
        self.assertFalse(ops.can("ssm:PutParameter", self.TOKEN))
        self.assertFalse(ops.can("ssm:DeleteParameter", self.TOKEN))
        self.assertFalse(ops.can("ssm:GetParameter", f"{SSM}{API_PATH}/gmail/other"))


class NoWildcardsOnData(unittest.TestCase):
    def test_no_function_allows_a_wildcard_action_on_a_data_service(self):
        for name, role in FUNCTION_ROLES.items():
            for statement in allows(role):
                self.assertEqual(statement.not_actions, [], f"{name}: NotAction in an Allow")
                for action in statement.actions:
                    service, _, verb = action.partition(":")
                    self.assertNotEqual(action, "*", f"{name}: Action *")
                    if service in DATA_SERVICES:
                        self.assertNotEqual(verb, "*", f"{name}: {action}")

    def test_no_function_allows_a_data_service_on_every_resource(self):
        for name, role in FUNCTION_ROLES.items():
            for statement in allows(role):
                services = {a.partition(":")[0] for a in statement.actions}
                if services & set(DATA_SERVICES):
                    self.assertNotIn("*", statement.resources, f"{name}: {statement.actions} on *")
                    self.assertEqual(statement.not_resources, [], f"{name}: NotResource in an Allow")

    def test_neither_function_can_change_iam_or_its_own_code(self):
        for name, role in FUNCTION_ROLES.items():
            for action in ("iam:PutRolePolicy", "iam:AttachRolePolicy", "lambda:UpdateFunctionCode", "kms:PutKeyPolicy"):
                self.assertFalse(role.can(action, "*"), f"{name}: {action}")

    def test_every_function_role_carries_the_permissions_boundary(self):
        for name, role in FUNCTION_ROLES.items():
            self.assertTrue((role.permissions_boundary or "").endswith(":policy/wedding-boundary-staging"), name)



BEDROCK = f"arn:aws:bedrock:{REGION}:{ACCOUNT_ID}:inference-profile"
INDIA_PROFILE = f"{BEDROCK}/in.anthropic.claude-test-v1:0"


def model(region, name="anthropic.claude-test-v1:0"):
    return f"arn:aws:bedrock:{region}::foundation-model/{name}"


class BillReadingOnlyThroughTheIndiaProfile(unittest.TestCase):
    """ADR-025, Spec 7.2 (#256): Claude only through the India inference profile, whose models run
    in Mumbai or Hyderabad; never a model called directly, another profile or another region."""

    def setUp(self):
        self.api = FUNCTION_ROLES["api"]

    def test_the_api_invokes_the_india_profile(self):
        self.assertTrue(self.api.can("bedrock:InvokeModel", INDIA_PROFILE))

    def test_the_profile_reaches_its_models_in_mumbai_and_hyderabad(self):
        via_india = {"bedrock:InferenceProfileArn": INDIA_PROFILE}
        for region in ("ap-south-1", "ap-south-2"):
            self.assertTrue(self.api.can("bedrock:InvokeModel", model(region), via_india), region)

    def test_no_model_is_called_directly(self):
        for region in ("ap-south-1", "ap-south-2"):
            self.assertFalse(self.api.can("bedrock:InvokeModel", model(region)), region)

    def test_no_other_profile_or_region(self):
        for profile in ("apac", "global", "us", "eu", "jp", "au"):
            arn = f"{BEDROCK}/{profile}.anthropic.claude-test-v1:0"
            self.assertFalse(self.api.can("bedrock:InvokeModel", arn), profile)
            self.assertFalse(
                self.api.can("bedrock:InvokeModel", model("ap-south-1"), {"bedrock:InferenceProfileArn": arn}), profile
            )
        for region in ("ap-southeast-1", "ap-northeast-1", "us-east-1"):
            via_india = {"bedrock:InferenceProfileArn": INDIA_PROFILE}
            self.assertFalse(self.api.can("bedrock:InvokeModel", model(region), via_india), region)
        self.assertFalse(self.api.can("bedrock:InvokeModel", f"{BEDROCK}/in.openai.gpt-test"))

    def test_the_only_bedrock_action_is_invoke_model(self):
        actions = {a for s in allows(self.api) for a in s.actions if a.startswith("bedrock:")}
        self.assertEqual(actions, {"bedrock:InvokeModel"})
        for statement in allows(self.api):
            if "bedrock:InvokeModel" in statement.actions:
                for resource in statement.resources:
                    self.assertRegex(
                        resource,
                        r"^arn:aws:bedrock:(ap-south-1:\d{12}:inference-profile/in\.anthropic\.|ap-south-[12]::foundation-model/anthropic\.)",
                    )

    def test_the_ops_function_never_calls_a_model(self):
        ops = FUNCTION_ROLES["ops"]
        self.assertFalse(ops.can("bedrock:InvokeModel", INDIA_PROFILE))
        self.assertFalse(ops.can("bedrock:InvokeModel", model("ap-south-1"), {"bedrock:InferenceProfileArn": INDIA_PROFILE}))

GLOBAL_PROFILE = f"{BEDROCK}/global.anthropic.claude-test-v1:0"
FALLBACK_MODELS = (model("ap-south-1"), model(""))  # a global profile's model ARNs: here and region-less


def api_with_fallback(profile_id):
    return Root(MODULES / "app", {**APP.variables, "headcount_fallback_profile_id": profile_id}).role(f"{PREFIX}api")


class HeadcountFallbackOnlyWhenNamed(unittest.TestCase):
    """ADR-018 §4, Spec 6c.1 (#310): a global profile is callable only once a person has named it."""

    def test_unset_or_anything_but_a_claude_global_profile_grants_nothing(self):
        for value in ("unset", "apac.anthropic.claude-test-v1:0", "us.anthropic.claude-test-v1:0"):
            role = api_with_fallback(value)
            for profile in (GLOBAL_PROFILE, f"{BEDROCK}/{value}"):
                self.assertFalse(role.can("bedrock:InvokeModel", profile), value)

    def test_named_that_one_profile_and_its_models_only_through_it(self):
        role = api_with_fallback("global.anthropic.claude-test-v1:0")
        via = {"bedrock:InferenceProfileArn": GLOBAL_PROFILE}
        self.assertTrue(role.can("bedrock:InvokeModel", GLOBAL_PROFILE))
        for arn in FALLBACK_MODELS:
            self.assertTrue(role.can("bedrock:InvokeModel", arn, via), arn)
            self.assertFalse(role.can("bedrock:InvokeModel", arn, {"bedrock:InferenceProfileArn": f"{GLOBAL_PROFILE}x"}), arn)
        self.assertFalse(role.can("bedrock:InvokeModel", model("")), "never a model directly")
        self.assertFalse(role.can("bedrock:InvokeModel", f"{BEDROCK}/global.anthropic.other"))


class SchedulerOnlyInvokesItsTargets(unittest.TestCase):
    def setUp(self):
        self.role = SCHEDULER.role(f"{PREFIX}scheduler")

    def test_only_eventbridge_scheduler_can_assume_it(self):
        services = [p for s in self.role.trust for p in s.principals]
        self.assertEqual(
            [identifier for p in services for identifier in p["identifiers"]], ["scheduler.amazonaws.com"]
        )

    def test_every_allow_is_an_invoke_of_a_named_function(self):
        # No permissions yet; a slice that adds a schedule adds the one invoke it needs.
        for statement in allows(self.role):
            self.assertEqual(statement.not_actions, [])
            self.assertTrue(set(statement.actions) <= {"lambda:InvokeFunction"}, statement.actions)
            for resource in statement.resources:
                self.assertTrue(resource.startswith(f"arn:aws:lambda:{REGION}:{ACCOUNT_ID}:function:{PREFIX}"), resource)
                self.assertNotIn("*", resource)

    def test_it_cannot_read_data_or_parameters(self):
        for action, resource in (
            ("ssm:GetParameter", f"{SSM}{OPS_PATH}/migrator-database-url"),
            ("s3:GetObject", "arn:aws:s3:::wedding-staging-private/x"),
            ("kms:Decrypt", f"arn:aws:kms:{REGION}:{ACCOUNT_ID}:key/private"),
        ):
            self.assertFalse(self.role.can(action, resource), action)

    def test_it_carries_the_permissions_boundary(self):
        self.assertTrue((self.role.permissions_boundary or "").endswith(":policy/wedding-boundary-staging"))


if __name__ == "__main__":
    unittest.main()
