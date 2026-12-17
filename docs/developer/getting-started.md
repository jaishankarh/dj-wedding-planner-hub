# Getting started

The app is built from a phone, so everything runs in the cloud (ADR-020). See AGENTS.md → Dev environment for the rules.

1. **Code:** start a Claude Code cloud session on this repo (Claude app → Code, or claude.ai/code on a desktop). The session runs Postgres 16, the API, the web app and the tests against the seed wedding.
2. **Review and merge:** GitHub app or github.com.
3. **Try it:** run **Deploy branch to staging** and open `staging.<domain>`.
4. **Go live:** **Deploy production** (see RUNBOOK.md).

_Commands and the cloud environment setup script are added here when Slice 0 lands._
