# Scan fixtures (Spec 0.2, #154)

Planted on purpose, so the scan checks can prove their pinned scanners still work.
`scripts/dev/scan.sh` copies them into a temporary folder under their real names (without
`.fixture`) and fails if the scanner misses them; the real scans leave this folder out
(`--skip-dirs security/fixtures` for Trivy, the one allowlisted path in `.gitleaks.toml`).

- `vulnerable/`: a Node lock file pinning `lodash` 4.17.15 and a uv lock file pinning
  `pyyaml` 5.3, both with known high or critical vulnerabilities. Nothing installs them.
- `secret/planted.env.fixture`: a made-up API key. It was never a real key for anything.

Never put a real secret or a real dependency here. See
`docs/developer/features/security-baseline.md`.
