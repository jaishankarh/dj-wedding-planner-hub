"""The deploy runner: executes a Deploy Plan's steps against one environment (Spec 0.1).

#102 builds the web half (`build-web`, `publish-web`). Tests run through `run()` with a
fake object store and CDN and a fake command runner standing in for npm; the boto3
adapter is exercised under moto. No AWS credential anywhere.
"""

import io
import json

from wedding_api import deploy_runner
from wedding_api.deploy_runner import FakeCloud, Settings

COMMIT = "0123456789abcdef0123456789abcdef01234567"


def a_plan(environment="staging", steps=("build-web", "publish-web"), decision="go"):
    return {
        "decision": decision,
        "environment": environment,
        "steps": list(steps),
        "request": {"kind": "main-to-staging" if environment == "staging" else "production", "commit": COMMIT},
    }


class FakeCommands:
    """Stands in for npm: `npm run build` writes a small Vite-shaped bundle into dist/."""

    def __init__(self, fail_on=None):
        self.ran = []
        self.fail_on = fail_on

    def __call__(self, argv, cwd):
        self.ran.append((list(argv), cwd))
        if self.fail_on and argv[: len(self.fail_on)] == self.fail_on:
            raise deploy_runner.StepFailed(f"{' '.join(argv)} exited 1")
        if argv[:3] == ["npm", "run", "build"]:
            dist = cwd / "dist"
            (dist / "assets").mkdir(parents=True, exist_ok=True)
            (dist / "index.html").write_text('<div id="root"></div><script src="/assets/index-B9x_kQ2a.js"></script>')
            (dist / "assets" / "index-B9x_kQ2a.js").write_text("console.log(1)")
            (dist / "assets" / "index-Cq3-Lm0Z.css").write_text("body{}")


def run(tmp_path, plan, *, cloud=None, commands=None, dry_run=False, only=None):
    cloud = cloud if cloud is not None else FakeCloud()
    commands = commands if commands is not None else FakeCommands()
    out = io.StringIO()
    settings = Settings(
        web_dir=tmp_path / "web", web_bucket="wedding-staging-public-1", distribution_id="E123", only=only
    )
    (tmp_path / "web").mkdir(exist_ok=True)
    code = deploy_runner.run(plan, settings, cloud=cloud, commands=commands, dry_run=dry_run, out=out)
    return code, out.getvalue(), cloud, commands


def test_config_json_carries_exactly_the_environment_and_release(tmp_path):
    code, _, cloud, _ = run(tmp_path, a_plan("staging"))

    assert code == 0
    body = cloud.objects[("wedding-staging-public-1", "config.json")]["body"]
    assert json.loads(body) == {"environment": "staging", "release": COMMIT, "apiBase": "/api"}


def test_production_config_says_production_so_no_test_banner(tmp_path):
    # The web app shows the TEST banner exactly when /config.json says staging
    # (web/src/EnvBanner.test.tsx); the runner's job is to write the right environment.
    _, _, cloud, _ = run(tmp_path, a_plan("production"))

    assert json.loads(cloud.objects[("wedding-staging-public-1", "config.json")]["body"])["environment"] == "production"


def test_build_web_runs_npm_in_the_web_dir_and_writes_config_next_to_the_bundle(tmp_path):
    _, _, _, commands = run(tmp_path, a_plan("staging"), only=["build-web"])

    assert commands.ran == [(["npm", "ci"], tmp_path / "web"), (["npm", "run", "build"], tmp_path / "web")]
    assert json.loads((tmp_path / "web" / "dist" / "config.json").read_text()) == {
        "environment": "staging",
        "release": COMMIT,
        "apiBase": "/api",
    }


def test_hashed_assets_are_immutable_and_the_page_and_config_are_not_cached(tmp_path):
    _, _, cloud, _ = run(tmp_path, a_plan())

    headers = {key: o["cache_control"] for (_, key), o in cloud.objects.items()}
    assert headers == {
        "assets/index-B9x_kQ2a.js": "public, max-age=31536000, immutable",
        "assets/index-Cq3-Lm0Z.css": "public, max-age=31536000, immutable",
        "config.json": "no-cache",
        "index.html": "no-cache",
    }
    types = {key: o["content_type"] for (_, key), o in cloud.objects.items()}
    assert types["index.html"].startswith("text/html")
    assert types["config.json"] == "application/json"
    assert types["assets/index-B9x_kQ2a.js"].startswith("text/javascript")


def test_nothing_else_in_the_bundle_is_uploaded(tmp_path):
    class ExtraFiles(FakeCommands):
        def __call__(self, argv, cwd):
            super().__call__(argv, cwd)
            if argv[:3] == ["npm", "run", "build"]:
                (cwd / "dist" / "stats.html").write_text("x")
                (cwd / "dist" / "assets" / "unhashed.js").write_text("x")

    _, out, cloud, _ = run(tmp_path, a_plan(), commands=ExtraFiles())

    keys = {key for (_, key) in cloud.objects}
    assert "stats.html" not in keys and "assets/unhashed.js" not in keys
    assert "skipped stats.html" in out and "skipped assets/unhashed.js" in out


def test_index_html_goes_last_and_nothing_is_deleted(tmp_path):
    cloud = FakeCloud()
    cloud.objects[("wedding-staging-public-1", "assets/index-OLDhash1.js")] = {"body": b"old"}

    run(tmp_path, a_plan(), cloud=cloud)

    puts = [key for kind, key in cloud.calls if kind == "put"]
    assert puts[-1] == "index.html"
    assert puts.index("config.json") > max(puts.index(k) for k in puts if k.startswith("assets/"))
    assert ("wedding-staging-public-1", "assets/index-OLDhash1.js") in cloud.objects
    assert cloud.calls[-1][0] == "invalidate"


class InstallableBuild(FakeCommands):
    """The Installable Web App's build (Spec 8.2, #259): vite-plugin-pwa adds the service
    worker, the manifest and the icons next to the hashed assets."""

    def __call__(self, argv, cwd):
        super().__call__(argv, cwd)
        if argv[:3] == ["npm", "run", "build"]:
            dist = cwd / "dist"
            (dist / "sw.js").write_text("self.__WB_MANIFEST")
            (dist / "manifest.webmanifest").write_text('{"name": "DJ Wedding"}')
            (dist / "icons").mkdir(exist_ok=True)
            for name in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
                (dist / "icons" / name).write_bytes(b"\x89PNG")


def test_the_service_worker_is_never_cached_and_goes_up_after_the_page(tmp_path):
    # A service worker published before its index.html would precache the old page
    # under the new revision; a cached one would hold every phone on the old shell.
    _, _, cloud, _ = run(tmp_path, a_plan(), commands=InstallableBuild())

    sw = cloud.objects[("wedding-staging-public-1", "sw.js")]
    assert sw["cache_control"] == "no-cache"
    assert sw["content_type"].startswith("text/javascript")
    puts = [key for kind, key in cloud.calls if kind == "put"]
    assert puts[-2:] == ["index.html", "sw.js"]


def test_the_manifest_has_a_short_cache_and_the_icons_a_day(tmp_path):
    _, out, cloud, _ = run(tmp_path, a_plan(), commands=InstallableBuild())

    manifest = cloud.objects[("wedding-staging-public-1", "manifest.webmanifest")]
    assert manifest["cache_control"] == "public, max-age=300"
    assert manifest["content_type"] == "application/manifest+json"
    for name in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
        icon = cloud.objects[("wedding-staging-public-1", f"icons/{name}")]
        assert icon["cache_control"] == "public, max-age=86400"
        assert icon["content_type"] == "image/png"
    assert "skipped" not in out


def test_cloudfront_is_invalidated_for_the_unhashed_files_only(tmp_path):
    _, _, cloud, _ = run(tmp_path, a_plan())

    assert cloud.invalidations == [{"distribution_id": "E123", "paths": ["/index.html", "/config.json", "/sw.js", "/manifest.webmanifest", "/icons/*"]}]


def test_dry_run_prints_the_steps_and_touches_nothing(tmp_path):
    cloud, commands = FakeCloud(), FakeCommands()

    code, out, _, _ = run(tmp_path, a_plan(), cloud=cloud, commands=commands, dry_run=True)

    assert code == 0
    assert cloud.calls == [] and commands.ran == []
    assert not (tmp_path / "web" / "dist").exists()
    assert "would build-web:" in out and "would publish-web:" in out
    assert "npm run build" in out and "/index.html /config.json" in out


def test_a_failing_build_stops_the_run_with_a_clear_message(tmp_path):
    cloud = FakeCloud()

    code, out, _, _ = run(tmp_path, a_plan(), cloud=cloud, commands=FakeCommands(fail_on=["npm", "run", "build"]))

    assert code == 1
    assert "FAIL build-web: npm run build exited 1" in out
    assert "not run: publish-web" in out
    assert cloud.calls == []


def test_a_failing_upload_stops_before_the_new_page_goes_live(tmp_path):
    cloud = FakeCloud(fail_on_key="config.json")

    code, out, _, _ = run(tmp_path, a_plan(), cloud=cloud)

    assert code == 1
    assert "FAIL publish-web: uploading config.json" in out
    assert ("put", "index.html") not in cloud.calls and cloud.invalidations == []


def test_steps_this_runner_lacks_are_listed_and_nothing_runs(tmp_path):
    plan = a_plan(steps=["build-web", "launch-fireworks", "publish-web", "send-sweets"])
    commands = FakeCommands()

    code, out, _, _ = run(tmp_path, plan, commands=commands)

    assert code == 2
    assert "steps not implemented by this runner: launch-fireworks, send-sweets" in out
    assert commands.ran == []


def test_only_runs_a_subset_of_the_plan_in_plan_order(tmp_path):
    plan = a_plan(steps=["build-image", "build-web", "apply-infra", "migrate", "switch-api", "publish-web", "smoke"])

    code, out, cloud, _ = run(tmp_path, plan, only=["publish-web", "build-web"])

    assert code == 0
    assert out.index("--- build-web") < out.index("--- publish-web")
    assert ("wedding-staging-public-1", "index.html") in cloud.objects


def test_a_stopped_plan_runs_nothing(tmp_path):
    code, out, _, commands = run(tmp_path, a_plan(decision="stop", steps=[]))

    assert code == 2 and "not 'go'" in out and commands.ran == []


def test_publish_web_needs_the_bucket_and_distribution(tmp_path):
    out = io.StringIO()
    settings = Settings(web_dir=tmp_path, web_bucket=None, distribution_id=None)

    code = deploy_runner.run(a_plan(), settings, cloud=FakeCloud(), commands=FakeCommands(), out=out)

    assert code == 2
    assert "missing settings for these steps: --distribution-id, --web-bucket" in out.getvalue()


def test_the_boto3_adapter_sets_cache_headers_and_invalidates_under_moto(monkeypatch):
    import boto3
    from moto import mock_aws

    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        s3 = boto3.client("s3", region_name="ap-south-1")
        s3.create_bucket(Bucket="web", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        cloudfront = boto3.client("cloudfront", region_name="ap-south-1")
        origin = {"Id": "o", "DomainName": "web.s3.ap-south-1.amazonaws.com", "S3OriginConfig": {"OriginAccessIdentity": ""}}
        distribution = cloudfront.create_distribution(
            DistributionConfig={
                "CallerReference": "t",
                "Comment": "",
                "Enabled": True,
                "Origins": {"Quantity": 1, "Items": [origin]},
                "DefaultCacheBehavior": {"TargetOriginId": "o", "ViewerProtocolPolicy": "redirect-to-https", "TrustedSigners": {"Enabled": False, "Quantity": 0}, "ForwardedValues": {"QueryString": False, "Cookies": {"Forward": "none"}}, "MinTTL": 0},
            }
        )["Distribution"]["Id"]

        from wedding_api.deploy_aws import Boto3Cloud

        cloud = Boto3Cloud()
        cloud.put_object("web", "index.html", b"<html>", "text/html; charset=utf-8", "no-cache")
        cloud.invalidate(distribution, ["/index.html", "/config.json"], "publish-web-abc")

        head = s3.head_object(Bucket="web", Key="index.html")
        assert head["CacheControl"] == "no-cache" and head["ContentType"].startswith("text/html")
        [summary] = cloudfront.list_invalidations(DistributionId=distribution)["InvalidationList"]["Items"]
        batch = cloudfront.get_invalidation(DistributionId=distribution, Id=summary["Id"])["Invalidation"]["InvalidationBatch"]
        assert batch["Paths"]["Items"] == ["/index.html", "/config.json"]


def test_the_command_dry_runs_a_plan_file_without_aws(tmp_path, capsys):
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps(a_plan()))

    code = deploy_runner.main(
        [str(plan_file), "--dry-run", "--web-dir", str(tmp_path), "--web-bucket", "b", "--distribution-id", "E1"]
    )

    assert code == 0
    assert "dry run: staging at Release" in capsys.readouterr().out


def test_the_command_rejects_a_plan_that_is_not_json(tmp_path, capsys):
    plan_file = tmp_path / "plan.json"
    plan_file.write_text("nope")

    assert deploy_runner.main([str(plan_file), "--dry-run"]) == 2
    assert "can't read the plan" in capsys.readouterr().out
