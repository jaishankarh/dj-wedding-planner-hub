# Changelog

What changed, newest first: one line per merged change, naming the feature, its spec or ticket, and any manual or developer page it updated.

## Unreleased

- Providers: object storage and email interfaces with fakes (local disk, dev outbox page) and S3/SES adapters, a provider registry that refuses fakes in staging and production and AWS in dev (Spec 0.1, #61); developer page `features/providers.md`, architecture, getting-started, glossary.
- API skeleton and cloud dev environment: health endpoint, forward-only migrations with the Environment Marker, ops entrypoint, setup script, session-start hook and `scripts/dev/test-all.sh` (Spec 0.1, #58); developer page `features/dev-environment.md`, getting-started, architecture, AGENTS.md.
- Docs structure: user manuals, developer manual, architecture diagram.
- Infrastructure as code: OpenTofu with encrypted state (ADR-027).
