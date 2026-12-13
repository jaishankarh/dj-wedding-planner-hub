# ADR-001: Centralized Scale-to-Zero Backend & Permission-Based Access

- **Status:** Decided (amended 2026-12-14: fixed roles replaced by Roles + individually granted Permissions)
- **Context:** Several family Admins from both Sides, Inviters, field Coordinators and Guests need synchronized live data across Web and Android, without paying for an always-on server. The families do not want every Admin to see every cost.
- **Decision:** Use a centralized, scale-to-zero backend (FastAPI + PostgreSQL + Cloudflare R2). Access is checked against **Permissions**, not role names:
  1. **Roles** (`Super Admin`, `Admin`, `Inviter`, `Coordinator`, `Guest`) only grant a default bundle of Permissions.
  2. **Cost Permissions** (view costs, record Expenses, set Bearing Side, view Settlement) and **Bulk Send** are never implied by a Role; the Super Admin grants them to individuals.
  3. `Guest` access is a Magic Link scoped to exactly one Household (or one Guest within it).
- **Considered Options:** Three fixed roles with Admins seeing all costs (original), rejected because the two Sides want cost visibility decided person by person.
