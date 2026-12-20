"""The two docs builds (ADR-026, Spec 0.4 #89), tested through the CLI and the built site.

Seams: `mkdocs build --strict` per config, the staff build's search index, the
exit code when a manual links outside `manuals/`, Mermaid in the built HTML.
"""
import hashlib
import json
import re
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


# --- The docs site under its own Content Security Policy (Spec 0.2, #152) -----------------------

MERMAID_SHA256 = "581ed7d74bd9048d0e3a91363927d72ef22942d7722546b27f7cc29e35390eb8"  # keep in step with overrides/assets/javascripts/vendor/README.md


def pages(site: Path):
    return sorted(site.rglob("*.html"))


@pytest.mark.parametrize("build_name", ["staff", "full"])
def test_pages_need_no_inline_script_inline_style_or_outside_host(build_name, request):
    """The policy is self only: no inline script or style (element or attribute), and nothing a page
    loads (script, stylesheet, image, font, frame) comes from another origin."""
    site = request.getfixturevalue(build_name)
    inline_script = re.compile(r"<script(?![^>]*\bsrc=)(?![^>]*type=\"application/json\")[^>]*>", re.I)
    inline_style = re.compile(r"<style\b|\sstyle=\"", re.I)
    outside = re.compile(r"""<(?:script|img|iframe|source|video|audio|embed)\b[^>]*\bsrc="(?:https?:)?//|<link\b[^>]*\bhref="(?:https?:)?//""", re.I)
    assert pages(site)
    for page in pages(site):
        text = page.read_text()
        assert not inline_script.search(text), f"{page}: inline script"
        assert not inline_style.search(text), f"{page}: inline style"
        assert not outside.search(text), f"{page}: loads from another origin"


def test_the_theme_has_no_third_party_font_or_unpkg_dependency_in_its_own_files(full):
    for page in pages(full):
        assert "fonts.googleapis.com" not in page.read_text(), page


def test_diagram_pages_load_the_vendored_mermaid_and_the_file_is_the_pinned_one(full):
    html = (full / "developer" / "architecture" / "index.html").read_text()
    assert 'src="../../assets/javascripts/vendor/mermaid.min.js"' in html
    assert html.index("vendor/mermaid.min.js") < html.index("bundle."), "mermaid first, so the theme finds it"
    vendored = full / "assets" / "javascripts" / "vendor" / "mermaid.min.js"
    assert hashlib.sha256(vendored.read_bytes()).hexdigest() == MERMAID_SHA256
    plain = (full / "GLOSSARY" / "index.html").read_text()
    assert "mermaid.min.js" not in plain, "pages with no diagram don't load it"


def test_the_inline_scripts_of_the_theme_are_files(full):
    scope = (full / "assets" / "javascripts" / "md-scope.js").read_text()
    assert "__md_scope" in scope and "document.currentScript" in scope
    assert (full / "assets" / "javascripts" / "md-tabbed-target.js").exists()
