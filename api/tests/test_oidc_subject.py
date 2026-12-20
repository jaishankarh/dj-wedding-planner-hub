"""scripts/ci/oidc-subject.py: shows the OIDC subject a job's token carries, never the token (#80)."""

from __future__ import annotations

import base64
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "ci" / "oidc-subject.py"
SUB = (
    "repo:o/r:ref:refs/pull/7/merge:"
    "job_workflow_ref:o/r/.github/workflows/ci.yml@refs/pull/7/merge"
)


def jwt(claims: dict) -> str:
    def part(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256'})}.{part(claims)}.c2lnbmF0dXJlLXNlY3JldA"


def serve(token: str):
    seen = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            seen["path"], seen["auth"] = self.path, self.headers.get("Authorization")
            body = json.dumps({"value": token}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, seen


def run(env: dict, *args: str) -> subprocess.CompletedProcess:
    full = {k: v for k, v in os.environ.items() if not k.startswith("ACTIONS_ID_TOKEN")} | env
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], env=full, capture_output=True, text=True)


def test_prints_the_subject_and_never_the_token(tmp_path):
    token = jwt({"sub": SUB, "aud": "sts.amazonaws.com", "repository": "o/r", "email": "x@example.org"})
    server, seen = serve(token)
    try:
        result = run(
            {
                "ACTIONS_ID_TOKEN_REQUEST_URL": f"http://127.0.0.1:{server.server_port}/token?api-version=2.0",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "request-secret",
            },
            "--expect",
            "repo:o/r:ref:refs/pull/*/merge:job_workflow_ref:o/r/.github/workflows/ci.yml@refs/pull/*/merge",
        )
    finally:
        server.shutdown()
    assert result.returncode == 0, result.stderr
    assert f"sub: {SUB}" in result.stdout
    assert "matches" in result.stdout
    assert "audience=sts.amazonaws.com" in seen["path"]
    assert seen["auth"] == "bearer request-secret"
    for secret in (token, token.split(".")[2], "request-secret", "x@example.org"):
        assert secret not in result.stdout + result.stderr


def test_a_default_template_subject_is_explained():
    token = jwt({"sub": "repo:o/r:pull_request", "aud": "sts.amazonaws.com"})
    server, _ = serve(token)
    try:
        result = run(
            {
                "ACTIONS_ID_TOKEN_REQUEST_URL": f"http://127.0.0.1:{server.server_port}/t?x=1",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "t",
            },
            "--expect",
            "repo:o/r:ref:refs/heads/main:job_workflow_ref:o/r/.github/workflows/x.yml@refs/heads/main",
        )
    finally:
        server.shutdown()
    # Only a diagnosis: it never fails the job itself; the AWS sign-in after it does.
    assert result.returncode == 0
    assert "DOES NOT MATCH" in result.stdout
    assert "default" in result.stdout and "troubleshooting" in result.stdout


def test_without_id_token_permission_it_says_so_and_does_not_fail():
    result = run({})
    assert result.returncode == 0
    assert "id-token: write" in result.stdout


def test_every_aws_sign_in_in_a_workflow_is_preceded_by_the_subject_step():
    import yaml

    workflows = Path(__file__).resolve().parents[2] / ".github" / "workflows"
    signed_in = 0
    for path in workflows.glob("*.yml"):
        for name, job in (yaml.safe_load(path.read_text())["jobs"] or {}).items():
            steps = job.get("steps", [])
            for i, step in enumerate(steps):
                if "configure-aws-credentials" in step.get("uses", ""):
                    signed_in += 1
                    before = steps[i - 1]
                    assert before.get("name") == "Show the OIDC subject", f"{path.name}:{name}"
                    assert f".github/workflows/{path.name}@" in before["env"]["TRUSTED_SUBJECT"], f"{path.name}:{name}"
                    # GitHub's repo claim carries the owner and repository ids (#80).
                    assert before["env"]["TRUSTED_SUBJECT"].startswith(
                        "repo:${{ github.repository_owner }}@${{ github.repository_owner_id }}/"
                        "${{ github.event.repository.name }}@${{ github.repository_id }}:ref:"
                    ), f"{path.name}:{name}"
    assert signed_in >= 4


def test_a_repo_claim_without_the_ids_is_explained():
    token = jwt({"sub": "repo:o@1/r@2:ref:refs/heads/main:job_workflow_ref:o/r/.github/workflows/x.yml@refs/heads/main"})
    server, _ = serve(token)
    try:
        result = run(
            {
                "ACTIONS_ID_TOKEN_REQUEST_URL": f"http://127.0.0.1:{server.server_port}/t?x=1",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "t",
            },
            "--expect",
            "repo:o/r:ref:refs/heads/main:job_workflow_ref:o/r/.github/workflows/x.yml@refs/heads/main",
        )
    finally:
        server.shutdown()
    assert "DOES NOT MATCH" in result.stdout
    assert "ids" in result.stdout and "infra/bootstrap" in result.stdout
