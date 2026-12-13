# ADR-003: Client Platform & Coordinator Offline Sync

- **Status:** Decided (amended 2026-12-14: last-write-wins replaced by immutable Ops Events + Ops Conflicts)
- **Context:** Needs Web and Android, the native Share Sheet for personal WhatsApp, and resilience at venues/stations with poor signal. Several Coordinators can act on the same Guest while offline.
- **Decision:** A single React/TypeScript web app wrapped in **Capacitor** for Android. Coordinator actions are recorded as **immutable Ops Events** (`picked_up`, `no_show`, `arrived`, `checked_in`) in a local Offline Action Queue (IndexedDB/SQLite) and delivered idempotently on reconnect. A Guest's status is **derived** from their events; nothing is overwritten. Contradictory events for the same Guest and booking raise an **Ops Conflict** for an Admin.
- **Considered Options:** Last-write-wins, rejected: a late-syncing `picked_up` and an online `no_show` would silently erase one real-world fact and hide a duplicate cab that someone pays for.
