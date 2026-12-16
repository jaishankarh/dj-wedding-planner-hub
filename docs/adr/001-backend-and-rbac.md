# ADR-001: Centralized Scale-to-Zero Backend & Permission-Based Access

- **Status:** Decided (amended 2026-12-14: fixed roles replaced by Roles + individually granted Permissions; amended 2026-12-16: providers chosen in ADR-012 and ADR-013; amended 2026-12-17: staff login; Super Admin holds every Permission; View ID Proofs)
- **Context:** Several family Admins from both Sides, Inviters, field Coordinators and Guests need synchronized live data across Web and Android, without paying for an always-on server. The families do not want every Admin to see every cost.
- **Decision:** Use a centralized, scale-to-zero backend (FastAPI + PostgreSQL + object storage; providers and region in ADR-012 and ADR-013). Access is checked against **Permissions**, not role names:
  1. **Roles** (`Super Admin`, `Admin`, `Inviter`, `Coordinator`, `Guest`) only grant a default bundle of Permissions.
  2. **Cost Permissions** (view costs, record Expenses, set Bearing Side, view Settlement) and **Bulk Send** are never implied by a Role other than Super Admin; the Super Admin grants them to individuals. **View ID Proofs** is granted to individuals by an Admin (or the Super Admin), scoped to chosen hotel Places or to all (ADR-005).
  2a. **The Super Admin can do everything.** There is one Super Admin (the builder, Jaishankar Hebballi), and they hold every Permission, present or future, without being granted it.
  3. `Guest` access is a Magic Link scoped to exactly one Household (or one Guest within it).
  4. **Staff login** (Super Admin, Admin, Inviter, Coordinator) is by an email One-Time Code from `codes@`. There is no SMS (India's DLT sender registration expects a registered business) and no WhatsApp code (WhatsApp is Personal-only, ADR-011). A login lasts 30 days on a device. An Admin can sign out any person or device. The Planning Digest reminds Coordinators to log in the day before each Ceremony. A Telegram code can be added later behind the One-Time Code sender (ADR-012).
- **Considered Options:** Three fixed roles with Admins seeing all costs (original), rejected because the two Sides want cost visibility decided person by person.
