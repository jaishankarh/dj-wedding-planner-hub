"""The API container image's promises (Spec 0.1, #100) that would otherwise break quietly.

The image itself is proven by `api/image-check.sh`, which builds it, migrates and seeds a
database through the ops command and checks `/api/health` (the `api-image` CI job runs
it). These tests pin what that run can't see: what the build context lets in, and that
the Dockerfile declares no secret.
"""

import re
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1]
DOCKERFILE = API / "Dockerfile"
DOCKERIGNORE = API / ".dockerignore"


@pytest.fixture(scope="module")
def patterns():
    return [line.strip() for line in DOCKERIGNORE.read_text().splitlines() if line.strip() and not line.startswith("#")]


def test_the_build_context_lets_in_only_what_the_image_needs(patterns):
    # An allow-list: everything is ignored, then only the app is let back in, so tests,
    # docs, .git, .env files and a local .venv can't reach the image whatever is added later.
    assert patterns[0] == "*"
    let_in = {p[1:] for p in patterns if p.startswith("!")}
    assert let_in <= {"pyproject.toml", "uv.lock", "src", "docker-entrypoint.sh"}
    assert "**/__pycache__" in patterns[patterns.index("!src"):]


def test_the_dockerfile_declares_no_secret():
    secretish = re.compile(r"(KEY|SECRET|PASSWORD|TOKEN|DATABASE_URL|AWS_ACCESS|AWS_SESSION|CREDENTIAL)", re.I)
    for line in DOCKERFILE.read_text().splitlines():
        if re.match(r"\s*(ENV|ARG)\s", line):
            assert not secretish.search(line), f"no secret in the image: {line.strip()}"


def test_the_image_runs_the_web_adapter_and_leaves_500s_to_each_function():
    text = DOCKERFILE.read_text()

    assert "/opt/extensions/lambda-adapter" in text, "Lambda starts the adapter as an extension"
    # Only the ops function turns a 500 into a failed invocation (its environment, in
    # infra/modules/app, pinned by infra/modules/app/tests). Set in the image, it would
    # also turn every API 500 into a Lambda error, which CloudFront shows as a 502.
    for path in (DOCKERFILE, DOCKERFILE.parent / "docker-entrypoint.sh"):
        code = [line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")]
        assert not any("AWS_LWA_ERROR_STATUS_CODES" in line for line in code), path.name


def test_the_final_image_drops_pip():
    # #154: the runtime never installs anything, and pip's vendored copies of urllib3,
    # msgpack and setuptools were the image scan's only fixable findings. image-check.sh
    # proves the built image has no pip.
    final_stage = DOCKERFILE.read_text().rsplit("\nFROM ", 1)[1]

    assert re.search(r"RUN .*pip uninstall .*-y.* pip\b", final_stage)
    assert final_stage.index("pip uninstall") < final_stage.index("USER nobody")
    assert "no pip" in (API / "image-check.sh").read_text()
