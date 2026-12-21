# Bulk Import

**What it does:** an Admin (or the Super Admin) uploads a CSV or Excel file of Households and Guests, chooses the sheet and says which column means what, reads a dry-run **preview** (every Household as Create, or Error with row numbers, and a summary), then presses **Apply**, which creates them through the Households service in one transaction, or **Cancel**. The uploaded file is never stored; the parsed preview lives only until it is applied, cancelled or 24 hours old.

Spec 2.3 (issue #15). This page describes tickets #142 (the thin slice), #143 (every value checked in the preview), #144 (Excel files and column mapping) and #145 (re-uploads: Update, Skip, staleness, Past imports). Later tickets add Contact merging, proposers and status; each adds a section below. Decisions: [ADR-006](../../adr/006-guest-list-bulk-import.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md), [ADR-023](../../adr/023-per-guest-diet-access-needs-and-health-notes.md). Users' view: Admin manual, "Importing a guest list".

## How it works

### Pipeline (`api/src/wedding_api/`)

Each stage is its own small module so later tickets slot in without touching the others.

| Stage | Module | Today |
| :-- | :-- | :-- |
| Sheet reader | `import_sheet.py`: `read_workbook(bytes, kind) -> Workbook(sheets=[Sheet(name, hidden, headings, rows, row_numbers, problem)])`, `read_sheet` (first usable sheet), `sniff_kind(bytes, filename)`; `SheetRefused(reason)` | `csv`: UTF-8 with or without a BOM, comma or semicolon (the first line decides), one unnamed sheet. `xlsx`: openpyxl `read_only=True, data_only=True` (formulas never evaluated: the cached value, or blank when Excel never calculated it), datetimes at midnight and dates as ISO dates, whole floats as integers (a phone typed as a number keeps its digits), hidden sheets listed with `hidden`. `xlsm` and `xls` are only ever refused. Limits 5 MB, 5,000 data rows, 60 columns (a sheet over a limit, or empty, carries a `problem` and is refused only when chosen; the file is refused when no sheet is usable). First non-blank row is the heading row; `row_numbers` keep the sheet's numbering. |
| Column mapper | `import_mapper.py`: `ImportField` (closed enumeration), `LABELS`, `REQUIRED`, `SYNONYMS`, `suggest_mapping`, `check_mapping`, `apply_mapping`, `headings_key`, `field_list`, `template_csv` | A mapping is `{ImportField: column index}`. Suggestions: each field goes to the first column whose normalized heading (lower case, punctuation as spaces) is one of its English synonyms; each column once. Headings with a health word (`health*`, `medical*`, `allerg*`, `condition*`, …) are never suggested whatever else matches. `check_mapping` refuses an unknown field, a column outside the sheet, a column used twice and a missing Household name or Guest name, naming each (`unknown_field`, `invalid_column`, `column_used_twice`, `not_mapped`). `apply_mapping` returns every field, `""` for the unmapped, so unmapped columns go no further. **Adding a field:** an `ImportField` member, its template heading in `TEMPLATE_HEADINGS`, its synonyms in `SYNONYMS` (synonyms for `phone_2`, `phone_3`, `email_2`, `address`, `channel`, `language`, `diet`, `food_needs`, `access_needs`, `birth_date` and `age` are already listed and used once a member of that name exists). A test asserts the list holds nothing health-related. |
| Normalizer (pure) | `import_normalise.py`: `normalise_row(raw, today, may_enter_ages) -> NormalRow` | See *Normalizer rules* below. Field errors `(field, code)` never carry the value. |
| Matcher | `import_match.py`: `match_existing(conn, planned)`, `snapshot(conn, keys, lock)`, `contact_identity` | See *Re-uploads* below. |
| Planner (pure) | `import_plan.py`: `plan(rows, size_cap, edges, reference)`, `summarise` | Groups rows by normalized Household name in sheet order; default Side = the first Side given; Household-level Preferred Channel and Preferred Language take the first value given and a different later one is `conflicting_value`; duplicate Guest names are an error and repeated phones, emails and addresses collapse into one Contact; over the Size Cap is an error (`household_full`); a phone or email two Households carry is a `shared_contact` warning on each (`warnings`, never an error); each Guest with a birth date or age gets `age_group` from Spec 2.1's bands and reference date. A Household with any error is `error` as a whole. |
| Applier | `imports.py`: `Imports.apply` | Checks the fingerprint (`409 stale_preview`), then `Households.create_on(conn, …)` for each Create Household and `update_on`, `add_contact_on`, `add_guest_on`, `update_guest_on` for each Update, all on one connection (`engine.begin()`), `how = "family_list"`. Any refusal rolls everything back: `409 apply_failed`, the batch stays `previewed`. |

Upload flow: `Imports.upload` reads the file, stores every sheet as plain strings in `import_batch_sheets` and answers `status: "uploaded"` with `fields` (key, label, required) and per sheet `{name, hidden, problem, headings, rows, sample (3 rows), suggested {field: column}, from_saved}`. A file with one sheet whose headings are all template headings (`is_template`) goes straight to `previewed`, so a template CSV still needs no mapping step. Otherwise `POST /imports/{id}/mapping` (`Imports.map`) validates the mapping, normalizes and plans the chosen sheet, replaces the batch's preview rows, records `sheet_name` and the mapping used, and remembers the mapping; it can be repeated until Apply. The remembered mapping (`import_mappings`, per uploader, key = SHA-256 of the sorted set of headings, value = `{field: heading text}`) is looked up at upload and returned as `suggested` with `from_saved: true`; it follows the headings, not their positions.

`Imports` (`imports.py`) stores and serves batches; `imports_routes.py` is the HTTP layer. `Households.create_on(conn, actor_id, body)` is `create` on the caller's connection (the new public seam for batches).

### Normalizer rules (`import_normalise.py`)

Pure and total: never raises, no value in any error. Blank means "not given" and takes Spec 2.1's default.

| Field (column) | Rule | Error codes |
| :-- | :-- | :-- |
| Names | whitespace-collapsed, 1 to 200 characters | `required`, `too_long` |
| `side` | `bride` / `groom` and "Bride's side" spellings | `invalid_side` |
| `phone`, `phone 2`, `phone 3` | `contact_normalise.normalise_phone`: separators ignored; 10 digits, `0` + 10, `91` + 10, `+91`, `0091` are all `+91…`; another country needs `+` and 8 to 15 digits | `invalid_phone` (field names the column) |
| `email`, `email 2` | `normalise_email`: trimmed, lower-cased, validated | `invalid_email` |
| `address`, `city`, `postal code`, `country` | all blank = none; else `normalise_postal` (country `IN` by default or "India"; India needs a 6-digit PIN) | `required`, `too_long`, `invalid_pin`, `invalid_postal_code`, `invalid_country` on the column |
| `preferred channel`, `preferred language`, `diet` | one value through a synonym table (`email`, `whatsapp`, `signal`, `telegram`, `hand_delivery`, `post`; `en kn ta hi` and their names; `veg`, `non_veg`, `jain` with "vegetarian", "non-veg"…) | `invalid_channel`, `invalid_language`, `invalid_diet`; the error carries `allowed` |
| `food needs`, `access needs` | a list split on `,` `;` `/`, each through a synonym table, stored in the fixed order of Spec 2.1 | `invalid_food_needs`, `invalid_access_needs` (whole cell), with `allowed` |
| `birth date` | ISO `2010-03-15` or day/month/year with a four-digit year (`/`, `-`, `.`); not in the future (wedding time zone), not over 120 years back | `invalid_birth_date`, `birth_date_in_future`, `birth_date_too_old` |
| `age` | whole years 0 to 120 | `invalid_age`; with a birth date too, `age_and_birth_date` |
| ages without Enter RSVPs | upload and apply take the caller's `enter_rsvps` check; without it a given birth date or age is `needs_enter_rsvps` (nobody holds Enter RSVPs by default) | `needs_enter_rsvps` |

The tables hold nothing health-related: Diet, Food Needs and Access Needs are Spec 2.1's Guest fields, not Health Notes (ADR-023); there is no Health Note field and unmapped columns are never stored. The preview payload now also carries each Household's `preferred_channel`, `preferred_language`, `warnings`, each Guest's details and each Contact's `field` (the column it came from); `allowed` is added to a choice error only.

### Re-uploads: matcher, planner, staleness (#145)

**Matcher** (`import_match.match_existing`). Every row group (same `name_key`: whitespace collapsed, case-folded) is compared with the live Households of the same normalized name. A candidate *matches* when it shares at least one Contact with the group (`contact_identity`: a phone or email by value, a postal address by its collapsed lines, code and country). One match → `{"household": {...fields, live Guests, live Contacts}}`; several → `{"ambiguous": [{id, name}]}`; none → a new Household (a same-named Household with no shared Contact is not a match). Removed Households are never matched. Names are matched in Python over all Households (a wedding has hundreds), so the case-folding is the same as the planner's.

**Planner** (`import_plan.reconcile`, pure, after `plan`). For a matched Household: `match` = `{id, name}` and `changes` = `{"household": {field: [old, new]}, "contacts": [new Contacts], "guests": [{"action": "update"|"create", "id"?, "name", "row", "changes": {field: [old, new]}}]}`. The action is `update` when any of those is non-empty, else `skip`; an ambiguous match is an `error` with code `ambiguous_match` and `matches`. Rules: a blank cell never changes anything (Side, Diet, Preferred Channel and Language only when given; Food and Access Needs only when non-empty; a birth date replaces the stored one, an age is ignored when the Guest has a birth date); nothing is ever deleted and old Contacts stay; Guests match by `name_key` (two existing Guests with one name: `ambiguous_guest`; two in the sheet: `duplicate_guest` as before); a new Guest's Side is the row's, else the sheet's default, else the existing Household's; the Size Cap is checked against the live Guests plus the new ones (`household_full`); a minor's details change only with Enter RSVPs (`needs_enter_rsvps`, the same rule as editing the Guest). `summarise` adds `guest_actions` `{create, update, skip}`; after Apply `summary.applied` holds the counts written.

**Staleness.** The preview stores `import_batches.fingerprint` = SHA-256 of `snapshot(conn, keys)`: the Household Size Cap and the rows (`to_jsonb`) of every Household, Guest and Household-Contact link, removed or not, belonging to a Household whose normalized name is one of the sheet's (so a Household added or changed since, a Guest added or removed, a Contact linked or unlinked, or a lowered cap all change it). Apply recomputes it under `FOR UPDATE` on those Households, before writing anything; a difference raises `StalePreview` → `409 {"error": "stale_preview"}`, nothing written, the batch stays `previewed`. `POST /imports/{id}/mapping` with `{"repeat": true}` re-runs the preview with the stored sheet and mapping (the web's **Preview again**). Created Households of the sheet that aren't matched yet aren't in the fingerprint except by name, which is what makes a same-named Household added meanwhile stale the preview.

**Apply** writes an Update through the `Households` service on the shared connection: `update_on` (Household fields), `add_contact_on` (new Contacts), `update_guest_on` and `add_guest_on` (Guests), each with its history entry (`how = "family_list"`), and `require_room` still applies. These `*_on(conn, …)` methods are the existing write methods split in two: the public method opens the transaction and calls the `_on` one.

**Past imports** (`Imports.past`, `GET /imports`): newest first, at most 200, own batches (all for the Super Admin) with the uploader's name, file name (as given, trimmed to 120 characters, stored in `import_batches.file_name`, never logged), kind, status, times and `summary`. No row content. The batch record from `GET /imports/{id}` still carries no file name.

### Data (migrations `0017`, `0018` and `0019`, phase `expand`, no downgrade)

| Table | Columns | Notes |
| :-- | :-- | :-- |
| `import_batches` | `id`, `uploaded_by`, `file_kind` (`csv`, `xlsx`), `status` (`uploaded`, `previewed`, `applied`, `cancelled`, `expired`), `sheet_name`, `mapping` (field → heading used), `summary` (counts), `created_at`, `expires_at` (+24 h), `applied_at` | The record that stays. No file name, headings or cell values. |
| (0019) `import_batches.file_name`, `import_batches.fingerprint` | file name (≤ 120 characters, shown only in Past imports); the preview's fingerprint | Nullable; the previous API version never reads them. |
| `import_batch_rows` | `batch_id`, `seq`, `action` (`create`, `update`, `skip`, `error`), `payload` (the planned Household: name, Side, Guests with row numbers, Contacts, errors) | Only while `previewed`: deleted on apply, cancel and expiry. Holds names and contacts, so it is real data in production. |

| `import_batch_sheets` (0018) | `batch_id`, `seq`, `name`, `hidden`, `problem`, `headings`, `row_numbers`, `cells` | The uploaded sheets as strings, only while `uploaded` or `previewed` (so the mapping can be chosen or changed): deleted on apply, cancel and expiry. Real data in production. The file itself is never stored. |
| `import_mappings` (0018) | `uploaded_by`, `headings_key`, `mapping`, `updated_at` | The uploader's last mapping per exact set of headings: field → heading text, never a cell value. Kept. |

Expiry (`uploaded` and `previewed` batches, 24 hours) runs lazily at the start of every import call (`Imports._sweep`, in its own transaction so a later refusal can't undo it); an ops-entrypoint sweep can be added if batches pile up unread.

### Endpoints (all under `/api`, staff Session; every one needs `import_households`)

| Method and path | Does |
| :-- | :-- |
| `GET /imports/template.csv` | The headings, no data. |
| `POST /imports` | Multipart `file` (and optional `kind`, else from the file name's extension, else the first bytes): reads it. `201 {id, status: "uploaded", file_kind, fields, sheets, …}` (or `previewed` with `summary` for a one-sheet file in the template's headings), or `422 {"error": "invalid_file", "reason"}` (`not_utf8`, `empty_file`, `no_rows`, `too_many_rows`, `too_many_columns`, `file_too_large`, `unsupported_kind`, `not_a_sheet`, `macro_enabled`, `old_excel_format`, `password_protected`, `file_expands_too_much`). |
| `POST /imports/{id}/mapping` | JSON `{sheet, mapping: {field: column index}}`, or `{"repeat": true}` to preview again with the same sheet and mapping (`sheet` optional with one sheet; a column of `null` is ignored). `200` the batch record, `previewed`. `422 invalid_request {fields: {name: code}}` (`sheet`: `required`, `unknown_sheet`; fields as above), `422 invalid_file` for a sheet that has a `problem`, `409 not_previewed {status}` once applied, cancelled or expired. Repeatable while `uploaded` or `previewed`. |
| `GET /imports` | Past imports: `{imports: [{id, status, file_kind, file_name, uploaded_by: {id, name}, summary, created_at, applied_at}]}`, newest first; your own batches (every batch for the Super Admin). |
| `GET /imports/{id}` | The batch record (counts only; while `uploaded` also `fields` and `sheets`). |
| `GET /imports/{id}/preview?action=&page=` | 50 Households a page, errors first, then sheet order; `action` filters. `409 not_previewed {status}` once applied, cancelled or expired. |
| `POST /imports/{id}/apply` | `200 {id, status, households_created, households_updated, guests_created, guests_updated}`; `409 not_previewed`; `409 stale_preview` and `409 apply_failed` (nothing written). |
| `POST /imports/{id}/cancel` | `200 {id, status: "cancelled"}`; rows and sheets deleted. Allowed while `uploaded` too. |

### Safety of the Excel reader

Before openpyxl sees a byte: the 5 MB cap, the OLE/CFB signature (an old `.xls`, or the container Excel wraps a password-protected `.xlsx` in) refused, the zip directory read for the sum of declared uncompressed sizes (over 50 MB, or over 2,000 entries: `file_expands_too_much`), the encrypted flag on any member (`password_protected`), `xl/vbaProject.bin` or macro sheets (`macro_enabled`). `defusedxml` is installed so openpyxl parses XML with entity expansion off. Nothing is evaluated: `data_only=True` reads the cached `<v>` of a formula cell.

The multipart body is read with `python-multipart` (a runtime dependency since #142). Starlette may spool an upload over 1 MB to the function's temporary disk for the length of the request: it is never written to object storage and is deleted with the request. Through CloudFront the web app builds the multipart body as bytes (`Uint8Array`, `apiFetch` accepts it) so the write carries its SHA-256 like every other write (`web/src/Imports.tsx`).

## Permissions and access checks

- **Import Households** (`import_households`, group Households, Admin default, grantable by the Super Admin only). Inviters and Coordinators get the fixed `403`, signed out `401`.
- A batch is the uploader's: another person's id (an Admin B asking for Admin A's batch) is `404`, so ids confirm nothing. The Super Admin may read any batch and its preview (`GET`) but applying or cancelling another person's batch is the fixed `403`.
- The Super Admin's own imports work like an Admin's.

## Logging

`import previewed` (`batch`, `by`, `kind`, `households`, `guests`, `errors`; at upload for a template-headed file, else when the mapping is submitted; an `uploaded` batch logs nothing), `import applied`, `import cancelled`, through `logs.event`. Never the file name, headings, names, phones or emails. Fields are registered in `imports_routes.py` and listed in [logging-and-alarms.md](logging-and-alarms.md).

## Tests

`api/tests/test_import_values.py` (#143): every Indian phone format to one E.164 number, foreign numbers, invalid phone/email naming row and field, collapse within a Household, `shared_contact` warnings, postal addresses, the choice synonyms and unknown values with `allowed`, Household-level conflicts, birth dates and ages and the Age Group read back through `/api/households`, `needs_enter_rsvps`, error rows left out while the rest apply, the Size Cap, the wider template, another Admin's `404` and no cell value in any log line. `api/tests/test_import_csv.py` through the HTTP API against the seed wedding: upload → preview → apply read back through `/api/households`; cancel; apply once; expiry and row deletion; the file not in storage and the record holding no names; a seed Household not in the sheet unchanged (record and history); error rows (row numbers, filters, never applied); the Size Cap; all-or-nothing apply; refused files (table); BOM and semicolons; the template; no health-related field; every route for Inviter and Coordinator (`403`), signed out (`401`), another Admin (`404`) and the Super Admin (read yes, apply no); the known seed Guest never in a log line. Web: `web/src/Imports.test.tsx`, `web/e2e/imports.e2e.ts`, screenshot routes `import`, `import-preview`, `import-admin`.

`api/tests/test_import_files.py` (#144): two-sheet workbook and sheet choice, hidden sheets, Excel dates and numbers, cached formula values, suggestions and the health guard, the mapping's refusals, remembered mappings (per uploader, by headings), unmapped and health columns never stored or returned, raw sheets deleted on apply, cancel and expiry, every refusal (xlsm, xls, password, macros, zip bomb, encrypted member, size, rows, columns), the cross-person routes and no heading or cell in logs. `api/tests/test_import_csv.py` through the HTTP API against the seed wedding: upload → preview → apply read back through `/api/households`; cancel; apply once; expiry and row deletion; the file not in storage and the record holding no names; a seed Household not in the sheet unchanged (record and history); error rows (row numbers, filters, never applied); the Size Cap; all-or-nothing apply; refused files (table); BOM and semicolons; the template; no health-related field; every route for Inviter and Coordinator (`403`), signed out (`401`), another Admin (`404`) and the Super Admin (read yes, apply no); the known seed Guest never in a log line. Web: `web/src/Imports.test.tsx`, `web/e2e/imports.e2e.ts` (fixture `web/e2e/fixtures/family.xlsx`), screenshot routes `import`, `import-preview`, `import-sheets`, `import-mapping`, `import-admin`.

`api/tests/test_import_reupload.py` (#145): the same sheet twice is all Skip and Apply changes nothing, one edited phone is one Update, a new Guest is a Guest Create inside an Update, Guest and Household field changes as old → new with `family_list` history, blank never erases and nothing is deleted, an ambiguous match is an Error naming the Households, the same name without a shared Contact is a Create, the Size Cap, a change made in the app (Household field, Guest added, same-named Household added) between preview and Apply is `409 stale_preview` with nothing written and **Preview again** recovers, a seed Household not in the sheet is unchanged through the API, Past imports (own, all for the Super Admin, file name trimmed, no row content) and the cross-person checks (401, 403, `404` for another Admin, the Super Admin cannot apply). Web: `Imports.test.tsx` (Update diff, stale, Past imports) and `e2e/imports.e2e.ts`.

## Known issues

- Only one sheet of a workbook is imported per upload; upload the file again for another sheet. The mapping step shows three sample rows of the file's own cells to the uploader (deleted with the sheets).
- The mapping screen reads the heading row only: a sheet with a title above its headings must have that row deleted first.
- A sheet cannot rename a Household or change its Contacts' details: a changed phone is a new Contact beside the old (remove the old in the app). A re-uploaded age never replaces a stored birth date. Matching reads all Households' names in Python (fine for hundreds, revisit beyond a few thousand).
- If a re-upload would make a Guest a minor who owns a Contact, Apply refuses the whole batch (`apply_failed`); fix it in the app and upload again.
- Imported Households have no Proposer (Spec 2.2's ticket #146).
- A Household with no Side on any row is an error (`side required`); there is no wedding-wide default Side.
- Only the first 50 Households of a filter are fetched per page; the screen pages with Previous and Next.
