"""The architecture diagram appears in README.md and docs/developer/architecture.md and must be identical (AGENTS.md, the Docs rule)."""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FENCE = re.compile(r"```mermaid\n(.*?)```", re.S)


def diagrams(path: str) -> list[str]:
    return FENCE.findall((REPO / path).read_text())


def test_readme_and_architecture_diagrams_are_identical():
    readme = diagrams("README.md")
    architecture = diagrams("docs/developer/architecture.md")
    assert len(readme) == 1 and len(architecture) == 1
    assert readme[0] == architecture[0]


def test_diagram_shows_sessions_docs_pass_and_edge_function():
    text = diagrams("docs/developer/architecture.md")[0].lower()
    for word in ("sessions", "docs pass", "edge function"):
        assert word in text, f"the diagram should show {word}"
