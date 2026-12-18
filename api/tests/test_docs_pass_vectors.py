"""The vectors the edge function is tested against come from the Python signer and are committed.
This keeps the committed file equal to what the signer produces now, so a change to the
pass format fails here until the vectors (and so the edge function's tests) are regenerated."""

import importlib.util
import json
from pathlib import Path

EDGE = Path(__file__).resolve().parents[2] / "docs-site" / "edge"


def load_generator():
    spec = importlib.util.spec_from_file_location("make_vectors", EDGE / "make_vectors.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_committed_vectors_are_what_the_python_signer_produces():
    committed = json.loads((EDGE / "vectors.json").read_text())

    assert committed == load_generator().build(), "run: uv run --project api python docs-site/edge/make_vectors.py"


def test_the_edge_function_fits_cloudfronts_function_size_limit():
    assert (EDGE / "edge.js").stat().st_size < 10_000


def test_the_environment_in_the_vectors_is_in_the_cookie_name():
    from wedding_api import docs_pass

    cookies = {name for case in json.loads((EDGE / "vectors.json").read_text())["cases"] for name in case["request"]["cookies"]}

    assert cookies <= {docs_pass.cookie_name("production"), docs_pass.cookie_name("staging")}
