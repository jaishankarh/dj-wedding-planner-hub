#!/usr/bin/env python3
"""Show the OIDC subject this job's token carries, never the token (#80).

AWS refuses a workflow with only "Not authorized to perform
sts:AssumeRoleWithWebIdentity"; it never says which subject it saw. A workflow step
runs this just before the AWS sign-in, so the job log shows the subject GitHub sends
and whether it matches the role's trust (infra/bootstrap/locals.tf):

    python3 scripts/ci/oidc-subject.py --expect 'repo:<owner>@<id>/<repo>@<id>:ref:...'

Prints the non-secret claims (sub, aud, ref, job_workflow_ref) and a verdict. The
token itself, its signature and every other claim are never printed. Always exits 0:
it only explains; the AWS sign-in after it is what passes or fails. Standard library
only, so it runs before any setup step. Needs `id-token: write` on the job.
"""

from __future__ import annotations

import argparse
import base64
import fnmatch
import json
import os
import sys
import urllib.parse
import urllib.request

AUDIENCE = "sts.amazonaws.com"
SHOWN = ("sub", "aud", "ref", "job_workflow_ref")
HELP = "docs/developer/troubleshooting.md, 'Not authorized to perform sts:AssumeRoleWithWebIdentity'"


def claims_of(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def fetch_token(url: str, request_token: str) -> str:
    separator = "&" if urllib.parse.urlparse(url).query else "?"
    request = urllib.request.Request(
        f"{url}{separator}audience={urllib.parse.quote(AUDIENCE)}",
        headers={"Authorization": f"bearer {request_token}"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read())["value"]


def report(claims: dict, expect: str | None) -> list[str]:
    lines = [f"{name}: {claims.get(name, '(absent)')}" for name in SHOWN]
    if expect is None:
        return lines
    sub = str(claims.get("sub", ""))
    # IAM's StringLike: * matches any run of characters (fnmatchcase also treats ? and [ specially; subjects have none).
    if fnmatch.fnmatchcase(sub, expect):
        return lines + [f"The subject matches the role's trust ({expect})."]
    lines += [f"The subject DOES NOT MATCH the role's trust: {expect}"]
    sub_repo, expect_repo = sub.split(":ref:")[0], expect.split(":ref:")[0]
    if ":job_workflow_ref:" in sub and "@" in sub_repo and "@" not in expect_repo:
        lines.append(
            "GitHub names the owner and repository with their ids in the `repo` claim "
            "(repo:<owner>@<id>/<repo>@<id>); the role trusts names only. Put the ids in "
            "infra/bootstrap (github_owner_id, github_repository_id) and re-run the bootstrap."
        )
    elif ":job_workflow_ref:" not in sub:
        lines.append(
            "It is in GitHub's default format, so the repository's OIDC subject claim template "
            '(use_default false; repo, ref, job_workflow_ref) is not applied. Re-run the bootstrap '
            "or set the template, then re-run this job."
        )
    lines.append(f"See {HELP}.")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oidc-subject", description=__doc__.split("\n")[0])
    parser.add_argument("--expect", help="the role's trusted subject, * as in IAM StringLike")
    args = parser.parse_args(argv)
    url = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")
    request_token = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    if not url or not request_token:
        print("No OIDC token can be requested here: the job needs `permissions: id-token: write`.")
        return 0
    try:
        claims = claims_of(fetch_token(url, request_token))
    except Exception as error:  # noqa: BLE001 - a diagnosis must never fail the job
        print(f"Could not read the OIDC token's claims ({type(error).__name__}).")
        return 0
    print("\n".join(report(claims, args.expect)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
