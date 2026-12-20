"""The deploy runner: carries out a Deploy Plan's steps for one environment (Spec 0.1).

The Deploy Plan (deploy_plan.py) decides what a deploy does; this module does it. Every
deploy workflow calls it with the plan's JSON:

    wedding-deploy-run PLAN.json --state-bucket BUCKET [--only build-web,publish-web]
                       [--web-bucket B] [--distribution-id D] [--base-url URL]
                       [--web-dir web] [--api-dir api] [--infra-dir infra]
                       [--failed-step-file PATH] [--dry-run]

Steps are run in the plan's order, each by name from STEPS. Before anything runs, every
step to run must be implemented and its settings given, else nothing runs. A failing
step stops the run: it prints `FAIL <step>: <why>` and the steps not run, and exits 1;
with --failed-step-file it also writes that step's name there (empty after a run where
none failed), for the Production deploy log's roll back suggestion (#109).
Usage errors (bad plan, missing settings, unknown steps) exit 2. --dry-run prints what
each step would do and touches nothing (no commands, no files, no AWS).

The web half (#102): build-web, publish-web. The API half (#103): build-image,
apply-infra, reset-and-seed / migrate / skip-migrations-rollback, ensure-super-admin, translate-catalogue,
switch-api, smoke. tofu, docker and npm run as subprocesses (the `Commands` seam); AWS
calls go through the `Cloud` protocol (deploy_aws.Boto3Cloud in a deploy, FakeCloud in
tests). The runner reads no database credential: database work is an invocation of the
environment's ops function. Bucket, distribution, function names and the base URL come
from the stack's outputs (`tofu output -json`) unless given as flags.
Details: docs/developer/features/deploys.md.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol, TextIO

from . import smoke_check

FAILED = 1
INVALID = 2

API_BASE = "/api"
# Vite writes every bundled file to assets/ as <name>-<8-character hash>.<ext>.
HASHED = re.compile(r"^assets/[^/]+-[A-Za-z0-9_-]{8}\.[A-Za-z0-9]+$")
IMMUTABLE = "public, max-age=31536000, immutable"
NO_CACHE = "no-cache"
# The Installable Web App's files (Spec 8.2, #259): the manifest may be a few minutes old,
# the icons a day; the service worker is never cached (CloudFront also never caches it).
SHORT_CACHE = "public, max-age=300"
DAY_CACHE = "public, max-age=86400"
SHELL_FILES = {"manifest.webmanifest": SHORT_CACHE}
ICON = re.compile(r"^icons/[a-z0-9-]+\.png$")
SERVICE_WORKER = "sw.js"
INVALIDATE = ["/index.html", "/config.json", "/sw.js", "/manifest.webmanifest", "/icons/*"]
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".map": "application/json",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
}


class StepFailed(Exception):
    """A step could not finish; the message says why (no secrets, no personal data)."""


class UsageError(ValueError):
    pass


# --- The AWS seam ------------------------------------------------------------------


class Cloud(Protocol):
    def put_object(self, bucket: str, key: str, body: bytes, content_type: str, cache_control: str) -> None: ...

    def invalidate(self, distribution_id: str, paths: list[str], reference: str) -> None: ...

    def registry_uri(self, repository: str) -> str | None: ...

    def image_exists(self, repository: str, tag: str) -> bool: ...

    def registry_credentials(self) -> tuple[str, str, str]: ...

    def set_function_image(self, function: str, image_uri: str, release: str) -> None: ...

    def invoke(self, function: str, payload: dict) -> tuple[str | None, str]: ...


@dataclass
class FakeCloud:
    """In-memory object store, CDN, registry and functions; records every call in order.

    `registries` maps repository name to URI, `images` holds (repository, tag) pairs,
    `functions` each function's image and RELEASE. The ops function answers every
    command with an ok report unless `ops_failures` gives a failed invocation's payload.
    """

    objects: dict = field(default_factory=dict)
    invalidations: list = field(default_factory=list)
    calls: list = field(default_factory=list)
    fail_on_key: str | None = None
    registries: dict = field(default_factory=dict)
    images: set = field(default_factory=set)
    functions: dict = field(default_factory=dict)
    ops_failures: dict = field(default_factory=dict)
    # The backup function (Spec 0.3): its summary, or a failed invocation's payload.
    backup_result: dict = field(
        default_factory=lambda: {"key": "db-backups/fake/backup.sql.gz", "bytes": 1, "sha256": "0" * 64, "taken_at": "fake"}
    )
    backup_failure: str | None = None

    def put_object(self, bucket, key, body, content_type, cache_control):
        self.calls.append(("put", key))
        if key == self.fail_on_key:
            raise RuntimeError(f"AccessDenied on {key}")
        self.objects[(bucket, key)] = {"body": body, "content_type": content_type, "cache_control": cache_control}

    def invalidate(self, distribution_id, paths, reference):
        self.calls.append(("invalidate", tuple(paths)))
        self.invalidations.append({"distribution_id": distribution_id, "paths": list(paths)})

    def registry_uri(self, repository):
        self.calls.append(("registry_uri", repository))
        return self.registries.get(repository)

    def image_exists(self, repository, tag):
        self.calls.append(("image_exists", repository, tag))
        return (repository, tag) in self.images

    def registry_credentials(self):
        self.calls.append(("registry_credentials",))
        host = next(iter(self.registries.values())).split("/")[0]
        return "AWS", "fake-ecr-password", f"https://{host}"

    def set_function_image(self, function, image_uri, release):
        self.calls.append(("set_function_image", function, image_uri, release))
        self.functions[function] = {"image": image_uri, "release": release}

    def invoke(self, function, payload):
        self.calls.append(("invoke", function, json.dumps(payload)))
        if function.endswith("-backup"):
            if self.backup_failure is not None:
                return "Unhandled", self.backup_failure
            return None, json.dumps(self.backup_result)
        command = payload.get("command")
        if command in self.ops_failures:
            return "Unhandled", self.ops_failures[command]
        return None, json.dumps({"command": command, "result": "ok"})


# argv, cwd; stdin= bytes to feed it, capture=True returns its stdout instead of logging it.
Commands = Callable[..., str | None]


def run_command(argv: list[str], cwd: Path, *, stdin: bytes | None = None, capture: bool = False) -> str | None:
    """Run a command, its output going straight to the log (or returned, with capture);
    fail the step on a non-zero exit."""
    result = subprocess.run(argv, cwd=cwd, input=stdin, stdout=subprocess.PIPE if capture else None)
    if result.returncode != 0:
        raise StepFailed(f"`{' '.join(argv)}` exited {result.returncode}")
    return result.stdout.decode() if capture else None


# Smoke: (base_url, environment, release) -> [(check, failure or None)], smoke_check.run's shape.
Smoke = Callable[[str, str, str], list]


# --- Settings and context ------------------------------------------------------------


# Settings a flag can give, or the stack's outputs (`tofu output -json`, output `stack`).
FROM_STACK = {"web_bucket": "public_bucket", "distribution_id": "distribution_id", "base_url": "url"}


@dataclass
class Settings:
    web_dir: Path
    web_bucket: str | None = None
    distribution_id: str | None = None
    only: list[str] | None = None
    api_dir: Path = Path("api")
    infra_dir: Path = Path("infra")
    state_bucket: str | None = None
    base_url: str | None = None
    smoke_attempts: int = 6
    smoke_interval: float = 10.0
    # Given: holds the failed step's name after a failed run, else nothing (the Production
    # deploy log's roll back suggestion, #109).
    failed_step_file: Path | None = None
    # The alerts topic's recipients as OpenTofu gets them (TF_VAR_alert_emails, from the
    # ALERT_EMAILS repository variable); only checked for emptiness, never printed.
    alert_emails: str | None = None
    # The backup function's image's build context (Spec 0.3, #122).
    backup_dir: Path = Path("ops/db-backup")
    # Given: holds the key of the backup taken before migrating (for the Production deploy log).
    backup_key_file: Path | None = None


@dataclass
class Context:
    environment: str
    release: str
    settings: Settings
    cloud: Cloud
    commands: Commands
    out: TextIO
    smoke: Smoke = smoke_check.run
    sleep: Callable[[float], None] = time.sleep
    _tofu_ready: bool = False
    _outputs: dict | None = None
    _registries: dict = field(default_factory=dict)
    _built: set = field(default_factory=set)
    _switched: set = field(default_factory=set)
    # One request ID per run, passed to every ops function invocation, so the ops lines of
    # this run can be found in Logs Insights from the deploy log (ADR-021).
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @property
    def dist(self) -> Path:
        return self.settings.web_dir / "dist"

    def say(self, line: str) -> None:
        print(line, file=self.out)

    # --- infrastructure --------------------------------------------------------------

    @property
    def tofu_dir(self) -> Path:
        return self.settings.infra_dir / self.environment

    def tofu(self, *args: str, capture: bool = False) -> str | None:
        """Run tofu in the environment's root, initialising it (state bucket) once per run."""
        if not self._tofu_ready:
            init = ["init", "-input=false", f"-backend-config=bucket={self.settings.state_bucket}"]
            self.commands(["tofu", f"-chdir={self.tofu_dir}", *init], Path.cwd())
            self._tofu_ready = True
        if not capture:
            self._outputs = None  # an apply can change them
            return self.commands(["tofu", f"-chdir={self.tofu_dir}", *args], Path.cwd())
        return self.commands(["tofu", f"-chdir={self.tofu_dir}", *args], Path.cwd(), capture=True)

    def stack(self, name: str) -> str:
        """One of the stack's outputs (infra/<env>/main.tf, output `stack`)."""
        if self._outputs is None:
            text = self.tofu("output", "-json", capture=True) or "{}"
            try:
                self._outputs = (json.loads(text).get("stack") or {}).get("value") or {}
            except (json.JSONDecodeError, AttributeError):
                raise StepFailed("`tofu output -json` did not print JSON") from None
        value = self._outputs.get(name)
        if not value:
            raise StepFailed(f"the {self.environment} stack has no output {name} (has apply-infra run?)")
        return value

    def setting(self, name: str) -> str:
        """A setting given as a flag, else the stack output it stands for."""
        return getattr(self.settings, name) or self.stack(FROM_STACK[name])

    # --- the image -------------------------------------------------------------------

    @property
    def repository(self) -> str:
        return f"wedding-{self.environment}-app"  # infra/modules/stack: module.registry

    @property
    def backup_repository(self) -> str:
        return f"wedding-{self.environment}-backup"  # infra/modules/stack: module.backup_registry

    def registry(self, repository: str | None = None, *, create: bool = False) -> str:
        """A repository's URI; with create, apply the registries first on an empty account."""
        repository = repository or self.repository
        if repository not in self._registries:
            uri = self.cloud.registry_uri(repository)
            if uri is None and create:
                self.say(f"no registry {repository} yet (first run on an empty account): applying the registries first")
                self.tofu("apply", "-input=false", "-auto-approve", *(f"-target={t}" for t in REGISTRY_TARGETS))
                uri = self.cloud.registry_uri(repository)
            if uri is None:
                raise StepFailed(f"no container registry {repository} (build-image creates it on a first run)")
            self._registries[repository] = uri
        return self._registries[repository]

    @property
    def image(self) -> str:
        """The Release's image: tagged with the commit, tags immutable."""
        return f"{self.registry()}:{self.release}"

    @property
    def backup_image(self) -> str:
        """The Release's backup image (ops/db-backup), in its own repository, same tag."""
        return f"{self.registry(self.backup_repository)}:{self.release}"

    def switch(self, which: str) -> None:
        """Point the api, ops or backup function at the Release's image, with RELEASE set; once per run."""
        if which in self._switched:
            return
        function = self.stack(f"{which}_function")
        if which == "backup":
            image = self._backup_image_if_any()
            if image is None:
                self.say(f"{function} keeps its image: no backup image for this Release (built before Spec 0.3)")
                self._switched.add(which)
                return
        else:
            image = self.image
        _aws(self, f"switching {function}", self.cloud.set_function_image, function, image, self.release)
        self._switched.add(which)
        self.say(f"{function} now runs {image}")

    def _backup_image_if_any(self) -> str | None:
        """The Release's backup image when built this run or already in the registry (a rollback)."""
        if self.backup_repository in self._built:
            return self.backup_image
        if _aws(self, "finding the backup registry", self.cloud.registry_uri, self.backup_repository) is None:
            return None
        if not _aws(self, "checking the backup registry", self.cloud.image_exists, self.backup_repository, self.release):
            return None
        return self.backup_image


@dataclass(frozen=True)
class Step:
    """One plan step: what it needs, what it would do (dry run) and doing it."""

    needs: tuple[str, ...]
    describe: Callable[[Context], list[str]]
    execute: Callable[[Context], None]


# --- build-web ----------------------------------------------------------------------


def config_json(environment: str, release: str) -> bytes:
    """The runtime config the web app reads at /config.json (EnvBanner, Shell)."""
    return (json.dumps({"environment": environment, "release": release, "apiBase": API_BASE}) + "\n").encode()


BUILD_COMMANDS = (["npm", "ci"], ["npm", "run", "build"])


def describe_build_web(ctx: Context) -> list[str]:
    return [f"run `{' '.join(c)}` in {ctx.settings.web_dir}" for c in BUILD_COMMANDS] + [
        f"write {ctx.dist / 'config.json'}: {config_json(ctx.environment, ctx.release).decode().strip()}"
    ]


def build_web(ctx: Context) -> None:
    for argv in BUILD_COMMANDS:
        ctx.commands(list(argv), ctx.settings.web_dir)
    if not (ctx.dist / "index.html").is_file():
        raise StepFailed(f"the build wrote no {ctx.dist / 'index.html'}")
    (ctx.dist / "config.json").write_bytes(config_json(ctx.environment, ctx.release))
    ctx.say(f"built the web app for {ctx.environment} at Release {ctx.release}")


# --- publish-web --------------------------------------------------------------------


def _uploads(dist: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """(key, cache header) in upload order, and the files left out.

    Hashed assets first, then the manifest and icons, then config.json, then index.html,
    so the new page is only served once everything it loads is in place; the service
    worker goes last, so it never precaches the previous index.html under the new
    revision. Nothing is deleted: a visitor still on the previous index.html keeps
    loading the previous hashed assets.
    """
    assets, shell, skipped = [], [], []
    has_worker = False
    for path in sorted(p for p in dist.rglob("*") if p.is_file()):
        key = path.relative_to(dist).as_posix()
        if HASHED.match(key):
            assets.append((key, IMMUTABLE))
        elif key in SHELL_FILES:
            shell.append((key, SHELL_FILES[key]))
        elif ICON.match(key):
            shell.append((key, DAY_CACHE))
        elif key == SERVICE_WORKER:
            has_worker = True
        elif key not in ("index.html", "config.json"):
            skipped.append(key)
    worker = [(SERVICE_WORKER, NO_CACHE)] if has_worker else []
    return assets + shell + [("config.json", NO_CACHE), ("index.html", NO_CACHE)] + worker, skipped


def _content_type(key: str) -> str:
    suffix = Path(key).suffix
    return CONTENT_TYPES.get(suffix) or mimetypes.guess_type(key)[0] or "application/octet-stream"


def describe_publish_web(ctx: Context) -> list[str]:
    bucket = ctx.settings.web_bucket or "<stack output public_bucket>"
    if (ctx.dist / "index.html").is_file():
        uploads, skipped = _uploads(ctx.dist)
        lines = [f"upload s3://{bucket}/{key} ({cache})" for key, cache in uploads]
        lines += [f"skip {key} (not a hashed asset)" for key in skipped]
    else:
        lines = [
            f"upload the hashed assets of {ctx.dist} to s3://{bucket} ({IMMUTABLE})",
            f"upload manifest.webmanifest ({SHORT_CACHE}) and icons/*.png ({DAY_CACHE})",
            f"upload config.json, then index.html, then sw.js ({NO_CACHE})",
        ]
    return lines + [f"invalidate {' '.join(INVALIDATE)} on CloudFront {ctx.settings.distribution_id or '<stack output distribution_id>'}"]


def publish_web(ctx: Context) -> None:
    if not (ctx.dist / "index.html").is_file() or not (ctx.dist / "config.json").is_file():
        raise StepFailed(f"no built web app in {ctx.dist} (build-web must run first)")
    uploads, skipped = _uploads(ctx.dist)
    for key in skipped:
        ctx.say(f"skipped {key}: not a hashed asset, app shell file, index.html or config.json")
    bucket = ctx.setting("web_bucket")
    distribution = ctx.setting("distribution_id")
    for key, cache in uploads:
        _aws(ctx, f"uploading {key} to s3://{bucket}",
             lambda: ctx.cloud.put_object(bucket, key, (ctx.dist / key).read_bytes(), _content_type(key), cache))
    _aws(ctx, f"invalidating CloudFront {distribution}", ctx.cloud.invalidate, distribution, INVALIDATE, f"publish-web-{ctx.release}")
    ctx.say(f"published {len(uploads)} files to s3://{bucket} and invalidated {' '.join(INVALIDATE)}")


# --- build-image --------------------------------------------------------------------

# Both repositories (infra/modules/stack): created alone on an empty account, before the images.
REGISTRY_TARGETS = ("module.stack.module.registry", "module.stack.module.backup_registry")


def _image_build(image: str, context: Path) -> list[list[str]]:
    # Lambda runs x86_64 and refuses image indexes carrying build attestations.
    return [
        ["docker", "build", "--platform", "linux/amd64", "--provenance=false", "-t", image, str(context)],
        ["docker", "push", image],
    ]


def _images(ctx: Context) -> list[tuple[str, Path]]:
    """(repository, build context): the API image, then the backup function's (Spec 0.3, #122)."""
    return [(ctx.repository, ctx.settings.api_dir), (ctx.backup_repository, ctx.settings.backup_dir)]


def describe_build_image(ctx: Context) -> list[str]:
    targets = " ".join(f"-target={t}" for t in REGISTRY_TARGETS)
    lines = [
        f"find the registries {ctx.repository} and {ctx.backup_repository}; on an empty account first "
        f"`tofu apply {targets}` in {ctx.tofu_dir}",
        "docker login to the registry (ECR token on stdin)",
    ]
    for repository, context in _images(ctx):
        image = f"<registry {repository}>:{ctx.release}"
        lines.append(f"skip the build if {image} is already there (tags are immutable)")
        lines += [f"run `{' '.join(argv)}`" for argv in _image_build(image, context)]
    return lines


def build_image(ctx: Context) -> None:
    logged_in = False
    for repository, context in _images(ctx):
        registry = ctx.registry(repository, create=True)
        image = f"{registry}:{ctx.release}"
        if _aws(ctx, f"checking the registry {repository}", ctx.cloud.image_exists, repository, ctx.release):
            ctx.say(f"{image} is already in the registry: not built again")
            continue
        if not logged_in:
            username, password, endpoint = _aws(ctx, "getting a registry login", ctx.cloud.registry_credentials)
            ctx.commands(
                ["docker", "login", "--username", username, "--password-stdin", endpoint], Path.cwd(), stdin=password.encode()
            )
            logged_in = True
        for argv in _image_build(image, context):
            ctx.commands(argv, Path.cwd())
        ctx._built.add(repository)
        ctx.say(f"pushed {image} to {registry.split('/')[0]}")


def _aws(ctx: Context, doing: str, call, *args):
    try:
        return call(*args)
    except StepFailed:
        raise
    except Exception as error:  # boto3's errors carry the AWS code, never a credential
        raise StepFailed(f"{doing} failed: {error}") from error


# --- apply-infra --------------------------------------------------------------------


def describe_apply_infra(ctx: Context) -> list[str]:
    return [
        f"run `tofu init -backend-config=bucket={ctx.settings.state_bucket}` in {ctx.tofu_dir}",
        f"run `tofu apply -auto-approve -var image_uri=<registry {ctx.repository}>:{ctx.release} "
        f"-var backup_image_uri=<registry {ctx.backup_repository}>:{ctx.release}` "
        "(the images only matter when the functions are first created)",
    ]


def _declares(root: Path, variable: str) -> bool:
    """Does the OpenTofu root declare this variable? A rollback applies the target commit's
    infra/, and a root from before a variable existed refuses `-var` for it."""
    pattern = re.compile(rf'^\s*variable\s+"{re.escape(variable)}"', re.M)
    return any(pattern.search(path.read_text()) for path in sorted(root.glob("*.tf")))


def apply_infra(ctx: Context) -> None:
    if not (ctx.settings.alert_emails or "").strip():
        ctx.say("warning: ALERT_EMAILS is empty: the alerts topic emails nobody (set the repository variable)")
    variables = ["-var", f"image_uri={ctx.image}"]
    if _declares(ctx.tofu_dir, "backup_image_uri"):  # Spec 0.3, #122
        variables += ["-var", f"backup_image_uri={ctx.backup_image}"]
    ctx.tofu("apply", "-input=false", "-auto-approve", *variables)
    ctx.say(f"applied {ctx.tofu_dir}")


# --- The database steps and ensure-super-admin: the ops function ---------------------


def ops_failure_message(function_error: str, payload: str) -> str:
    """The ops function's report from a failed invocation's payload, whatever its shape.

    Behind the Web Adapter it is {"statusCode": 500, "body": "<report>"}; Lambda's own
    failures (a timeout, a crash) are {"errorMessage": ..., "errorType": ...}.
    """
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict) and isinstance(data.get("body"), str):
        report = data["body"]
    elif isinstance(data, dict) and data.get("errorMessage"):
        report = f"{data.get('errorType', 'error')}: {data['errorMessage']}"
    else:
        report = payload
    return f"the ops function failed ({function_error}): {report[:2000]}"


def _run_ops(ctx: Context, command: str) -> None:
    ctx.switch("ops")  # the command must run the Release's code (its migrations)
    function = ctx.stack("ops_function")
    error, payload = _aws(ctx, f"invoking {function}", ctx.cloud.invoke, function, {"command": command, "request_id": ctx.request_id})
    if error:
        raise StepFailed(ops_failure_message(error, payload))
    ctx.say(f"{command}: {payload.strip()}")


def _ops_step(command: str) -> Step:
    def describe(ctx: Context) -> list[str]:
        return [
            f"point the ops function (stack output ops_function, once per run) at <registry {ctx.repository}>:{ctx.release}, "
            f"RELEASE={ctx.release}",
            f"invoke the ops function with {command}; a failed invocation fails the run with its report",
        ]

    return Step(needs=("state_bucket",), describe=describe, execute=lambda ctx: _run_ops(ctx, command))


def describe_skip_migrations(ctx: Context) -> list[str]:
    return ["nothing: a rollback runs no migrations (the database stays at its newer revision)"]


def skip_migrations(ctx: Context) -> None:
    ctx.say("no migrations: rolling back to an earlier Release, the database stays at its newer revision")


# --- backup: production, right before migrating (Spec 0.3, #122) ----------------------


def describe_backup(ctx: Context) -> list[str]:
    return [
        f"point the backup function (stack output backup_function, once per run) at <registry {ctx.backup_repository}>:"
        f"{ctx.release} when that image exists, RELEASE={ctx.release}",
        "invoke the backup function and wait for it; a failed or timed-out backup fails the run before `migrate`",
        "write the backup's key for the Production deploy log" if ctx.settings.backup_key_file else "print the backup's key",
    ]


def backup(ctx: Context) -> None:
    ctx.switch("backup")  # the Release's backup code, as with the API
    function = ctx.stack("backup_function")
    error, payload = _aws(ctx, f"invoking {function}", ctx.cloud.invoke, function, {})
    if error:
        raise StepFailed(ops_failure_message(error, payload).replace("the ops function", "the backup function", 1))
    try:
        key = json.loads(payload).get("key")
    except (json.JSONDecodeError, AttributeError):
        key = None
    if not isinstance(key, str) or not key:
        raise StepFailed("the backup function answered without a backup key")
    if ctx.settings.backup_key_file is not None:
        ctx.settings.backup_key_file.write_text(f"{key}\n")
    ctx.say(f"backup: {key}")


# --- switch-api ---------------------------------------------------------------------


def describe_switch_api(ctx: Context) -> list[str]:
    return [
        f"point the ops function (if not yet) and the api function at <registry {ctx.repository}>:{ctx.release}, "
        f"RELEASE={ctx.release}",
        f"point the backup function (if not yet) at <registry {ctx.backup_repository}>:{ctx.release} when that image exists",
    ]


def switch_api(ctx: Context) -> None:
    ctx.switch("ops")
    ctx.switch("api")
    ctx.switch("backup")


# --- smoke --------------------------------------------------------------------------


def describe_smoke(ctx: Context) -> list[str]:
    url = ctx.settings.base_url or "<stack output url>"
    return [
        f"smoke-check {url} for {ctx.environment} at Release {ctx.release}, "
        f"up to {ctx.settings.smoke_attempts} tries {ctx.settings.smoke_interval:g}s apart"
    ]


def smoke(ctx: Context) -> None:
    url = ctx.setting("base_url")
    attempts = max(1, ctx.settings.smoke_attempts)
    for attempt in range(1, attempts + 1):
        results = ctx.smoke(url, ctx.environment, ctx.release)
        failures = [f"{name}: {why}" for name, why in results if why is not None]
        if not failures:
            for name, _ in results:
                ctx.say(f"  ok   {name}")
            ctx.say(f"{url} is {ctx.environment} at Release {ctx.release}")
            return
        ctx.say(f"  try {attempt}/{attempts}: {'; '.join(failures)}")
        if attempt < attempts:
            ctx.sleep(ctx.settings.smoke_interval)
    raise StepFailed("; ".join(failures))


# --- Dispatch -----------------------------------------------------------------------

# The plan's step names (deploy_plan._steps). `needs` names Settings fields that must be
# set; one in FROM_STACK can instead come from the stack's outputs when --state-bucket is given.
STEPS: dict[str, Step] = {
    "build-image": Step(needs=("state_bucket",), describe=describe_build_image, execute=build_image),
    "build-web": Step(needs=(), describe=describe_build_web, execute=build_web),
    "apply-infra": Step(needs=("state_bucket",), describe=describe_apply_infra, execute=apply_infra),
    "reset-and-seed": _ops_step("reset-and-seed"),
    "backup": Step(needs=("state_bucket",), describe=describe_backup, execute=backup),
    "migrate": _ops_step("migrate"),
    "skip-migrations-rollback": Step(needs=(), describe=describe_skip_migrations, execute=skip_migrations),
    "ensure-super-admin": _ops_step("ensure-super-admin"),
    "translate-catalogue": _ops_step("translate-catalogue"),
    "switch-api": Step(needs=("state_bucket",), describe=describe_switch_api, execute=switch_api),
    "publish-web": Step(needs=("web_bucket", "distribution_id"), describe=describe_publish_web, execute=publish_web),
    "smoke": Step(needs=("base_url",), describe=describe_smoke, execute=smoke),
}


def _steps_to_run(plan: dict, settings: Settings) -> list[str]:
    if not isinstance(plan, dict):
        raise UsageError("the plan must be a JSON object (the output of wedding-deploy-plan)")
    if plan.get("decision") != "go":
        raise UsageError(f"the plan's decision is {plan.get('decision')!r}, not 'go': nothing to run")
    steps = plan.get("steps")
    if not isinstance(steps, list) or not all(isinstance(s, str) for s in steps):
        raise UsageError("the plan has no list of steps")
    if settings.only is not None:
        not_in_plan = [s for s in settings.only if s not in steps]
        if not_in_plan:
            raise UsageError(f"--only names steps the plan doesn't have: {', '.join(not_in_plan)}")
        steps = [s for s in steps if s in settings.only]
    unknown = [s for s in steps if s not in STEPS]
    if unknown:
        raise UsageError(
            f"steps not implemented by this runner: {', '.join(unknown)} "
            f"(implemented: {', '.join(STEPS)}; use --only to run a subset)"
        )
    missing = sorted(
        {
            need
            for s in steps
            for need in STEPS[s].needs
            if not getattr(settings, need) and not (need in FROM_STACK and settings.state_bucket)
        }
    )
    if missing:
        flags = ", ".join("--" + m.replace("_", "-") for m in missing)
        hint = " (or --state-bucket, to read them from the stack)" if set(missing) <= set(FROM_STACK) else ""
        raise UsageError(f"missing settings for these steps: {flags}{hint}")
    return steps


def run(
    plan: dict,
    settings: Settings,
    *,
    cloud: Cloud,
    commands: Commands = run_command,
    smoke: Smoke = smoke_check.run,
    sleep: Callable[[float], None] = time.sleep,
    dry_run: bool = False,
    out: TextIO | None = None,
) -> int:
    """Run the plan's steps in order. 0 when all ran, 1 when one failed, 2 on a usage error."""
    out = out or sys.stdout
    try:
        steps = _steps_to_run(plan, settings)
        environment, release = plan.get("environment"), (plan.get("request") or {}).get("commit")
        if environment not in ("staging", "production"):
            raise UsageError(f"the plan's environment must be staging or production, not {environment!r}")
        if not isinstance(release, str) or not release:
            raise UsageError("the plan's request has no commit (the Release)")
    except UsageError as error:
        print(f"deploy-run: {error}", file=out)
        return INVALID

    ctx = Context(environment, release, settings, cloud, commands, out, smoke=smoke, sleep=sleep)
    if not dry_run:
        _record_failed_step(settings, "")
        if settings.backup_key_file is not None:
            settings.backup_key_file.write_text("")
    ctx.say(f"{'dry run: ' if dry_run else ''}{environment} at Release {release}: {', '.join(steps)}")
    if not dry_run:
        ctx.say(f"request ID {ctx.request_id} (the ops function's log lines carry it)")
    for i, name in enumerate(steps):
        step = STEPS[name]
        if dry_run:
            ctx.say(f"would {name}:")
            for line in step.describe(ctx):
                ctx.say(f"  {line}")
            continue
        ctx.say(f"--- {name}")
        try:
            step.execute(ctx)
        except StepFailed as error:
            ctx.say(f"FAIL {name}: {error}")
            _record_failed_step(settings, name)
            if steps[i + 1 :]:
                ctx.say(f"not run: {', '.join(steps[i + 1 :])}")
            return FAILED
        ctx.say(f"ok   {name}")
    return 0


def _record_failed_step(settings: Settings, name: str) -> None:
    if settings.failed_step_file is not None:
        settings.failed_step_file.write_text(f"{name}\n" if name else "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-deploy-run", description=__doc__.split("\n")[0])
    parser.add_argument("plan", nargs="?", help="the Deploy Plan's JSON (default: stdin)")
    parser.add_argument("--only", help="comma-separated plan steps to run (default: every step in the plan)")
    parser.add_argument("--web-dir", default="web", help="the web app's directory (default: web)")
    parser.add_argument("--api-dir", default="api", help="the API's directory, the image's build context (default: api)")
    parser.add_argument(
        "--backup-dir", default="ops/db-backup", help="the backup function's image's build context (default: ops/db-backup)"
    )
    parser.add_argument("--backup-key-file", help="write the key of the backup taken before migrating here")
    parser.add_argument("--infra-dir", default="infra", help="the OpenTofu roots' directory (default: infra)")
    parser.add_argument(
        "--state-bucket",
        default=os.environ.get("TOFU_STATE_BUCKET"),
        help="the OpenTofu state bucket (default: $TOFU_STATE_BUCKET); needed by every API step",
    )
    parser.add_argument("--web-bucket", help="the public bucket (default: stack output public_bucket)")
    parser.add_argument("--distribution-id", help="the CloudFront distribution (default: stack output distribution_id)")
    parser.add_argument("--base-url", help="where the smoke check looks (default: stack output url)")
    parser.add_argument("--failed-step-file", help="write the failed step's name here (empty when none failed)")
    parser.add_argument("--dry-run", action="store_true", help="print what each step would do; touch nothing")
    args = parser.parse_args(argv)

    try:
        text = Path(args.plan).read_text() if args.plan and args.plan != "-" else sys.stdin.read()
        plan = json.loads(text)
    except (OSError, json.JSONDecodeError) as error:
        print(f"deploy-run: can't read the plan: {error}")
        return INVALID
    settings = Settings(
        web_dir=Path(args.web_dir),
        web_bucket=args.web_bucket,
        distribution_id=args.distribution_id,
        api_dir=Path(args.api_dir),
        infra_dir=Path(args.infra_dir),
        state_bucket=args.state_bucket,
        base_url=args.base_url,
        only=[s.strip() for s in args.only.split(",") if s.strip()] if args.only else None,
        failed_step_file=Path(args.failed_step_file) if args.failed_step_file else None,
        alert_emails=os.environ.get("TF_VAR_alert_emails"),
        backup_dir=Path(args.backup_dir),
        backup_key_file=Path(args.backup_key_file) if args.backup_key_file else None,
    )
    if args.dry_run:
        cloud = _NoCloud()
    else:
        from .deploy_aws import Boto3Cloud  # the AWS SDK lives there (ADR-012)

        cloud = Boto3Cloud()
    return run(plan, settings, cloud=cloud, dry_run=args.dry_run)


class _NoCloud:
    """The dry run's cloud: never touched, and fails loudly if it ever is."""

    def __getattr__(self, name):
        raise AssertionError(f"dry run touched AWS ({name})")


if __name__ == "__main__":
    sys.exit(main())
