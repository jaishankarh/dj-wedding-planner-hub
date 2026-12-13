# ADR-003: Client Platform & Coordinator Offline Sync

- **Status:** Decided
- **Context:** Needs both Web and Android interfaces, native Share Sheet support for personal WhatsApp attachments, and resilience at venues/stations with poor mobile signal.
- **Decision:** Build a single React/TypeScript web app wrapped in **Capacitor** for Android. Implement an append-only **Offline Action Queue** (IndexedDB/SQLite) for Coordinators that replays timestamped operational events (`picked_up`, `checked_in`, `arrived`) idempotently using last-write-wins on reconnect.
