# ADR-027: Infrastructure as Code with OpenTofu, Encrypted State in Mumbai

- **Status:** Decided (2026-12-18)
- **Context:** Staging and production are two near-identical stacks in one AWS account (ADR-020), deployed by GitHub Actions and possibly rebuilt by a Tech Deputy on a wedding day (ADR-017). Clicking them together by hand isn't repeatable. The only existing template is the backup job's AWS SAM template.
- **Decision:**
  1. **All infrastructure is code, written for OpenTofu** (HCL), in `infra/`: shared modules, and one root per environment (`staging`, `production`) differing only in variables (name prefix, domain, sizes).
  2. **State in S3 in Mumbai**, one state file per environment, with S3 native locking (`use_lockfile`) and **OpenTofu's client-side state encryption** using a KMS key, so the state is encrypted before it leaves the CI runner.
  3. **Bootstrap once:** a small `infra/bootstrap` root creates the state bucket, its KMS key and the GitHub OIDC deploy roles. It is applied by hand once (e.g. from AWS CloudShell in a browser) and then rarely changes.
  4. **Deploys through GitHub Actions only** (ADR-020): a pull request gets a `tofu plan` posted as a comment, readable on a phone; the deploy workflows run `tofu apply` with OIDC roles. Cloud sessions never hold AWS credentials.
  5. **The backup job moves into it:** `ops/db-backup` is deployed by OpenTofu instead of SAM.
  6. **Managed outside it, by hand, for now:** the two Supabase projects and Google API keys (made once each). The Supabase provider can bring them in later if useful.
- **Considered Options:**
  - *Terraform:* the same language and providers, but Business Source licence, and no client-side state encryption in its open CLI.
  - *AWS CDK (Python):* one language with the backend and no state file to look after, but AWS-only; the builder preferred a cloud-agnostic tool.
  - *AWS SAM or raw CloudFormation:* fine for Lambdas, clumsy for CloudFront, Route 53, SES and KMS across two environments.
- **Consequences:** The state bucket and its KMS key must never be deleted while the app is Live; losing the key makes the state unreadable. Closed (ADR-016) destroys the stacks with `tofu destroy`, then the bootstrap. Each Tech Deputy should know how to run a plan and apply through the workflows (RUNBOOK).
