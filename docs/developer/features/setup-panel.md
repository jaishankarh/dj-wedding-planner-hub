# Setup Panel

**What it does:** the one place the wedding's setup lives (glossary: **Setup Panel**). It opens for the Super Admin and anyone holding **Manage Setup**: a **Setup** entry on their home screen leads to `/setup`, a 390 px home that shows **C** (the first Ceremony's date, or *Date to be announced*) and how many Ceremonies still have no date, then one card per **Setup section** the person may use. Later specs add their sections (Places, Gateways, Hotels and Room Types, Travel Options, Vendors, Vehicle Types, Availability) by registering them, never by editing the shell.

Spec 3.1 (issue #18), ticket #181. Decisions: [ADR-019](../../adr/019-invitations-before-ceremony-dates.md), [ADR-001](../../adr/001-backend-and-rbac.md).

## How it works

- **Section registry** (`web/src/setupSections.ts`): `registerSetupSection({key, title, description, permission, path})`. Registering the same `key` again replaces it. `sectionsFor(permissions)` returns the sections whose `permission` the person holds, in registration order.
- **Where sections are registered:** `web/src/setupSectionList.ts`, one `registerSetupSection` call per section. The Setup home imports it once. Today: **Places** (`manage_setup`, `/places`) and **Unpinned queue** (`manage_bookings`, `/places/unpinned`, Spec 6.1 #303; see [places-and-availability.md](places-and-availability.md)), **Hotels** (`manage_setup`, `/hotels`, Spec 6.1 #305), **Vendors** (`/vendors`; its **Ceremonies served** is Spec 6c.1 #325, [headcounts.md](headcounts.md)) and **Vehicle Types** (`/vehicle-types`), both `manage_setup`, Spec 6.1 #306, **Ceremonies** (`manage_setup`, `/ceremonies`) **Ceremony Kinds** (`manage_setup`, `/ceremony-kinds`; changing a default city needs `set_ceremony_kind_city`, checked by the API), **Help Number** (`manage_setup`, `/help-number`) and **Card QR** (`manage_setup`, `/card-qr`), both Spec 5.1 ([card-qr.md](card-qr.md)).
- **Setup home** (`web/src/Setup.tsx`, route `/setup`): reads the caller's Permissions from `GET /api/my-access` (`useMyAccess`) and the programme from `GET /api/ceremonies` (for C and `undated_count`). Without the Permission of any registered section it shows the no-permission message (a stale link); a Manage Bookings holder has the Unpinned queue, so is let in and sees only that. The home has no API of its own: every section's own endpoints check the Permission on every call, and the registry only decides what is shown.
- **Home screen:** the **Setup** button appears only when `GET /api/my-access` lists `manage_setup` or `manage_bookings`; **Ceremonies** (the read-only programme) is there for every staff person.

## Adding a section

1. Build the section's screen and its API (each endpoint declares its own Permission in the route policy).
2. Add one call to `web/src/setupSectionList.ts`:

   ```ts
   registerSetupSection({ key: "places", title: "Places", description: "Venues, Gateways and Hotels by city.", permission: "manage_setup", path: "/places" });
   ```

3. Route the path in `web/src/App.tsx`, add the screen to `web/e2e/routes.ts` for 390 px screenshots, and document the section in this page's list and in the Super Admin manual.

## Permissions and access checks

- `manage_setup` (registered in Spec 1.1, granted by the Super Admin, in no Role's default bundle) shows the panel. The Super Admin holds it like every Permission.
- A section may name another Permission; it is hidden from anyone without it.

## Tests

- `web/src/Setup.test.tsx`: C and the undated count; Date to be announced with no dated Ceremony; a test-registered section appears and one needing a Permission the person lacks is hidden, with no change to the shell; no-permission message without Manage Setup; the home's Setup entry only for holders.
- `web/e2e/ceremonies.e2e.ts`: a Manage Setup holder reaches Setup from home; a Coordinator has no Setup entry and a stale `/setup` link says they don't have permission.
- Screenshots: `setup` in `web/e2e/routes.ts`.

## Known issues

None yet.
