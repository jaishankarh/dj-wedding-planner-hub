# Getting started

The app is built from a phone, so everything runs in the cloud (ADR-020). See AGENTS.md → Dev environment for the rules.

1. **Code:** start a Claude Code cloud session on this repo (Claude app → Code, or claude.ai/code on a desktop). The session runs Postgres 16, the API, the web app and the tests against the seed wedding.
2. **Review and merge:** GitHub app or github.com.
3. **Try it:** run **Deploy branch to staging** and open `staging.<domain>`.
4. **Go live:** **Deploy production** (see RUNBOOK.md).

## Setting up a cloud session

Once, in the Claude Code cloud environment's settings, set the setup script to:

```bash
scripts/dev/setup.sh
```

It installs PostgreSQL 16, uv, the API's Python dependencies, the web app's Node dependencies (`web/`) and Playwright with Chromium, and is cached between sessions. If Playwright's download host is blocked by the environment's network settings, it warns and carries on; Playwright then uses an installed Chrome or Chromium (or `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`). Allow `cdn.playwright.dev` to get Playwright's own Chromium.

Each session then starts itself: the SessionStart hook in `.claude/settings.json` runs `scripts/dev/session-start.sh`, which starts Postgres, creates the `wedding_dev` database, migrates (writing the Environment Marker `dev`) and seeds. Running it again does nothing extra.

## Commands

From the repo root:

| Command | What it does |
| :-- | :-- |
| `scripts/dev/test-all.sh` | Every test CI runs (starts Postgres if needed): API, backup job, and the web app's type-check, lint, unit and Playwright tests |
| `scripts/dev/run.sh` | The API and web app together against the seed data: open `http://127.0.0.1:5173`; the API is under `/api` |
| `scripts/dev/screenshots.sh [out-dir] [route ...]` | 390 px phone screenshots of named routes (`web/e2e/routes.ts`) into `out-dir` (default `.dev/screenshots`) |
| `scripts/dev/api.sh` | The API on `http://127.0.0.1:8000`; health at `/api/health` |
| `scripts/dev/session-start.sh` | Start Postgres, migrate and seed by hand |
| `scripts/dev/pg.sh start\|stop\|status\|url` | The local Postgres 16 (port 54316) |
| `uv run --project api wedding-ops migrate\|seed\|reset-and-seed` | The ops entrypoint |

How these work, and the rules for migrations: [features/dev-environment.md](features/dev-environment.md). The web app, `/config.json` and screenshots: [features/web-shell.md](features/web-shell.md).

## On a computer (Codespaces)

Open the repo in GitHub Codespaces: `.devcontainer/devcontainer.json` runs the same `scripts/dev/setup.sh` when the codespace is created and `scripts/dev/session-start.sh` each time it starts. Then use the commands above; port 5173 is forwarded for `scripts/dev/run.sh`.
