# Docs site builds

**What it does:** turns the Markdown in `docs/` into a website (search, phone layout, Mermaid diagrams) with MkDocs Material. Two separate builds, because the two areas have different readers ([ADR-026](../../adr/026-docs-site-on-cloudfront-behind-staff-login.md)): the **staff build** is `docs/manuals/` alone, with its own search index; the **full build** is everything else in `docs/` (developer manual, runbook, ADRs, requirements, build plan). Hosting and the staff login in front of it are separate tickets of Spec 0.4 (#8); this page covers the builds.

Spec 0.4 (issue #8), ticket #89.

## Commands

| Command | What it does |
| :-- | :-- |
| `scripts/dev/docs.sh preview` | Builds both sites, then serves them as they are hosted: full site at `http://127.0.0.1:8002/`, manuals at `/manuals/` (`DOCS_PORT` to change). Open it on the phone through the cloud session's forwarded port. Stop with Ctrl-C. |
| `scripts/dev/docs.sh build` | Both strict builds into `site/staff` and `site/full`. |

`scripts/dev/test-all.sh` and the `docs-build` CI job run the tests below, then `docs.sh build`.

## How it works

- `docs-site/` is a uv project (`pyproject.toml`, `uv.lock`) that pins `mkdocs` and `mkdocs-material`; `scripts/dev/setup.sh` installs it with `uv sync --frozen`, from PyPI only. Bump a version by editing `pyproject.toml` and running `uv lock --project docs-site`.
- `docs-site/mkdocs-base.yml` holds the theme, the Mermaid fence (`pymdownx.superfences`) and the strict validation levels. `mkdocs-staff.yml` sets `docs_dir: ../docs/manuals`; `mkdocs-full.yml` sets `docs_dir: ../docs` and excludes `manuals/`.
- Every build runs `--strict`: a broken link, missing anchor or unrecognised link is an error.
- **Manuals link only to other manuals.** The staff site contains nothing else, so a link out of `docs/manuals/` has no target and fails the staff build. Likewise, a page outside `manuals/` can't link into it.
- **Links to files outside `docs/`** (`AGENTS.md`, `ops/…`) and to the ADR folder are written as full GitHub URLs, since they are not pages of the site.
- Built output goes to `site/`, which is gitignored. HTML is never committed.
- New Mermaid diagrams: a fenced block tagged `mermaid`. The diagram in `architecture.md` and `README.md` stays identical in both.

## Tests

`docs-site/tests/test_docs_builds.py`, run with `uv run --project docs-site pytest docs-site/tests`:

- both builds pass strict;
- the staff search index holds no text from an ADR or the runbook, and the staff site has no restricted pages;
- the full build holds the runbook, ADRs and developer pages, and no manuals;
- a manual that links to `../RUNBOOK.md` fails the staff build;
- the architecture page builds with a Mermaid block;
- built output is gitignored.

## Known issues

- Mermaid diagrams render in the browser; the build only checks the block is emitted, so a syntax error in a diagram shows up when you preview, not in the build.
- The theme loads Roboto from Google Fonts in the browser. Add `font: false` to the theme in `mkdocs-base.yml` if that must stop (the site is for staff in India; text only, no personal data is sent).
- `docs-build` is not yet one of the Deploy Plan's required checks (`REQUIRED_CHECKS`); the five from Spec 0.1 are.
