"""The deploy runner's API half (Spec 0.1, #103): infrastructure, the image, the ops
function, switching the API and the smoke check.

Tests run through `run()` with the fake cloud (ECR, Lambda, S3, CloudFront), a fake
shell standing in for tofu, docker and npm, and a fake smoke check; both fakes write to
one call log so the order across them is visible. The boto3 adapter is exercised under
moto (ECR) and botocore's Stubber (Lambda). No AWS credential anywhere.
"""

import io
import json
import re
import uuid
from pathlib import Path

import pytest

from wedding_api import deploy_runner
from wedding_api.deploy_runner import FakeCloud, Settings

COMMIT = "0123456789abcdef0123456789abcdef01234567"
REGISTRY = "123456789012.dkr.ecr.ap-south-1.amazonaws.com"
STATE_BUCKET = "wedding-tofu-state-test"


def stack_outputs(environment):
    prefix = f"wedding-{environment}-"
    return {
        "url": "https://d111.cloudfront.net",
        "ecr_repository": f"{REGISTRY}/{prefix}app",
        "api_function": f"{prefix}api",
        "ops_function": f"{prefix}ops",
        "backup_function": f"{prefix}backup",
        "public_bucket": f"{prefix}public-1",
        "distribution_id": "EDIST",
        "docs_url": "https://d222.cloudfront.net",
        "docs_bucket": f"{prefix}docs-1",
        "docs_distribution_id": "EDOCS",
        "parameters_entered_by_hand": [],
    }


def a_plan(kind="main-to-staging", *, rollback=False, reuse=False):
    environment = "production" if kind == "production" else "staging"
    database = "reset-and-seed" if environment == "staging" else ("skip-migrations-rollback" if rollback else "migrate")
    steps = [] if reuse else ["build-image"]
    steps += ["build-web", "apply-infra", database]
    steps += [] if rollback else ["ensure-super-admin"]
    steps += ["switch-api", "publish-web", "smoke"]
    return {
        "decision": "go",
        "environment": environment,
        "rollback": rollback,
        "image": "reuse" if reuse else "build",
        "steps": steps,
        "request": {"kind": kind, "commit": COMMIT},
    }


class FakeShell:
    """Stands in for npm, tofu and docker. `tofu output -json` answers with the stack's
    outputs once the full stack is applied (none on an empty account)."""

    def __init__(self, log, environment="staging", applied=True, fail_on=None, cloud=None):
        self.log = log
        self.environment = environment
        self.applied = applied
        self.fail_on = fail_on
        self.cloud = cloud  # given: a targeted registry apply creates the registry there
        self.stdin = []

    def __call__(self, argv, cwd, *, stdin=None, capture=False):
        self.log.append(("run", tuple(argv)))
        if stdin is not None:
            self.stdin.append(stdin)
        if self.fail_on and argv[: len(self.fail_on)] == self.fail_on:
            raise deploy_runner.StepFailed(f"`{' '.join(argv)}` exited 1")
        if argv[:3] == ["npm", "run", "build"]:
            (cwd / "dist" / "assets").mkdir(parents=True, exist_ok=True)
            (cwd / "dist" / "index.html").write_text('<div id="root"></div>')
            (cwd / "dist" / "assets" / "index-B9x_kQ2a.js").write_text("1")
        if argv[0] == "tofu" and "apply" in argv:
            if "-target=module.stack.module.registry" in argv and self.cloud is not None:
                self.cloud.registries[f"wedding-{self.environment}-app"] = f"{REGISTRY}/wedding-{self.environment}-app"
                if "-target=module.stack.module.backup_registry" in argv:
                    name = f"wedding-{self.environment}-backup"
                    self.cloud.registries[name] = f"{REGISTRY}/{name}"
            elif not any(a.startswith("-target") for a in argv):
                self.applied = True
        if capture:
            assert argv[0] == "tofu" and argv[-2:] == ["output", "-json"]
            if not self.applied:
                return "{}"
            return json.dumps({"stack": {"sensitive": False, "value": stack_outputs(self.environment)}})
        return None


class FakeSmoke:
    def __init__(self, log, failures=()):
        self.log = log
        self.failures = list(failures)

    def __call__(self, base_url, environment, release):
        self.log.append(("smoke", base_url, environment, release))
        failure = self.failures.pop(0) if self.failures else None
        return [("config.json", None), ("api/health", failure)]


def a_cloud(environment="staging", *, registry=True, images=()):
    cloud = FakeCloud()
    if registry:
        cloud.registries[f"wedding-{environment}-app"] = f"{REGISTRY}/wedding-{environment}-app"
        cloud.registries[f"wedding-{environment}-backup"] = f"{REGISTRY}/wedding-{environment}-backup"
    cloud.images.update(images)
    return cloud


def run(tmp_path, plan, *, cloud=None, shell=None, smoke=None, dry_run=False, settings=None):
    environment = plan["environment"]
    cloud = cloud if cloud is not None else a_cloud(environment)
    shell = shell if shell is not None else FakeShell(cloud.calls, environment)
    smoke = smoke if smoke is not None else FakeSmoke(cloud.calls)
    (tmp_path / "web").mkdir(exist_ok=True)
    root = tmp_path / "infra" / environment
    if not root.exists():  # the target's OpenTofu root declares the backup image (Spec 0.3)
        root.mkdir(parents=True)
        (root / "main.tf").write_text('variable "backup_image_uri" {\n  type = string\n}\n')
    settings = settings or Settings(
        web_dir=tmp_path / "web", api_dir=tmp_path / "api", infra_dir=tmp_path / "infra", state_bucket=STATE_BUCKET,
        backup_dir=tmp_path / "ops" / "db-backup",
    )
    out = io.StringIO()
    code = deploy_runner.run(
        plan, settings, cloud=cloud, commands=shell, smoke=smoke, sleep=lambda s: None, dry_run=dry_run, out=out
    )
    return code, out.getvalue(), cloud, shell


def summary(calls, tmp_path):
    """The call log with paths shortened, npm and uploads folded."""
    lines = []
    for call in calls:
        if call[0] == "run":
            argv = [a.replace(str(tmp_path), "<tmp>") for a in call[1]]
            if argv[0] == "npm":
                continue
            lines.append(" ".join(argv))
        elif call[0] == "put":
            if not lines or lines[-1] != "put web files":
                lines.append("put web files")
        elif call[0] == "invoke":  # the run's request ID is fresh each run
            lines.append(f"invoke {call[1]} " + re.sub(r'"request_id": "[0-9a-f-]{36}"', '"request_id": <run>', call[2]))
        else:
            lines.append(" ".join(str(part) for part in call))
    return lines


def test_every_ops_invocation_carries_the_runs_request_id_which_the_run_prints(tmp_path):
    code, out, cloud, _ = run(tmp_path, a_plan("staging"))

    assert code == 0, out
    payloads = [json.loads(c[2]) for c in cloud.calls if c[0] == "invoke"]
    ids = {p["request_id"] for p in payloads}
    assert len(payloads) == 2 and len(ids) == 1
    [request_id] = ids
    assert str(uuid.UUID(request_id)) == request_id
    assert f"request ID {request_id}" in out


IMAGE = f"{REGISTRY}/wedding-staging-app:{COMMIT}"
BACKUP_IMAGE = f"{REGISTRY}/wedding-staging-backup:{COMMIT}"


def test_a_staging_deploy_runs_every_step_in_order_against_the_right_resources(tmp_path):
    code, out, cloud, shell = run(tmp_path, a_plan("main-to-staging"))

    assert code == 0, out
    init = f"tofu -chdir=<tmp>/infra/staging init -input=false -backend-config=bucket={STATE_BUCKET}"
    assert summary(cloud.calls, tmp_path) == [
        # build-image
        "registry_uri wedding-staging-app",
        "image_exists wedding-staging-app " + COMMIT,
        "registry_credentials",
        f"docker login --username AWS --password-stdin https://{REGISTRY}",
        f"docker build --platform linux/amd64 --provenance=false -t {IMAGE} <tmp>/api",
        f"docker push {IMAGE}",
        # build-image: the backup function's image, same Release, its own repository (Spec 0.3 #122)
        "registry_uri wedding-staging-backup",
        "image_exists wedding-staging-backup " + COMMIT,
        f"docker build --platform linux/amd64 --provenance=false -t {BACKUP_IMAGE} <tmp>/ops/db-backup",
        f"docker push {BACKUP_IMAGE}",
        # apply-infra
        init,
        f"tofu -chdir=<tmp>/infra/staging apply -input=false -auto-approve -var image_uri={IMAGE} "
        f"-var backup_image_uri={BACKUP_IMAGE}",
        # reset-and-seed: the ops function runs the new code first
        "tofu -chdir=<tmp>/infra/staging output -json",
        f"set_function_image wedding-staging-ops {IMAGE} {COMMIT}",
        'invoke wedding-staging-ops {"command": "reset-and-seed", "request_id": <run>}',
        'invoke wedding-staging-ops {"command": "ensure-super-admin", "request_id": <run>}',
        # switch-api, and the backup function with it
        f"set_function_image wedding-staging-api {IMAGE} {COMMIT}",
        f"set_function_image wedding-staging-backup {BACKUP_IMAGE} {COMMIT}",
        # publish-web, to the stack's bucket and distribution
        "put web files",
        "invalidate ('/index.html', '/config.json', '/sw.js', '/manifest.webmanifest', '/icons/*')",
        # smoke, last
        f"smoke https://d111.cloudfront.net staging {COMMIT}",
    ]
    assert ("wedding-staging-public-1", "index.html") in cloud.objects
    assert cloud.functions == {
        "wedding-staging-ops": {"image": IMAGE, "release": COMMIT},
        "wedding-staging-api": {"image": IMAGE, "release": COMMIT},
        "wedding-staging-backup": {"image": BACKUP_IMAGE, "release": COMMIT},
    }
    assert shell.stdin == [b"fake-ecr-password"] and "fake-ecr-password" not in out


def test_a_production_deploy_migrates_and_reuses_an_existing_image_without_building(tmp_path):
    image = f"{REGISTRY}/wedding-production-app:{COMMIT}"
    cloud = a_cloud("production", images={("wedding-production-app", COMMIT)})

    code, out, cloud, _ = run(tmp_path, a_plan("production", reuse=True), cloud=cloud)

    assert code == 0, out
    lines = summary(cloud.calls, tmp_path)
    assert not any(line.startswith("docker") for line in lines)
    assert (
        f"tofu -chdir=<tmp>/infra/production apply -input=false -auto-approve -var image_uri={image} "
        f"-var backup_image_uri={REGISTRY}/wedding-production-backup:{COMMIT}"
    ) in lines
    invokes = [line for line in lines if line.startswith("invoke")]
    assert invokes == [
        'invoke wedding-production-ops {"command": "migrate", "request_id": <run>}',
        'invoke wedding-production-ops {"command": "ensure-super-admin", "request_id": <run>}',
    ]
    assert cloud.functions["wedding-production-api"] == {"image": image, "release": COMMIT}


def test_a_rollback_leaves_the_database_alone_and_still_switches_both_functions(tmp_path):
    old = "fedcba9876543210fedcba9876543210fedcba98"
    plan = a_plan("production", rollback=True, reuse=True)
    plan["request"]["commit"] = old
    cloud = a_cloud("production", images={("wedding-production-app", old)})

    code, out, cloud, _ = run(tmp_path, plan, cloud=cloud)

    assert code == 0, out
    assert not [c for c in cloud.calls if c[0] == "invoke"]
    image = f"{REGISTRY}/wedding-production-app:{old}"
    assert cloud.functions == {
        "wedding-production-api": {"image": image, "release": old},
        "wedding-production-ops": {"image": image, "release": old},
    }
    assert "no migrations" in out


def test_a_refused_ops_command_fails_the_run_with_its_report_and_nothing_later_runs(tmp_path):
    # What the ops function answers when the Environment Marker says production
    # (behind the Web Adapter the report arrives as the body of a 500).
    report = {"command": "reset-and-seed", "result": "refused", "reason": "Environment Marker is production"}
    cloud = a_cloud()
    cloud.ops_failures["reset-and-seed"] = json.dumps({"statusCode": 500, "body": json.dumps(report)})

    code, out, cloud, _ = run(tmp_path, a_plan("main-to-staging"), cloud=cloud)

    assert code == 1
    assert 'FAIL reset-and-seed: the ops function failed (Unhandled): {"command": "reset-and-seed", "result": "refused"' in out
    assert "not run: ensure-super-admin, switch-api, publish-web, smoke" in out
    assert "wedding-staging-api" not in cloud.functions
    assert not [c for c in cloud.calls if c[0] in ("put", "smoke")]


def test_the_first_run_on_an_empty_account_applies_the_registry_then_the_rest_with_the_image(tmp_path):
    cloud = a_cloud(registry=False)
    shell = FakeShell(cloud.calls, applied=False, cloud=cloud)

    code, out, cloud, _ = run(tmp_path, a_plan("main-to-staging"), cloud=cloud, shell=shell)

    assert code == 0, out
    lines = summary(cloud.calls, tmp_path)
    target = (
        "tofu -chdir=<tmp>/infra/staging apply -input=false -auto-approve "
        "-target=module.stack.module.registry -target=module.stack.module.backup_registry"
    )
    full = (
        f"tofu -chdir=<tmp>/infra/staging apply -input=false -auto-approve -var image_uri={IMAGE} "
        f"-var backup_image_uri={BACKUP_IMAGE}"
    )
    assert lines.index(target) < lines.index(f"docker push {IMAGE}") < lines.index(full)
    assert lines.count("registry_uri wedding-staging-app") == 2
    assert sum(line.startswith("tofu -chdir=<tmp>/infra/staging init") for line in lines) == 1


def test_an_image_already_pushed_for_the_commit_is_not_built_again(tmp_path):
    # Tags are immutable: redeploying the same commit to staging must not fail on push.
    cloud = a_cloud(images={("wedding-staging-app", COMMIT), ("wedding-staging-backup", COMMIT)})

    code, out, cloud, _ = run(tmp_path, a_plan("branch-to-staging"), cloud=cloud)

    assert code == 0, out
    assert not [c for c in cloud.calls if c[0] == "run" and c[1][0] == "docker"]
    assert "already in the registry" in out


def test_a_failing_apply_stops_before_the_database_is_touched(tmp_path):
    cloud = a_cloud()
    shell = FakeShell(cloud.calls, fail_on=["tofu", f"-chdir={tmp_path}/infra/staging", "apply"])

    code, out, cloud, _ = run(tmp_path, a_plan(), cloud=cloud, shell=shell)

    assert code == 1
    assert "FAIL apply-infra:" in out
    assert not [c for c in cloud.calls if c[0] in ("invoke", "set_function_image")]


def test_a_failing_smoke_check_fails_the_run_after_retrying(tmp_path):
    cloud = a_cloud()
    smoke = FakeSmoke(cloud.calls, failures=["database is down (HTTP 503)"] * 10)

    code, out, cloud, _ = run(tmp_path, a_plan(), cloud=cloud, smoke=smoke)

    assert code == 1
    assert "FAIL smoke: api/health: database is down (HTTP 503)" in out
    assert [c[0] for c in cloud.calls][-1] == "smoke"
    assert sum(c[0] == "smoke" for c in cloud.calls) == 6


def test_a_smoke_check_that_passes_on_a_retry_passes(tmp_path):
    # CloudFront takes a moment to drop the old config.json after the invalidation.
    cloud = a_cloud()
    smoke = FakeSmoke(cloud.calls, failures=["release is 'old'"])

    code, out, _, _ = run(tmp_path, a_plan(), cloud=cloud, smoke=smoke)

    assert code == 0, out
    assert out.rstrip().endswith("ok   smoke")


def test_the_runner_never_reads_a_database_credential(tmp_path, monkeypatch):
    sentinel = "postgresql://owner:sentinel-password@db.example/postgres"
    for name in ("DATABASE_URL", "MIGRATOR_DATABASE_URL"):
        monkeypatch.setenv(name, sentinel)

    code, out, cloud, _ = run(tmp_path, a_plan())

    assert code == 0
    assert "sentinel-password" not in repr(cloud.calls) + out
    # Only the ops function touches the database: the runner has no way to reach SSM
    # or a database, and never mentions a credential.
    package = Path(deploy_runner.__file__).parent
    for module in ("deploy_runner.py", "deploy_aws.py"):
        source = (package / module).read_text()
        for word in ("ssm", "DATABASE_URL", "psycopg", "sqlalchemy", "/ops/"):
            assert word not in source, f"{module} mentions {word}"


def test_the_runner_module_imports_no_cloud_sdk():
    # ADR-012: the AWS SDK lives in deploy_aws.py (tests/test_provider_imports.py).
    source = Path(deploy_runner.__file__).read_text()
    assert "import boto3" not in source and "botocore" not in source


def test_settings_given_as_flags_win_over_the_stack_outputs(tmp_path):
    settings = Settings(
        web_dir=tmp_path / "web",
        api_dir=tmp_path / "api",
        infra_dir=tmp_path / "infra",
        state_bucket=STATE_BUCKET,
        web_bucket="given-bucket",
        distribution_id="EGIVEN",
        base_url="https://staging.example.org",
    )

    code, out, cloud, _ = run(tmp_path, a_plan(), settings=settings)

    assert code == 0, out
    assert ("given-bucket", "index.html") in cloud.objects
    assert cloud.invalidations[0]["distribution_id"] == "EGIVEN"
    assert ("smoke", "https://staging.example.org", "staging", COMMIT) in cloud.calls


def test_the_api_steps_need_the_state_bucket(tmp_path):
    settings = Settings(web_dir=tmp_path / "web", api_dir=tmp_path / "api", infra_dir=tmp_path / "infra")
    cloud = a_cloud()

    code, out, cloud, _ = run(tmp_path, a_plan(), cloud=cloud, settings=settings)

    assert code == 2
    assert "--state-bucket" in out
    assert cloud.calls == []


def test_dry_run_of_a_full_plan_touches_nothing(tmp_path):
    cloud = a_cloud()

    code, out, cloud, shell = run(tmp_path, a_plan(), cloud=cloud, dry_run=True)

    assert code == 0, out
    assert cloud.calls == []
    for step in a_plan()["steps"]:
        assert f"would {step}:" in out
    assert "invoke the ops function with reset-and-seed" in out
    assert "--provenance=false" in out


@pytest.mark.parametrize(
    "payload, shown",
    [
        ('{"statusCode":500,"body":"{\\"result\\": \\"refused\\"}"}', '{"result": "refused"}'),
        ('{"errorMessage": "Task timed out after 300.00 seconds", "errorType": "Sandbox.Timedout"}', "Task timed out"),
        ("not json", "not json"),
    ],
)
def test_an_ops_failure_shows_the_report_whatever_its_shape(payload, shown):
    assert shown in deploy_runner.ops_failure_message("Unhandled", payload)


# --- The boto3 adapter -------------------------------------------------------------------


@pytest.fixture
def aws_env(monkeypatch):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")


def test_the_boto3_adapter_finds_the_registry_and_images_under_moto(aws_env):
    import boto3
    from moto import mock_aws

    from wedding_api.deploy_aws import Boto3Cloud

    with mock_aws():
        cloud = Boto3Cloud()
        assert cloud.registry_uri("wedding-staging-app") is None
        ecr = boto3.client("ecr", region_name="ap-south-1")
        ecr.create_repository(repositoryName="wedding-staging-app")

        assert cloud.registry_uri("wedding-staging-app").endswith(".dkr.ecr.ap-south-1.amazonaws.com/wedding-staging-app")
        assert cloud.image_exists("wedding-staging-app", COMMIT) is False
        username, password, endpoint = cloud.registry_credentials()
        assert username == "AWS" and password and endpoint.startswith("https://")


def test_the_boto3_adapter_switches_a_function_and_keeps_its_other_variables():
    from botocore.stub import ANY, Stubber

    from wedding_api.deploy_aws import Boto3Cloud

    cloud = Boto3Cloud.__new__(Boto3Cloud)
    import boto3

    cloud._lambda = boto3.client("lambda", region_name="ap-south-1", aws_access_key_id="x", aws_secret_access_key="x")
    cloud._wait_delay = 0
    with Stubber(cloud._lambda) as stub:
        stub.add_response("update_function_code", {}, {"FunctionName": "f", "ImageUri": IMAGE, "Publish": False})
        stub.add_response("get_function_configuration", {"LastUpdateStatus": "Successful"}, {"FunctionName": "f"})
        stub.add_response(
            "get_function_configuration",
            {"Environment": {"Variables": {"APP_ENV": "staging", "RELEASE": "old"}}, "LastUpdateStatus": "Successful"},
            {"FunctionName": "f"},
        )
        stub.add_response(
            "update_function_configuration",
            {},
            {"FunctionName": "f", "Environment": {"Variables": {"APP_ENV": "staging", "RELEASE": COMMIT}}},
        )
        stub.add_response("get_function_configuration", {"LastUpdateStatus": "Successful"}, {"FunctionName": "f"})

        cloud.set_function_image("f", IMAGE, COMMIT)

        stub.assert_no_pending_responses()

    with Stubber(cloud._lambda) as stub:
        stub.add_response(
            "invoke",
            {"StatusCode": 200, "FunctionError": "Unhandled", "Payload": _stream(b'{"statusCode":500,"body":"x"}')},
            {"FunctionName": "f", "Payload": ANY},
        )
        assert cloud.invoke("f", {"command": "migrate"}) == ("Unhandled", '{"statusCode":500,"body":"x"}')


def test_the_boto3_adapter_fails_when_a_function_update_fails():
    import boto3
    from botocore.stub import Stubber

    from wedding_api.deploy_aws import Boto3Cloud

    cloud = Boto3Cloud.__new__(Boto3Cloud)
    cloud._lambda = boto3.client("lambda", region_name="ap-south-1", aws_access_key_id="x", aws_secret_access_key="x")
    cloud._wait_delay = 0
    with Stubber(cloud._lambda) as stub:
        stub.add_response("update_function_code", {}, {"FunctionName": "f", "ImageUri": IMAGE, "Publish": False})
        stub.add_response(
            "get_function_configuration",
            {"LastUpdateStatus": "Failed", "LastUpdateStatusReason": "image not found"},
            {"FunctionName": "f"},
        )
        with pytest.raises(RuntimeError, match="image not found"):
            cloud.set_function_image("f", IMAGE, COMMIT)


def _stream(data):
    from botocore.response import StreamingBody

    return StreamingBody(io.BytesIO(data), len(data))


# #109: the runner names the step that failed in a file, for the Production deploy log's
# roll back suggestion; a run where nothing failed leaves it empty.


def test_the_failed_step_is_written_for_the_deploy_log(tmp_path):
    cloud = a_cloud("production")
    smoke = FakeSmoke(cloud.calls, failures=["database is down (HTTP 503)"] * 10)
    result = tmp_path / "failed-step.txt"
    settings = Settings(
        web_dir=tmp_path / "web", api_dir=tmp_path / "api", infra_dir=tmp_path / "infra",
        state_bucket=STATE_BUCKET, failed_step_file=result,
    )

    code, _, _, _ = run(tmp_path, a_plan("production"), cloud=cloud, smoke=smoke, settings=settings)

    assert code == 1
    assert result.read_text() == "smoke\n"


def test_a_run_where_nothing_failed_leaves_the_failed_step_empty(tmp_path):
    result = tmp_path / "failed-step.txt"
    result.write_text("smoke\n")  # left from an earlier run
    settings = Settings(
        web_dir=tmp_path / "web", api_dir=tmp_path / "api", infra_dir=tmp_path / "infra",
        state_bucket=STATE_BUCKET, failed_step_file=result,
    )

    code, out, _, _ = run(tmp_path, a_plan("production"), cloud=a_cloud("production"), settings=settings)

    assert code == 0, out
    assert result.read_text() == ""


def test_a_rollback_to_the_previous_release_reuses_its_image_runs_no_database_command_and_passes_smoke(tmp_path):
    # Rolling back: the database is at a revision the old code doesn't know. No build, no
    # migrate, reset or ensure-super-admin: the ops function is never invoked, so the
    # database revision is what it was. The smoke check runs against the old Release.
    old = "fedcba9876543210fedcba9876543210fedcba98"
    plan = a_plan("production", rollback=True, reuse=True)
    plan["request"]["commit"] = old
    cloud = a_cloud("production", images={("wedding-production-app", old)})

    code, out, cloud, _ = run(tmp_path, plan, cloud=cloud)

    assert code == 0, out
    lines = summary(cloud.calls, tmp_path)
    assert not any(line.startswith("docker") for line in lines)
    assert not any(line.startswith("invoke") for line in lines)
    assert ("smoke", "https://d111.cloudfront.net", "production", old) in cloud.calls
    assert out.rstrip().endswith("ok   smoke")


@pytest.mark.parametrize("recipients, warned", [("", True), ("  ", True), (None, True), ("a@example.com,b@example.com", False)])
def test_apply_infra_says_when_the_alerts_topic_emails_nobody(tmp_path, recipients, warned):
    """Spec 0.3 #121: ALERT_EMAILS empty means the topic exists with no subscribers; say so."""
    settings = Settings(
        web_dir=tmp_path / "web", api_dir=tmp_path / "api", infra_dir=tmp_path / "infra",
        state_bucket=STATE_BUCKET, alert_emails=recipients,
    )
    code, out, _, _ = run(tmp_path, a_plan("main-to-staging"), settings=settings)

    assert code == 0, out
    assert ("ALERT_EMAILS is empty: the alerts topic emails nobody" in out) is warned
    assert "example.com" not in out  # addresses are never printed


# --- The backup image and the backup before migrating (Spec 0.3, #122) ---------------

PROD_IMAGE = f"{REGISTRY}/wedding-production-app:{COMMIT}"
PROD_BACKUP_IMAGE = f"{REGISTRY}/wedding-production-backup:{COMMIT}"
BACKUP_KEY = "db-backups/2027/01/10/backup-20270110T093000Z.sql.gz"


def production_plan_with_backup(**kwargs):
    plan = a_plan("production", **kwargs)
    plan["steps"].insert(plan["steps"].index("migrate"), "backup")
    return plan


def test_production_backs_up_with_the_releases_backup_code_right_before_migrating(tmp_path):
    cloud = a_cloud("production")
    cloud.backup_result = {"key": BACKUP_KEY, "bytes": 1234, "sha256": "ab" * 32, "taken_at": "2027-01-10T09:30:00+00:00"}
    key_file = tmp_path / "backup-key.txt"
    settings = Settings(
        web_dir=tmp_path / "web", api_dir=tmp_path / "api", infra_dir=tmp_path / "infra", state_bucket=STATE_BUCKET,
        backup_dir=tmp_path / "ops" / "db-backup", backup_key_file=key_file,
    )

    code, out, cloud, _ = run(tmp_path, production_plan_with_backup(), cloud=cloud, settings=settings)

    assert code == 0, out
    lines = summary(cloud.calls, tmp_path)
    backup_switch = lines.index(f"set_function_image wedding-production-backup {PROD_BACKUP_IMAGE} {COMMIT}")
    backup_invoke = lines.index("invoke wedding-production-backup {}")
    migrate = lines.index('invoke wedding-production-ops {"command": "migrate", "request_id": <run>}')
    assert backup_switch < backup_invoke < migrate
    assert f"backup: {BACKUP_KEY}" in out
    assert key_file.read_text() == f"{BACKUP_KEY}\n"
    # switched once per run: switch-api leaves it on the Release
    assert sum(line.startswith("set_function_image wedding-production-backup") for line in lines) == 1


@pytest.mark.parametrize(
    "failure, shown",
    [
        ({"errorMessage": "pg_dump failed with exit code 1: connection refused", "errorType": "RuntimeError"},
         "RuntimeError: pg_dump failed with exit code 1: connection refused"),
        ({"errorMessage": "Task timed out after 600.00 seconds", "errorType": "Sandbox.Timedout"},
         "Sandbox.Timedout: Task timed out after 600.00 seconds"),
    ],
)
def test_a_failed_backup_stops_the_deploy_before_migrating(tmp_path, failure, shown):
    cloud = a_cloud("production")
    cloud.backup_failure = json.dumps(failure)
    failed_step = tmp_path / "failed.txt"
    settings = Settings(
        web_dir=tmp_path / "web", api_dir=tmp_path / "api", infra_dir=tmp_path / "infra", state_bucket=STATE_BUCKET,
        backup_dir=tmp_path / "ops" / "db-backup", failed_step_file=failed_step,
    )

    code, out, cloud, _ = run(tmp_path, production_plan_with_backup(), cloud=cloud, settings=settings)

    assert code == 1
    assert f"FAIL backup: the backup function failed (Unhandled): {shown}" in out
    assert "not run: migrate" in out
    assert not any("migrate" in str(call) for call in cloud.calls if call[0] == "invoke")
    assert failed_step.read_text() == "backup\n"


def test_a_backup_invocation_that_times_out_fails_the_step(tmp_path):
    cloud = a_cloud("production")

    def times_out(function, payload):
        if function.endswith("-backup"):
            raise TimeoutError("Read timeout on endpoint URL")
        return None, "{}"

    cloud.invoke = times_out
    code, out, _, _ = run(tmp_path, production_plan_with_backup(), cloud=cloud)

    assert code == 1
    assert "FAIL backup: invoking wedding-production-backup failed: Read timeout" in out


def test_a_backup_answer_without_a_key_fails_the_step(tmp_path):
    cloud = a_cloud("production")
    cloud.backup_result = {"backup": "ok"}

    code, out, _, _ = run(tmp_path, production_plan_with_backup(), cloud=cloud)

    assert code == 1 and "FAIL backup: the backup function answered without a backup key" in out


def test_a_rollback_reuses_the_backup_image_of_that_release(tmp_path):
    cloud = a_cloud(
        "production",
        images={("wedding-production-app", COMMIT), ("wedding-production-backup", COMMIT)},
    )

    code, out, cloud, _ = run(tmp_path, a_plan("production", rollback=True, reuse=True), cloud=cloud)

    assert code == 0, out
    assert not any(line.startswith("docker") for line in summary(cloud.calls, tmp_path))
    assert cloud.functions["wedding-production-backup"] == {"image": PROD_BACKUP_IMAGE, "release": COMMIT}


def test_a_rollback_to_a_release_from_before_backup_images_leaves_the_backup_function_alone(tmp_path):
    cloud = a_cloud("production", images={("wedding-production-app", COMMIT)})

    code, out, cloud, _ = run(tmp_path, a_plan("production", rollback=True, reuse=True), cloud=cloud)

    assert code == 0, out
    assert "wedding-production-backup" not in cloud.functions
    assert "keeps its image: no backup image for this Release" in out


def test_the_first_run_on_an_empty_account_creates_both_registries_first(tmp_path):
    cloud = a_cloud("staging", registry=False)
    shell = FakeShell(cloud.calls, "staging", applied=False, cloud=cloud)

    code, out, cloud, _ = run(tmp_path, a_plan("main-to-staging"), cloud=cloud, shell=shell)

    assert code == 0, out
    lines = summary(cloud.calls, tmp_path)
    targeted = [line for line in lines if "-target=" in line]
    assert targeted == [
        "tofu -chdir=<tmp>/infra/staging apply -input=false -auto-approve "
        "-target=module.stack.module.registry -target=module.stack.module.backup_registry"
    ]
    assert f"docker push {BACKUP_IMAGE}" in lines


def test_dry_run_names_the_backup_image_and_step(tmp_path):
    code, out, cloud, _ = run(tmp_path, production_plan_with_backup(), dry_run=True)

    assert code == 0, out
    assert cloud.calls == []
    assert "would backup:" in out
    assert "ops/db-backup" in out


def test_the_boto3_adapter_waits_for_the_longest_backup():
    from wedding_api import deploy_aws

    # infra/modules/backup gives the function 600 seconds.
    assert deploy_aws.INVOKE_READ_TIMEOUT > 600


def test_a_root_from_before_backup_images_gets_no_backup_image_variable(tmp_path):
    """A rollback applies the target commit's infra/; a root that doesn't declare
    backup_image_uri would refuse the -var ("undeclared variable")."""
    root = tmp_path / "infra" / "production"
    root.mkdir(parents=True)
    (root / "main.tf").write_text('variable "image_uri" {\n  type = string\n}\n')
    cloud = a_cloud("production", images={("wedding-production-app", COMMIT)})

    code, out, cloud, _ = run(tmp_path, a_plan("production", rollback=True, reuse=True), cloud=cloud)

    assert code == 0, out
    applies = [line for line in summary(cloud.calls, tmp_path) if " apply " in line]
    assert applies == [f"tofu -chdir=<tmp>/infra/production apply -input=false -auto-approve -var image_uri={PROD_IMAGE}"]
