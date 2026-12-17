# Changelog

What changed, newest first: one line per merged change, naming the feature, its spec or ticket, and any manual or developer page it updated.

## Unreleased

- Docs structure: user manuals, developer manual, architecture diagram.
- Infrastructure as code: OpenTofu with encrypted state (ADR-027).
- Bootstrap root `infra/bootstrap` (#64, spec #5): state bucket, KMS key, GitHub OIDC and the plan, staging and production deploy roles, with `infra/check.sh`. Updated getting-started, architecture (diagram), RUNBOOK and troubleshooting.
