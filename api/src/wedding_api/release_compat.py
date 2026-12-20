"""The release-compat check: does the Release in production still work with the candidate schema? (#110)

    wedding-release-compat find [--base-url URL] [--summary FILE]
        Production's /api/health at URL (the PRODUCTION_BASE_URL repository variable): prints
        {"action": "skip", "reason"} when URL is empty (no production stack yet), else
        {"action": "check", "release", "schema_revision"}. Exit 2 with {"error"} on stderr when
        production doesn't name a production Release: never guess. --summary appends a note.
    wedding-release-compat inspect --release-dir DIR [--release SHA] [--summary FILE]
        Can the Release checked out in DIR be checked? Prints {"action": "check"}, or
        {"action": "skip", "reason"} when it predates #110 (no `wedding-release-compat` of
        its own to smoke with): nothing can be checked until production runs #110 or later,
        so the check passes with a note. Exit 2 with {"error"} when DIR isn't a checkout.
    wedding-release-compat migrate
        This checkout's migrations onto DATABASE_URL; exit 1 if the database's revision is
        unknown here (the branch lacks production's migrations: merge main).
    wedding-release-compat smoke
        Run from the Release's checkout: the Release's API, in-process, against DATABASE_URL
        (APP_ENV=dev, seed data): health, sign in as the Super Admin, every parameterless GET
        route, sign out. One `ok`/`FAIL` line per check; exit 0 or 1.

scripts/dev/release-compat.sh runs inspect, migrate and smoke in order. Details:
docs/developer/features/deploys.md (Migration compatibility).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Callable

from .deploy_production_facts import fetch_json

# Fetch: url -> (HTTP status or None when nothing answered, the JSON body or None).
Fetch = Callable[[str], tuple]
VARIABLE = "PRODUCTION_BASE_URL"
COMMIT = re.compile(r"[0-9a-f]{7,40}")


class CompatError(ValueError):
    pass


def find_release(base_url: str | None, fetch: Fetch) -> dict:
    if not (base_url or "").strip():
        return {"action": "skip", "reason": f"no production stack yet ({VARIABLE} is not set)"}
    url = f"{base_url.strip().rstrip('/')}/api/health"
    status, body = fetch(url)
    if not isinstance(body, dict):
        why = "no answer" if status is None else f"HTTP {status}, not the API's health"
        raise CompatError(f"{url} gave {why}. If production is down, see the RUNBOOK; if {VARIABLE} is wrong, fix it.")
    if body.get("environment") != "production":
        raise CompatError(
            f"{url} is {body.get('environment')!r}, not production: {VARIABLE} must be production's address."
        )
    release = body.get("release")
    if not release:
        raise CompatError(f"{url} gave no release, so the Release in production is unknown ({VARIABLE}).")
    if not isinstance(release, str) or not COMMIT.fullmatch(release):
        raise CompatError(f"{url} names release {release!r}, which is not a commit ({VARIABLE}).")
    return {"action": "check", "release": release, "schema_revision": body.get("schema_revision")}


def inspect_release(release_dir: str, release: str = "") -> dict:
    """Check the Release in release_dir, or skip it when it has no smoke of its own (before #110)."""
    pyproject = Path(release_dir) / "api" / "pyproject.toml"
    try:
        scripts = tomllib.loads(pyproject.read_text()).get("project", {}).get("scripts", {})
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise CompatError(f"{pyproject} can't be read ({type(error).__name__}): is {release_dir} a checkout of the Release?") from None
    if "wedding-release-compat" in scripts:
        return {"action": "check"}
    name = f"`{release[:7]}`" if release else "the Release in production"
    return {
        "action": "skip",
        "reason": f"{name} predates #110 (it has no release-compat smoke of its own), so nothing can be "
        "checked until production runs #110 or later",
    }


# --- smoke: run inside the Release's checkout, so these are the Release's own requests ---

OK, FAILED, INVALID = 0, 1, 2
SKIPPED_PREFIXES = ("/api/dev/",)  # the fake providers' routes; the smoke uses the outbox to sign in


def _code_from(text: str) -> str | None:
    return next((word for word in text.split() if len(word) == 6 and word.isdigit()), None)


def _dev_link_header(client) -> dict:
    """A fresh Household Link for the first seed Household, for the Magic Link routes (Spec 0.2, #155).
    Issued in-process (the smoke runs only in dev); the token is never printed."""
    links = getattr(client.app.state, "links", None)
    if links is None:
        return {}
    from .magic_links import HEADER
    from .seed_data import build_cast

    return {HEADER: links.reissue(household=build_cast().households[0].id)}


def smoke(client, email: str) -> list[tuple[str, str | None]]:
    """The Release's smoke: health, sign in as the Super Admin, every parameterless GET route
    the app declares (Magic Link routes with a dev Household Link), sign out. Returns (check, failure or None); route paths only, never data."""
    from .route_policy import MAGIC_LINK, _flat_routes  # the app's routes, routers included (FastAPI 0.16x)

    results: list[tuple[str, str | None]] = []

    def record(name: str, response, ok=lambda r: r.status_code < 400) -> bool:
        failure = None if ok(response) else f"HTTP {response.status_code}"
        results.append((name, failure))
        return failure is None

    health = client.get("/api/health")
    record("GET /api/health", health, lambda r: r.status_code == 200 and '"database":"ok"' in r.text.replace(" ", ""))

    response = client.post("/api/auth/code", json={"email": email})
    if response.status_code == 200:
        sent = [m for m in client.get("/api/dev/outbox.json").json()["messages"] if m["to"] == [email]]
        code = _code_from(sent[-1]["text"]) if sent else None
        if code:
            response = client.post("/api/auth/verify", json={"email": email, "code": code})
    signed_in = record("sign in as the Super Admin", response)

    if signed_in:
        paths = sorted(
            route.path
            for route in _flat_routes(client.app.routes)
            if "GET" in (getattr(route, "methods", None) or ())
            and "{" not in route.path
            and route.path != "/api/health"
            and not route.path.startswith(SKIPPED_PREFIXES)
        )
        link = _dev_link_header(client)
        for path in paths:
            headers = link if ("GET", path) in MAGIC_LINK else {}
            record(f"GET {path}", client.get(path, headers=headers, follow_redirects=False))
        record("sign out", client.post("/api/auth/sign-out"))
    return results


def _smoke_main() -> int:
    from fastapi.testclient import TestClient

    from .app import create_app
    from .settings import load_settings

    settings = load_settings()
    if settings.app_env != "dev":
        print("release-compat smoke runs only with APP_ENV=dev (fake providers, seed data)")
        return INVALID
    with TestClient(create_app(settings), base_url="https://testserver", raise_server_exceptions=False) as client:
        results = smoke(client, settings.super_admin_email)
    for name, failure in results:
        print(f"ok   {name}" if failure is None else f"FAIL {name}: {failure}")
    failed = [name for name, failure in results if failure is not None]
    if failed:
        print(f"release-compat smoke FAILED ({', '.join(failed)}) at Release {settings.release}")
        return FAILED
    print(f"release-compat smoke passed: Release {settings.release}, {len(results)} checks")
    return OK


def _migrate_main() -> int:
    """Head's migrations onto the database the Release migrated and seeded. A database this
    branch doesn't know (main moved on) would be skipped, and the smoke would then prove nothing."""
    from . import ops

    code, report = ops.run("migrate")
    print(json.dumps(report))
    if report.get("result") == "skipped-unknown-revision":
        print(
            f"FAIL migrate: the Release's schema revision {report.get('database_revision')} is not in this "
            "branch's migrations; merge main into the branch and run the check again"
        )
        return FAILED
    return OK if code == 0 else FAILED


def _note(summary: str | None, text: str) -> None:
    if summary:
        with open(summary, "a") as handle:
            handle.write(f"### release-compat\n\n{text}\n")


def _inspect_main(release_dir: str, release: str, summary: str | None) -> int:
    try:
        decision = inspect_release(release_dir, release)
    except CompatError as error:
        _note(summary, f"**Failed:** {error}")
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return INVALID
    if decision["action"] == "skip":
        _note(summary, f"Passed without checking: {decision['reason']}.")
    print(json.dumps(decision))
    return OK


def _find_main(base_url: str, summary: str | None) -> int:
    try:
        decision = find_release(base_url, fetch_json)
    except CompatError as error:
        _note(summary, f"**Failed:** {error}")
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return INVALID
    if decision["action"] == "skip":
        _note(summary, f"Passed without checking: {decision['reason']}.")
    else:
        _note(summary, f"Checking production's Release `{decision['release']}` against this commit's schema.")
    print(json.dumps(decision))
    return OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-release-compat", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("find", help="the Release in production, from its /api/health")
    find.add_argument("--base-url", default="", help=f"production's address (the {VARIABLE} repository variable)")
    find.add_argument("--summary", help="append a note for the job summary to this file ($GITHUB_STEP_SUMMARY)")
    inspect = commands.add_parser("inspect", help="whether the Release checked out in a directory can be checked")
    inspect.add_argument("--release-dir", required=True, help="a checkout of the Release")
    inspect.add_argument("--release", default="", help="the Release's commit, for the note")
    inspect.add_argument("--summary", help="append a note for the job summary to this file ($GITHUB_STEP_SUMMARY)")
    commands.add_parser("migrate", help="this checkout's migrations onto DATABASE_URL (the candidate schema)")
    commands.add_parser("smoke", help="the Release's smoke against DATABASE_URL (APP_ENV=dev)")
    args = parser.parse_args(argv)
    if args.command == "smoke":
        return _smoke_main()
    if args.command == "migrate":
        return _migrate_main()
    if args.command == "inspect":
        return _inspect_main(args.release_dir, args.release, args.summary)
    if args.command == "find":
        return _find_main(args.base_url, args.summary)
    return INVALID


if __name__ == "__main__":
    sys.exit(main())
