"""Check results of a commit for the Deploy Plan (Spec 0.1, #104).

The deploy workflows fetch every page of the GitHub check runs of the commit they
deploy and pipe them here; this maps each required check to pass, fail or missing,
so the workflow YAML holds no rules:

    gh api --paginate repos/<owner>/<repo>/commits/<sha>/check-runs | wedding-deploy-checks

- The latest run of a check counts (a re-run that passed passes).
- `success` passes; any other conclusion fails (`skipped` and `cancelled` too).
- A check still running, or never reported, is missing.
- Only the required checks are printed: the deploy's own job is a check run too.

Prints `{"checks": {...}}`, a fragment of the plan's facts, and exits 0. Input that
isn't the check-runs API exits 2 with `{"error": "..."}` on stderr.
"""

from __future__ import annotations

import argparse
import json
import sys

from .deploy_plan import REQUIRED_CHECKS

INVALID = 2


class ChecksInputError(ValueError):
    pass


def check_results(pages: list[dict]) -> dict:
    latest: dict[str, dict] = {}
    for page in pages:
        for check_run in page["check_runs"]:
            name = check_run.get("name")
            if name in REQUIRED_CHECKS and (name not in latest or check_run["id"] > latest[name]["id"]):
                latest[name] = check_run
    return {name: _result(latest.get(name)) for name in REQUIRED_CHECKS}


def _result(check_run: dict | None) -> str:
    if check_run is None or check_run.get("status") != "completed":
        return "missing"
    return "pass" if check_run.get("conclusion") == "success" else "fail"


def _pages(text: str) -> list[dict]:
    """One page, a list of pages (`--slurp`), or pages back to back (`--paginate`)."""
    decoder, pages, i = json.JSONDecoder(), [], 0
    text = text.strip()
    try:
        while i < len(text):
            value, i = decoder.raw_decode(text, i)
            pages.extend(value if isinstance(value, list) else [value])
            while i < len(text) and text[i].isspace():
                i += 1
    except json.JSONDecodeError:
        raise ChecksInputError("input is not JSON") from None
    for page in pages:
        if not isinstance(page, dict) or not isinstance(page.get("check_runs"), list):
            raise ChecksInputError("input is not the check-runs API (no check_runs list)")
        if not all(isinstance(r, dict) and isinstance(r.get("id"), int) for r in page["check_runs"]):
            raise ChecksInputError("every check run needs an id")
    if not pages:
        raise ChecksInputError("no input")
    return pages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-deploy-checks", description=__doc__.split("\n")[0])
    parser.add_argument("file", nargs="?", help="check-runs API pages as JSON (default: stdin)")
    args = parser.parse_args(argv)
    try:
        text = open(args.file).read() if args.file and args.file != "-" else sys.stdin.read()
        results = check_results(_pages(text))
    except ChecksInputError as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return INVALID
    print(json.dumps({"checks": results}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
