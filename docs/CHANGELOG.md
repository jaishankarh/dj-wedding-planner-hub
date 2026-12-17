# Changelog

What changed, newest first: one line per merged change, naming the feature, its spec or ticket, and any manual or developer page it updated.

## Unreleased

- Web app shell: React + TypeScript + Tailwind (Vite) page showing Environment, Release and API health from `/config.json`; `scripts/dev/run.sh` (API + web together), `scripts/dev/screenshots.sh` (390 px), Playwright and web checks in `scripts/dev/test-all.sh`, `.devcontainer` (Spec 0.1, #59); developer page `features/web-shell.md`, dev-environment, getting-started, architecture, AGENTS.md.
- API skeleton and cloud dev environment: health endpoint, forward-only migrations with the Environment Marker, ops entrypoint, setup script, session-start hook and `scripts/dev/test-all.sh` (Spec 0.1, #58); developer page `features/dev-environment.md`, getting-started, architecture, AGENTS.md.
- Docs structure: user manuals, developer manual, architecture diagram.
- Infrastructure as code: OpenTofu with encrypted state (ADR-027).
