"""Promises of the parameters module and how the stack feeds it, read from the HCL.

No AWS: the code is parsed. Run: python -m unittest discover infra/modules/parameters/tests
"""

import pathlib
import unittest

import hcl2

MODULES = pathlib.Path(__file__).resolve().parents[2]


def load(path: pathlib.Path) -> dict:
    with open(path) as handle:
        return hcl2.load(handle)


def unquote(value):
    return value.strip('"') if isinstance(value, str) else value


def ssm_parameters() -> dict:
    found = {}
    for block in load(MODULES / "parameters" / "main.tf").get("resource", []):
        for kind, resources in block.items():
            if unquote(kind) == "aws_ssm_parameter":
                found.update({unquote(name): body for name, body in resources.items()})
    return found


def module_call(name: str) -> dict:
    for block in load(MODULES / "stack" / "main.tf").get("module", []):
        for key, body in block.items():
            if unquote(key) == name:
                return {unquote(k): unquote(v) for k, v in body.items()}
    raise AssertionError(f"module {name} not called by the stack")


class Origins(unittest.TestCase):
    """The API refuses to start without APP_ORIGIN and DOCS_ORIGIN (settings.py). Both are
    known only once the stack exists, so the stack writes them: no hand step, no second apply."""

    def setUp(self):
        self.parameters = ssm_parameters()

    def test_app_origin_is_always_written_as_a_plain_string(self):
        app_origin = self.parameters["app_origin"]
        self.assertEqual(unquote(app_origin["name"]), "${local.prefix}/app-origin")
        self.assertEqual(unquote(app_origin["type"]), "String")
        self.assertNotIn("count", app_origin)

    def test_the_ops_function_gets_its_own_copy_of_the_app_origin(self):
        # The Email Queue worker puts Household Links and card addresses on it (Spec 4.5, #191).
        ops = self.parameters["ops_app_origin"]
        self.assertEqual(unquote(ops["name"]), "${local.prefix}/ops/app-origin")
        self.assertNotIn("count", ops)

    def test_docs_origin_is_always_written(self):
        docs_origin = self.parameters["docs_origin"]
        self.assertEqual(unquote(docs_origin["name"]), "${local.prefix}/docs-origin")
        self.assertNotIn("count", docs_origin)

    def test_the_stack_gives_the_api_the_origin_the_docs_edge_function_trusts(self):
        parameters, docs = module_call("parameters"), module_call("docs")
        self.assertEqual(parameters["app_origin"], "${local.app_origin}")
        self.assertEqual(docs["app_origin"], "${local.app_origin}")
        self.assertEqual(parameters["docs_origin"], "${module.docs.docs_origin}")

    def test_the_ses_configuration_set_is_written_for_the_api_and_the_queue_worker(self):
        # Every SES send names it, or no delivery events are published (Spec 4.5, #192).
        parameter = self.parameters["ses_configuration_set"]
        self.assertEqual(unquote(parameter["name"]), "${each.value}/ses-configuration-set")
        self.assertEqual(module_call("parameters")["ses_configuration_set"], "${module.email.configuration_set}")

    def test_email_from_domain_is_always_written(self):
        # EMAIL_PROVIDER=aws refuses to start without EMAIL_FROM_DOMAIN (providers/registry.py).
        email = self.parameters["email_from_domain"]
        # Both paths: the ops function reads its copy for the Email Queue worker (Spec 4.5).
        self.assertEqual(unquote(email["name"]), "${each.value}/email-from-domain")
        self.assertIn("${local.prefix}/ops", str(email["for_each"]))
        self.assertEqual(unquote(email["type"]), "String")
        self.assertNotIn("count", email)

    def test_the_stack_sends_from_the_domain_else_a_placeholder(self):
        self.assertEqual(module_call("parameters")["email_from_domain"], "${local.email_from_domain}")
        stack = (MODULES / "stack" / "main.tf").read_text()
        self.assertIn('email_from_domain = local.domain == null ? "email.invalid" : local.domain', stack)

    def test_no_secret_is_ever_created(self):
        for name, body in self.parameters.items():
            self.assertNotEqual(unquote(body["type"]), "SecureString", name)


class DataKeyArns(unittest.TestCase):
    """The AWS storage and sealed data providers refuse to start without the two key ARNs (#158)."""

    def test_both_key_arns_are_always_written_as_plain_strings(self):
        parameters = ssm_parameters()
        for name, path in (("id_proofs_key_arn", "id-proofs-key-arn"), ("health_notes_key_arn", "health-notes-key-arn")):
            self.assertEqual(unquote(parameters[name]["name"]), "${local.prefix}/" + path)
            self.assertEqual(unquote(parameters[name]["type"]), "String")
            self.assertNotIn("count", parameters[name])

    def test_the_stack_passes_the_keys_module_arns(self):
        parameters = module_call("parameters")
        self.assertEqual(parameters["id_proofs_key_arn"], "${module.keys.id_proofs_key_arn}")
        self.assertEqual(parameters["health_notes_key_arn"], "${module.keys.health_notes_key_arn}")



class BillReaderProfileId(unittest.TestCase):
    """Spec 7.2 (#256): the India profile id, the placeholder `unset` until model access is enabled (#258)."""

    def setUp(self):
        self.parameters = ssm_parameters()

    def test_the_profile_id_is_a_plain_string_with_the_placeholder_on_the_api_path(self):
        profile = self.parameters["bill_reader_profile_id"]
        self.assertEqual(unquote(profile["type"]), "String")
        self.assertEqual(unquote(profile["value"]), "unset")
        self.assertEqual(unquote(profile["name"]), "${local.prefix}/bill-reader-profile-id")

    def test_the_value_set_by_hand_is_never_overwritten(self):
        lifecycle = self.parameters["bill_reader_profile_id"]["lifecycle"]
        lifecycle = lifecycle[0] if isinstance(lifecycle, list) else lifecycle
        self.assertIn("value", str(lifecycle["ignore_changes"]))

class HeadcountModelIds(unittest.TestCase):
    """Spec 6c.1 (#310): the model and profile ids #312's person fills in, `unset` until then."""

    def setUp(self):
        self.headcount = ssm_parameters()["headcount"]

    def test_three_plain_strings_with_the_placeholder_on_the_api_path(self):
        self.assertEqual(unquote(self.headcount["name"]), "${local.prefix}/${each.value}")
        self.assertEqual(unquote(self.headcount["type"]), "String")
        self.assertEqual(unquote(self.headcount["value"]), "unset")
        for name in ("headcount-model-id", "headcount-profile-id", "headcount-fallback-profile-id"):
            self.assertIn(name, str(self.headcount["for_each"]))

    def test_the_values_set_by_hand_are_never_overwritten(self):
        lifecycle = self.headcount["lifecycle"]
        lifecycle = lifecycle[0] if isinstance(lifecycle, list) else lifecycle
        self.assertIn("value", str(lifecycle["ignore_changes"]))


if __name__ == "__main__":
    unittest.main()


class GoogleTranslation(unittest.TestCase):
    """Spec 4.2 (#166): the stack declares the Google project id with a placeholder, for the API and the
    ops function, and never declares the service account key (a SecureString entered by hand)."""

    def setUp(self):
        self.parameters = ssm_parameters()

    def test_the_project_id_is_a_plain_string_with_the_placeholder_for_both_paths(self):
        project = self.parameters["google_project_id"]
        self.assertEqual(unquote(project["type"]), "String")
        self.assertEqual(unquote(project["value"]), "unset")
        self.assertEqual(unquote(project["name"]), "${each.value}/google-project-id")
        self.assertIn("${local.prefix}/ops", str(project["for_each"]))

    def test_the_value_set_by_hand_is_never_overwritten(self):
        lifecycle = self.parameters["google_project_id"]["lifecycle"]
        lifecycle = lifecycle[0] if isinstance(lifecycle, list) else lifecycle
        self.assertIn("value", str(lifecycle["ignore_changes"]))

    def test_no_secure_string_and_no_translation_key_is_declared(self):
        for name, body in self.parameters.items():
            self.assertNotEqual(unquote(body.get("type")), "SecureString", name)
            self.assertNotIn("translation-key", str(body.get("name")), name)


class WarmPingSchedules(unittest.TestCase):
    """Spec 4.5 (#185): the API refuses to start without the schedule group, the scheduler role and
    its own ARN; the stack writes all three as plain strings."""

    def test_each_is_written_as_a_plain_string(self):
        parameters = ssm_parameters()
        for name, path in (
            ("schedule_group", "schedule-group"),
            ("scheduler_role_arn", "scheduler-role-arn"),
            ("warm_ping_target_arn", "warm-ping-target-arn"),
        ):
            self.assertEqual(unquote(parameters[name]["name"]), "${local.prefix}/" + path)
            self.assertEqual(unquote(parameters[name]["type"]), "String")
            self.assertNotIn("count", parameters[name])

    def test_the_stack_passes_the_schedulers_and_the_api_functions_names(self):
        parameters = module_call("parameters")
        self.assertEqual(parameters["schedule_group"], "${module.scheduler.schedule_group}")
        self.assertEqual(parameters["scheduler_role_arn"], "${module.scheduler.role_arn}")
        self.assertEqual(parameters["warm_ping_target_arn"], "${module.app.api_function_arn}")
        app = module_call("app")
        self.assertEqual(app["schedule_group"], "${module.scheduler.schedule_group}")
        self.assertEqual(app["scheduler_role_arn"], "${module.scheduler.role_arn}")
        self.assertEqual(app["scheduler_role_name"], "${module.scheduler.role_name}")


class GoogleMapsKey(unittest.TestCase):
    """Spec 6.1 (#301): the stack declares the Google Maps key with a placeholder for the API alone, so the
    API starts before the human setup; the real key is entered by hand and never overwritten."""

    def setUp(self):
        self.key = ssm_parameters()["google_maps_key"]

    def test_the_key_has_the_placeholder_at_the_api_path_only(self):
        self.assertEqual(unquote(self.key["name"]), "${local.prefix}/google-maps-key")
        self.assertEqual(unquote(self.key["value"]), "unset")
        self.assertNotIn("for_each", self.key)  # not under ops/: the ops function never searches places

    def test_the_value_and_type_set_by_hand_are_never_overwritten(self):
        lifecycle = self.key["lifecycle"]
        lifecycle = lifecycle[0] if isinstance(lifecycle, list) else lifecycle
        self.assertIn("value", str(lifecycle["ignore_changes"]))
        self.assertIn("type", str(lifecycle["ignore_changes"]))
