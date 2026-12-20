"""The smoke check: does a live stack serve the Release a deploy just shipped? (Spec 0.1, #63)

    wedding-smoke-check --base-url URL --environment ENV --release RELEASE [--timeout SECONDS]

Checks, all of them every time (every failure is reported, not only the first):

    config.json   /config.json is JSON and names the expected environment and Release
    api/health    /api/health answers 200 with the database reachable, and names the same
    page shell    / returns the app's page (a #root element)
    noindex       staging only: the page carries an `X-Robots-Tag: noindex` header

One line per check, `ok` or `FAIL <check>: <why>`, on stdout. Exit 0 when every
check passes, 1 when any fails, 2 on a usage error: a workflow step can use it as is.
Standard library only, so a workflow can run it without installing the project.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request

OK, FAILED, USAGE = 0, 1, 2


class _Failure(Exception):
    pass


def _get(base_url: str, path: str, timeout: float):
    """GET base_url+path; returns (status, headers, body). Raises _Failure if unreachable.
    HTTP error statuses are returned, not raised."""
    url = base_url.rstrip("/") + path
    request = urllib.request.Request(url, headers={"User-Agent": "wedding-smoke-check"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.headers, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise _Failure(f"could not reach {url} ({reason})") from None


def _json(body: str) -> dict:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        raise _Failure("not JSON") from None
    if not isinstance(data, dict):
        raise _Failure("not a JSON object")
    return data


def _expect(data: dict, environment: str, release: str) -> None:
    for key, expected in (("environment", environment), ("release", release)):
        if data.get(key) != expected:
            raise _Failure(f"{key} is {data.get(key)!r}, expected {expected!r}")


def _config(base_url, environment, release, timeout):
    status, _, body = _get(base_url, "/config.json", timeout)
    if status != 200:
        raise _Failure(f"HTTP {status}")
    _expect(_json(body), environment, release)


def _health(base_url, environment, release, timeout):
    status, _, body = _get(base_url, "/api/health", timeout)
    try:
        data = _json(body)
    except _Failure as failure:  # e.g. CloudFront's 502 for a crashed function; health holds no personal data
        start = " ".join(body.split())[:80]
        raise _Failure(f"HTTP {status}, {failure}: {start}" if start else f"HTTP {status}, {failure}") from None
    problems = []
    if data.get("database") != "ok":
        problems.append(f"database is {data.get('database', 'not reported')} (HTTP {status})")
    elif status != 200:
        problems.append(f"HTTP {status}")
    try:
        _expect(data, environment, release)
    except _Failure as mismatch:
        problems.append(str(mismatch))
    if problems:
        raise _Failure("; ".join(problems))


def _page(base_url, environment, release, timeout):
    status, _, body = _get(base_url, "/", timeout)
    if status != 200:
        raise _Failure(f"/ returned HTTP {status}")
    if not re.search(r'id=["\']root["\']', body):
        raise _Failure("/ did not return the app (no #root element)")


def _noindex(base_url, environment, release, timeout):
    _, headers, _ = _get(base_url, "/", timeout)
    if "noindex" not in (headers.get("X-Robots-Tag") or "").lower():
        raise _Failure("the page has no X-Robots-Tag noindex header (required on staging)")


def run(base_url: str, environment: str, release: str, timeout: float = 10.0) -> list[tuple[str, str | None]]:
    """Run every check; returns (name, failure message or None) per check."""
    checks = [("config.json", _config), ("api/health", _health), ("page shell", _page)]
    if environment == "staging":
        checks.append(("noindex", _noindex))
    results = []
    for name, check in checks:
        try:
            check(base_url, environment, release, timeout)
            results.append((name, None))
        except _Failure as failure:
            results.append((name, str(failure)))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-smoke-check", description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", required=True, help="e.g. https://staging.example.org or http://127.0.0.1:5173")
    parser.add_argument("--environment", required=True, help="expected environment: dev, staging or production")
    parser.add_argument("--release", required=True, help="expected Release (the commit the deploy shipped)")
    parser.add_argument("--timeout", type=float, default=10.0, help="seconds to wait for each request (default 10)")
    args = parser.parse_args(argv)

    results = run(args.base_url, args.environment, args.release, args.timeout)
    for name, failure in results:
        print(f"ok   {name}" if failure is None else f"FAIL {name}: {failure}")
    failed = [name for name, failure in results if failure is not None]
    if failed:
        print(f"smoke check FAILED ({', '.join(failed)}): {args.base_url}")
        return FAILED
    print(f"smoke check passed: {args.base_url} is {args.environment} at Release {args.release}")
    return OK


if __name__ == "__main__":
    sys.exit(main())
