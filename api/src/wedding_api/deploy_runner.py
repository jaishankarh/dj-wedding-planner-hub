"""The deploy runner: carries out a Deploy Plan's steps for one environment (Spec 0.1).

The Deploy Plan (deploy_plan.py) decides what a deploy does; this module does it. Every
deploy workflow calls it with the plan's JSON:

    wedding-deploy-run PLAN.json --web-bucket B --distribution-id D [--only build-web,publish-web]
                       [--web-dir web] [--dry-run]

Steps are run in the plan's order, each by name from STEPS. Before anything runs, every
step to run must be implemented and its settings given, else nothing runs. A failing
step stops the run: it prints `FAIL <step>: <why>` and the steps not run, and exits 1.
Usage errors (bad plan, missing settings, unknown steps) exit 2. --dry-run prints what
each step would do and touches nothing (no commands, no files, no AWS).

Steps here (#102): build-web, publish-web. #103 adds the API half (apply-infra, the
image, the ops function, switch-api, smoke) by adding entries to STEPS.
Details: docs/developer/features/deploys.md.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol, TextIO

FAILED = 1
INVALID = 2
REGION = "ap-south-1"

API_BASE = "/api"
# Vite writes every bundled file to assets/ as <name>-<8-character hash>.<ext>.
HASHED = re.compile(r"^assets/[^/]+-[A-Za-z0-9_-]{8}\.[A-Za-z0-9]+$")
IMMUTABLE = "public, max-age=31536000, immutable"
NO_CACHE = "no-cache"
INVALIDATE = ["/index.html", "/config.json"]
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".map": "application/json",
}


class StepFailed(Exception):
    """A step could not finish; the message says why (no secrets, no personal data)."""


class UsageError(ValueError):
    pass


# --- The AWS seam ------------------------------------------------------------------


class Cloud(Protocol):
    def put_object(self, bucket: str, key: str, body: bytes, content_type: str, cache_control: str) -> None: ...

    def invalidate(self, distribution_id: str, paths: list[str], reference: str) -> None: ...


@dataclass
class FakeCloud:
    """In-memory object store and CDN; records every call in order."""

    objects: dict = field(default_factory=dict)
    invalidations: list = field(default_factory=list)
    calls: list = field(default_factory=list)
    fail_on_key: str | None = None

    def put_object(self, bucket, key, body, content_type, cache_control):
        self.calls.append(("put", key))
        if key == self.fail_on_key:
            raise RuntimeError(f"AccessDenied on {key}")
        self.objects[(bucket, key)] = {"body": body, "content_type": content_type, "cache_control": cache_control}

    def invalidate(self, distribution_id, paths, reference):
        self.calls.append(("invalidate", tuple(paths)))
        self.invalidations.append({"distribution_id": distribution_id, "paths": list(paths)})


class Boto3Cloud:
    """S3 and CloudFront through boto3, with the runner's own (OIDC) credentials."""

    def __init__(self, region: str = REGION):
        import boto3

        self._s3 = boto3.client("s3", region_name=region)
        self._cloudfront = boto3.client("cloudfront", region_name=region)

    def put_object(self, bucket, key, body, content_type, cache_control):
        self._s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type, CacheControl=cache_control)

    def invalidate(self, distribution_id, paths, reference):
        self._cloudfront.create_invalidation(
            DistributionId=distribution_id,
            InvalidationBatch={"Paths": {"Quantity": len(paths), "Items": list(paths)}, "CallerReference": reference},
        )


Commands = Callable[[list[str], Path], None]


def run_command(argv: list[str], cwd: Path) -> None:
    """Run a build command, its output going straight to the log; fail the step on a non-zero exit."""
    result = subprocess.run(argv, cwd=cwd)
    if result.returncode != 0:
        raise StepFailed(f"`{' '.join(argv)}` exited {result.returncode}")


# --- Settings and context ------------------------------------------------------------


@dataclass
class Settings:
    web_dir: Path
    web_bucket: str | None = None
    distribution_id: str | None = None
    only: list[str] | None = None


@dataclass
class Context:
    environment: str
    release: str
    settings: Settings
    cloud: Cloud
    commands: Commands
    out: TextIO

    @property
    def dist(self) -> Path:
        return self.settings.web_dir / "dist"

    def say(self, line: str) -> None:
        print(line, file=self.out)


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

    Hashed assets first, then config.json, then index.html last, so the new page is
    only served once everything it loads is in place. Nothing is deleted: a visitor
    still on the previous index.html keeps loading the previous hashed assets.
    """
    assets, skipped = [], []
    for path in sorted(p for p in dist.rglob("*") if p.is_file()):
        key = path.relative_to(dist).as_posix()
        if HASHED.match(key):
            assets.append((key, IMMUTABLE))
        elif key not in ("index.html", "config.json"):
            skipped.append(key)
    return assets + [("config.json", NO_CACHE), ("index.html", NO_CACHE)], skipped


def _content_type(key: str) -> str:
    suffix = Path(key).suffix
    return CONTENT_TYPES.get(suffix) or mimetypes.guess_type(key)[0] or "application/octet-stream"


def describe_publish_web(ctx: Context) -> list[str]:
    bucket = ctx.settings.web_bucket
    if (ctx.dist / "index.html").is_file():
        uploads, skipped = _uploads(ctx.dist)
        lines = [f"upload s3://{bucket}/{key} ({cache})" for key, cache in uploads]
        lines += [f"skip {key} (not a hashed asset)" for key in skipped]
    else:
        lines = [
            f"upload the hashed assets of {ctx.dist} to s3://{bucket} ({IMMUTABLE})",
            f"upload config.json, then index.html ({NO_CACHE})",
        ]
    return lines + [f"invalidate {' '.join(INVALIDATE)} on CloudFront {ctx.settings.distribution_id}"]


def publish_web(ctx: Context) -> None:
    if not (ctx.dist / "index.html").is_file() or not (ctx.dist / "config.json").is_file():
        raise StepFailed(f"no built web app in {ctx.dist} (build-web must run first)")
    uploads, skipped = _uploads(ctx.dist)
    for key in skipped:
        ctx.say(f"skipped {key}: not a hashed asset, index.html or config.json")
    bucket = ctx.settings.web_bucket
    for key, cache in uploads:
        try:
            ctx.cloud.put_object(bucket, key, (ctx.dist / key).read_bytes(), _content_type(key), cache)
        except Exception as error:  # boto3's errors carry the AWS code, never a credential
            raise StepFailed(f"uploading {key} to s3://{bucket} failed: {error}") from error
    try:
        ctx.cloud.invalidate(ctx.settings.distribution_id, INVALIDATE, f"publish-web-{ctx.release}")
    except Exception as error:
        raise StepFailed(f"invalidating CloudFront {ctx.settings.distribution_id} failed: {error}") from error
    ctx.say(f"published {len(uploads)} files to s3://{bucket} and invalidated {' '.join(INVALIDATE)}")


# --- Dispatch -----------------------------------------------------------------------

# The plan's step names; #103 adds the rest. `needs` names Settings fields that must be set.
STEPS: dict[str, Step] = {
    "build-web": Step(needs=(), describe=describe_build_web, execute=build_web),
    "publish-web": Step(needs=("web_bucket", "distribution_id"), describe=describe_publish_web, execute=publish_web),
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
    missing = sorted({need for s in steps for need in STEPS[s].needs if not getattr(settings, need)})
    if missing:
        raise UsageError(f"missing settings for these steps: {', '.join('--' + m.replace('_', '-') for m in missing)}")
    return steps


def run(
    plan: dict,
    settings: Settings,
    *,
    cloud: Cloud,
    commands: Commands = run_command,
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

    ctx = Context(environment, release, settings, cloud, commands, out)
    ctx.say(f"{'dry run: ' if dry_run else ''}{environment} at Release {release}: {', '.join(steps)}")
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
            if steps[i + 1 :]:
                ctx.say(f"not run: {', '.join(steps[i + 1 :])}")
            return FAILED
        ctx.say(f"ok   {name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-deploy-run", description=__doc__.split("\n")[0])
    parser.add_argument("plan", nargs="?", help="the Deploy Plan's JSON (default: stdin)")
    parser.add_argument("--only", help="comma-separated plan steps to run (default: every step in the plan)")
    parser.add_argument("--web-dir", default="web", help="the web app's directory (default: web)")
    parser.add_argument("--web-bucket", help="the environment's public bucket (stack output public_bucket)")
    parser.add_argument("--distribution-id", help="the environment's CloudFront distribution (stack output)")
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
        only=[s.strip() for s in args.only.split(",") if s.strip()] if args.only else None,
    )
    cloud = _NoCloud() if args.dry_run else Boto3Cloud()
    return run(plan, settings, cloud=cloud, dry_run=args.dry_run)


class _NoCloud:
    """The dry run's cloud: never touched, and fails loudly if it ever is."""

    def put_object(self, *args, **kwargs):
        raise AssertionError("dry run touched S3")

    def invalidate(self, *args, **kwargs):
        raise AssertionError("dry run touched CloudFront")


if __name__ == "__main__":
    sys.exit(main())
