"""The two docs builds (ADR-026, Spec 0.4 #89), tested through the CLI and the built site.

Seams: `mkdocs build --strict` per config, the staff build's search index, the
exit code when a manual links outside `manuals/`, Mermaid in the built HTML.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parents[1]
REPO = SITE.parent


def build(config: str, out: Path, docs_dir: Path | None = None) -> subprocess.CompletedProcess:
    cmd = ["mkdocs", "build", "--strict", "-f", str(SITE / config), "-d", str(out)]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=REPO)


@pytest.fixture(scope="module")
def staff(tmp_path_factory):
    out = tmp_path_factory.mktemp("staff")
    result = build("mkdocs-staff.yml", out)
    assert result.returncode == 0, result.stderr
    return out


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    out = tmp_path_factory.mktemp("full")
    result = build("mkdocs-full.yml", out)
    assert result.returncode == 0, result.stderr
    return out


def index_text(site: Path) -> str:
    return json.dumps(json.loads((site / "search" / "search_index.json").read_text()))


def test_staff_search_index_has_no_restricted_text(staff):
    text = index_text(staff)
    assert "Super Admin" in text  # the index is not empty: manuals are in it
    adr = (REPO / "docs/adr/026-docs-site-on-cloudfront-behind-staff-login.md")
    adr_title = adr.read_text().splitlines()[0].lstrip("# ")
    assert adr_title not in text
    assert "ADR-026" not in text
    assert "Wedding-Day Runbook" not in text
    runbook_line = next(l for l in (REPO / "docs/RUNBOOK.md").read_text().splitlines() if l.startswith("# "))
    assert runbook_line.lstrip("# ") not in text


def test_staff_site_has_no_restricted_pages(staff):
    assert not (staff / "adr").exists()
    assert not (staff / "RUNBOOK").exists()
    assert (staff / "guest" / "index.html").exists()


def test_full_build_holds_everything_but_manuals(full):
    assert (full / "RUNBOOK" / "index.html").exists()
    assert (full / "adr").exists()
    assert (full / "developer" / "getting-started" / "index.html").exists()
    assert not (full / "manuals").exists()


def test_a_manual_linking_outside_manuals_fails_the_staff_build(tmp_path):
    manual = REPO / "docs/manuals/guest.md"
    original = manual.read_text()
    try:
        manual.write_text(original + "\nSee the [runbook](../RUNBOOK.md).\n")
        result = build("mkdocs-staff.yml", tmp_path / "out")
    finally:
        manual.write_text(original)
    assert result.returncode != 0
    assert "RUNBOOK.md" in result.stderr + result.stdout


def test_mermaid_pages_build(full):
    html = (full / "developer" / "architecture" / "index.html").read_text()
    assert 'class="mermaid"' in html


def test_build_output_is_gitignored():
    for path in ("site/staff/index.html", "site/full/index.html"):
        r = subprocess.run(["git", "check-ignore", "-q", path], cwd=REPO)
        assert r.returncode == 0, path
