# Bulk Import

**What it does:** an Admin (or the Super Admin) uploads a CSV of Households and Guests, reads a dry-run **preview** (every Household as Create, or Error with row numbers, and a summary), then presses **Apply**, which creates them through the Households service in one transaction, or **Cancel**. The uploaded file is never stored; the parsed preview lives only until it is applied, cancelled or 24 hours old.

Spec 2.3 (issue #15). This page describes ticket #142, the thin slice. Later tickets add Excel files, column mapping, Update and Skip (re-uploads), Contact merging, proposers and status, and the remaining fields; each adds a section below. Decisions: [ADR-006](../../adr/006-guest-list-bulk-import.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md), [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md). Users' view: Admin manual, "Importing a guest list".

## How it works

### Pipeline (`api/src/wedding_api/`)

Each stage is its own small module so later tickets slot in without touching the others.

| Stage | Module | Today |
| :-- | :-- | :-- |
| Sheet reader | `import_sheet.py`: `read_sheet(bytes, kind) -> Sheet(names, headings, rows, row_numbers)`; `SheetRefused(reason)` | CSV only: UTF-8 with or without a BOM, comma or semicolon (the first line decides). Limits 5 MB, 5,000 data rows, 60 columns. Blank rows dropped; `row_numbers` keep the sheet's numbering (headings are row 1). `xlsx` is refused (`unsupported_kind`): the one place Excel slots in. |
| Column mapper | `import_mapper.py`: `ImportField` (closed enumeration), `map_headings`, `apply_mapping`, `template_csv` | The headings must be the template's (`wrong_headings` otherwise); the mapping is the identity. A test asserts the field list holds nothing health-related; unmapped columns are dropped and never stored. Synonyms, suggestions and a corrected mapping go here later. |
| Normalizer (pure) | `import_normalise.py`: `normalise_row(raw) -> NormalRow` | Names whitespace-collapsed (≤ 200), Side (`bride`/`groom` and "Bride's side" spellings), phone and email through `contact_normalise` (the one shared normaliser). Field errors `(field, code)` never carry the value. |
| Matcher | `import_match.py`: `match_existing(conn, name_keys)` | Returns nothing: every Household is a Create. The re-upload ticket fills it in (same normalized name plus a shared Contact). |
| Planner (pure) | `import_plan.py`: `plan(rows, size_cap)`, `summarise` | Groups rows by normalized Household name in sheet order; default Side = the first Side given; duplicate Guest names, repeated phones/emails collapse or error; over the Size Cap is an error (`household_full`). A Household with any error is `error` as a whole. |
| Applier | `imports.py`: `Imports.apply` | `Households.create_on(conn, …)` for each Create Household, all on one connection (`engine.begin()`), `how = "family_list"`. Any refusal rolls everything back: `409 apply_failed`, the batch stays `previewed`. |

`Imports` (`imports.py`) stores and serves batches; `imports_routes.py` is the HTTP layer. `Households.create_on(conn, actor_id, body)` is `create` on the caller's connection (the new public seam for batches).

### Data (migration `0017`, phase `expand`, no downgrade)

| Table | Columns | Notes |
| :-- | :-- | :-- |
| `import_batches` | `id`, `uploaded_by`, `file_kind` (`csv`, `xlsx`), `status` (`previewed`, `applied`, `cancelled`, `expired`), `summary` (counts), `created_at`, `expires_at` (+24 h), `applied_at` | The record that stays. No file name, headings or cell values. |
| `import_batch_rows` | `batch_id`, `seq`, `action` (`create`, `update`, `skip`, `error`), `payload` (the planned Household: name, Side, Guests with row numbers, Contacts, errors) | Only while `previewed`: deleted on apply, cancel and expiry. Holds names and contacts, so it is real data in production. |

Expiry runs lazily at the start of every import call (`Imports._sweep`, in its own transaction so a later refusal can't undo it); an ops-entrypoint sweep can be added if batches pile up unread.

### Endpoints (all under `/api`, staff Session; every one needs `import_households`)

| Method and path | Does |
| :-- | :-- |
| `GET /imports/template.csv` | The headings, no data. |
| `POST /imports` | Multipart `file` (and optional `kind`, else from the file name's extension): reads it, plans it, stores the preview. `201 {id, status, file_kind, summary, …}`, or `422 {"error": "invalid_file", "reason"}` (`wrong_headings`, `not_utf8`, `empty_file`, `no_rows`, `too_many_rows`, `too_many_columns`, `file_too_large`, `unsupported_kind`, `not_a_sheet`). No mapping step yet (the mapping is implicit). |
| `GET /imports/{id}` | The batch record (counts only). |
| `GET /imports/{id}/preview?action=&page=` | 50 Households a page, errors first, then sheet order; `action` filters. `409 not_previewed {status}` once applied, cancelled or expired. |
| `POST /imports/{id}/apply` | `200 {id, status, households_created, guests_created}`; `409 not_previewed`; `409 apply_failed` (nothing written). |
| `POST /imports/{id}/cancel` | `200 {id, status: "cancelled"}`; rows deleted. |

The multipart body is read with `python-multipart` (a runtime dependency since #142). Starlette may spool an upload over 1 MB to the function's temporary disk for the length of the request: it is never written to object storage and is deleted with the request. Through CloudFront the web app builds the multipart body as text so the write carries its SHA-256 like every other write (`web/src/Imports.tsx`).

## Permissions and access checks

- **Import Households** (`import_households`, group Households, Admin default, grantable by the Super Admin only). Inviters and Coordinators get the fixed `403`, signed out `401`.
- A batch is the uploader's: another person's id (an Admin B asking for Admin A's batch) is `404`, so ids confirm nothing. The Super Admin may read any batch and its preview (`GET`) but applying or cancelling another person's batch is the fixed `403`.
- The Super Admin's own imports work like an Admin's.

## Logging

`import previewed` (`batch`, `by`, `kind`, `households`, `guests`, `errors`), `import applied`, `import cancelled`, through `logs.event`. Never the file name, headings, names, phones or emails. Fields are registered in `imports_routes.py` and listed in [logging-and-alarms.md](logging-and-alarms.md).

## Tests

`api/tests/test_import_csv.py` through the HTTP API against the seed wedding: upload → preview → apply read back through `/api/households`; cancel; apply once; expiry and row deletion; the file not in storage and the record holding no names; a seed Household not in the sheet unchanged (record and history); error rows (row numbers, filters, never applied); the Size Cap; all-or-nothing apply; refused files (table); BOM and semicolons; the template; no health-related field; every route for Inviter and Coordinator (`403`), signed out (`401`), another Admin (`404`) and the Super Admin (read yes, apply no); the known seed Guest never in a log line. Web: `web/src/Imports.test.tsx`, `web/e2e/imports.e2e.ts`, screenshot routes `import`, `import-preview`, `import-admin`.

## Known issues

- Re-uploading a sheet creates its Households again (no matching yet): the Admin manual says so. Matching, Update and Skip are the next ticket.
- Imported Households have no Proposer (Spec 2.2's ticket #146).
- A Household with no Side on any row is an error (`side required`); there is no wedding-wide default Side.
- Only the first 50 Households of a filter are fetched per page; the screen pages with Previous and Next.
