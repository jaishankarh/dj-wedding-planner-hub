"""ADR-012: domain code never imports a provider SDK. Only the AWS adapter
module and the Google Cloud Translation adapter (and settings, which reads SSM
at cold start) may, plus the deploy runner's AWS adapter, which the app never
imports."""

import ast
from pathlib import Path

import wedding_api

PACKAGE = Path(wedding_api.__file__).parent
PROVIDER_SDKS = {"boto3", "botocore", "aiobotocore", "google", "googleapiclient", "anthropic", "openai", "sendgrid"}
ALLOWED = {
    "providers/aws.py",
    "providers/bedrock.py",  # Bill Reading on Bedrock's India profile (Spec 7.2, #256)
    "providers/bedrock_headcount.py",  # Headcount suggestions on Bedrock (Spec 6c.1, #310)
    "providers/google.py",  # Google Cloud Translation (Spec 4.2, #166): google-auth for the token
    "providers/google_places.py",  # Google Places (Spec 6.1, #301): plain HTTPS, no SDK; allowed so it may grow one
    "settings.py",
    "deploy_aws.py",  # deploy tooling's AWS adapter (wedding-deploy-run), never imported by the app
}


def sdk_imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        found |= {name.split(".")[0] for name in names} & PROVIDER_SDKS
    return found


def test_no_module_outside_the_adapters_imports_a_provider_sdk():
    offenders = {
        str(path.relative_to(PACKAGE)): sorted(imports)
        for path in PACKAGE.rglob("*.py")
        if str(path.relative_to(PACKAGE)) not in ALLOWED and (imports := sdk_imports(path))
    }

    assert offenders == {}
