# ADR-001: Centralized Scale-to-Zero Backend & RBAC

- **Status:** Decided
- **Context:** 4–5 family Admins, multiple field Coordinators, and Guests need synchronized live data across Web and Android, without paying for an always-on server.
- **Decision:** Use a centralized, scale-to-zero backend (FastAPI + PostgreSQL + Cloudflare R2) with three roles:
  1. `Admin`: Full read/write access including budgets, costs, and settings.
  2. `Coordinator`: Operational access (arrivals, cab pickups, room check-ins, ID proof viewing); financial/cost data is strictly hidden.
  3. `Guest`: Zero-login Magic Link scoped strictly to their own Household.
