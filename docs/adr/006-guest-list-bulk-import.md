# ADR-006: Guest List Bootstrapping & CSV/Excel Bulk Import

- **Status:** Decided
- **Context:** Indian wedding guest lists typically start as family spreadsheets (200–500+ people). Manual one-by-one entry is slow and error-prone, especially when updating ceremony invites or phone numbers iteratively.
- **Decision:** Include a **CSV/Excel bulk importer** in the MVP with:
  1. **Column Mapping UI:** Map spreadsheet columns to Household name, contact phone(s), invited ceremonies, physical invite flag, and dietary notes.
  2. **Phone Normalization:** Auto-normalize numbers to E.164 format (defaulting 10-digit numbers to `+91`) and flag invalid or duplicate phone numbers.
  3. **Dry-Run Preview & Idempotent Upsert:** Show a diff preview (`Create`, `Update`, `Skip/Error`) before committing so re-uploading an updated master sheet never creates duplicate Households.
