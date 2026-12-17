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

It installs PostgreSQL 16, uv, the API's Python dependencies, the web app's Node dependencies (once `web/` exists) and Playwright with Chromium, and is cached between sessions. If Playwright's download host is blocked by the environment's network settings, it warns and carries on; allow `cdn.playwright.dev` to get Chromium.

Each session then starts itself: the SessionStart hook in `.claude/settings.json` runs `scripts/dev/session-start.sh`, which starts Postgres, creates the `wedding_dev` database, migrates (writing the Environment Marker `dev`) and seeds. Running it again does nothing extra.

## Commands

From the repo root:

| Command | What it does |
| :-- | :-- |
| `scripts/dev/test-all.sh` | Every test CI runs (starts Postgres if needed) |
| `scripts/dev/api.sh` | The API on `http://127.0.0.1:8000`; health at `/api/health`, emails the fake sender "sent" at `/api/dev/outbox` |
| `scripts/dev/session-start.sh` | Start Postgres, migrate and seed by hand |
| `scripts/dev/pg.sh start\|stop\|status\|url` | The local Postgres 16 (port 54316) |
| `uv run --project api wedding-ops migrate\|seed\|reset-and-seed` | The ops entrypoint |

How these work, and the rules for migrations: [features/dev-environment.md](features/dev-environment.md). In a session, storage and email are fakes on local disk (`/tmp/wedding-fakes`): see [features/providers.md](features/providers.md).

_The web app, the combined dev server and phone screenshots are added here as the rest of Slice 0 lands._
