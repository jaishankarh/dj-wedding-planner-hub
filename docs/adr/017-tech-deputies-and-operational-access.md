# ADR-017: Tech Deputies & Operational Access

- **Status:** Decided (2026-12-17; amended 2026-12-17, session 4: Claude may deploy a fix on the builder's command, ADR-020)
- **Context:** The builder is also the groom. On the wedding days he cannot be the only person able to restore a backup, fix email sending or turn on a Hot Period. The app spans several accounts: AWS (Mumbai), Supabase, Google Maps Platform, GitHub, and the domain on Route 53.
- **Decision:**
  - **Tech Deputies:** at least two trusted people besides the builder, **one from each Side**. Each must be able to follow the runbook. They are not named in the repo.
  - **Accounts belong to the wedding, not a person or business.** One family mailbox (a new address outside the wedding domain) is the login and contact email for AWS, Supabase, Google Maps Platform and the domain. It stays reachable even if the domain or SES breaks.
  - **Personal logins, never shared passwords.** The builder and every Tech Deputy get their own admin login with two-factor:
    - AWS IAM Identity Center users; the root login locked with two-factor and never used day to day;
    - Supabase org owners;
    - Google Maps Platform project owners;
    - GitHub repo collaborators.
    Removing a person removes only their access.
  - **Secrets live in AWS SSM Parameter Store (Mumbai)**, never in the repo or in chat. A leaked key is rotated, not re-shared.
  - **Runbook:** [`docs/RUNBOOK.md`](../RUNBOOK.md) covers the wedding-day tasks: restore a backup, turn a Hot Period on or off, check email sending, rotate a key, and who to call. Each Tech Deputy rehearses the backup restore once before invitations go out.
  - **Change freeze:** from 7 days before the first Ceremony, only fixes that a Tech Deputy can roll back. Claude may deploy such a fix to production on the builder's own command in chat (ADR-020, amended).
  - **Budget alerts:** AWS Budgets at $25 and $50 a month, emailed to the builder and every Tech Deputy.
- **Considered Options:** a single deputy (one person can also be unreachable at a wedding); a shared admin password (no record of who did what, and it can't be revoked per person).
- **Consequences:** Onboarding each Tech Deputy takes an hour: mailbox access, their own logins, and one restore rehearsal. Offboarding after the wedding is part of the Closed Wind-down Stage (ADR-016).
