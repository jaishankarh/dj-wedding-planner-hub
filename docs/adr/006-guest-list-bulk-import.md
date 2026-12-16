# ADR-006: Guest List Bootstrapping & CSV/Excel Bulk Import

- **Status:** Decided
- **Context:** Indian wedding guest lists typically start as family spreadsheets (200–500+ people). Manual one-by-one entry is slow and error-prone, especially when updating ceremony invites or phone numbers iteratively.
- **Decision:** Include a **CSV/Excel bulk importer** in the MVP with:
  1. **Column Mapping UI:** Map spreadsheet columns to Household name, Contacts (phone numbers, email addresses, postal address), Preferred Channel, Preferred Language, invited ceremonies, and per-Guest Diet, Food Needs and Access Needs (ADR-023). Health Notes are never imported: they need the Guest's own consent.
  2. **Phone Normalization:** Auto-normalize numbers to E.164 format (defaulting 10-digit numbers to `+91`) and flag invalid or duplicate phone numbers. Lower-case and validate email addresses, flagging invalid or duplicate ones.
  3. **Proposer Column (required):** Each row names the proposer (Inviter or Admin) whose Invitation Quota (ADR-009) it counts against. Rows with an unknown proposer, or that would push that proposer over Quota, are shown as `Error` in the preview and not applied.
  4. **Status Column (optional):** `Proposed` (default when blank) or `Accepted`. An `Accepted` row is applied only if the uploader is allowed to accept for that row's proposer (their Admin, or the Super Admin); otherwise it is an `Error` in the preview, so an import can never bypass Acceptance.
  5. **Dry-Run Preview & Idempotent Upsert:** Show a diff preview (`Create`, `Update`, `Skip/Error`) before committing so re-uploading an updated master sheet never creates duplicate Households.
