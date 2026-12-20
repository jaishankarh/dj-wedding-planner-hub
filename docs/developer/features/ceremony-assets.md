# Ceremony Assets

**What it does:** an Admin uploads a **Ceremony Asset** (a Card, an Image or a Video designed outside the app) for a Ceremony, straight from their phone into the public bucket. The API checks the file once it has arrived, and the Ceremony screen lists the assets with a preview and a **Copy address** button for the asset's permanent public address. Staff who send Invitations (Inviters) see the same list read-only. This page covers the first ticket of the spec (#178: upload, confirm, list, remove an unfinished or failed upload); later tickets add labels and order, language, Shared by default, retire and restore, permanent delete, the schedule-change flag and External Links.

Spec 3.2 (issue #19), ticket #178. Decisions: [ADR-032](../../adr/032-ceremony-asset-public-addresses.md) (the address shape, direct upload, why not through the API or signed links), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) (storage behind the provider interface), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (logs). The storage operations it uses are in [providers.md](providers.md) (#177).

## How it works

### Data (migration `0013`, phase `expand`, no downgrade)

`ceremony_assets`: `id` (UUID), `ceremony_id` (references `ceremonies`), `kind` (`card`, `image`, `video`; `CHECK`), `label` (1–80, staff-only), `status` (`uploading`, `ready`, `failed`; text with a `CHECK` so a later expand can extend it), `failure_code` (set exactly when `failed`), `storage_key` (unique), `content_type`, `size_bytes` (**the size declared at the start**, which confirm checks against), `original_file_name` (1–200, staff-only), `uploaded_by`, `uploaded_at`, `confirmed_at`. Rows of failed uploads stay until staff remove them. A Ceremony that is Date to be announced takes assets like any other.

### Upload and confirm

1. **Start** (`POST /api/ceremonies/{ceremony_id}/assets`, `{kind, label, file_name, content_type, size}`, nothing else). Refused before anything is created (`422`, `{"error": code}`): `unknown_kind`, `type_not_allowed` (Cards and Images: PDF, JPEG, PNG, WebP; Videos: MP4 only; SVG, HTML and everything else refused), `too_large` (15 MB; 50 MB for MP4), `invalid_size`, `invalid_label`, `invalid_file_name`, `invalid_request`; `404 not_found` for an unknown or removed Ceremony. Otherwise it creates the asset as *uploading* with the key `ceremony-assets/<secrets.token_hex(16)>/<ascii-safe name>` and answers `201 {asset, upload: {url, fields, expires_at}}`, where `upload` is the storage provider's `upload_form` for exactly that key, content type, `inline; filename="…"` disposition and a size range of exactly the declared size.
2. **The browser's upload.** A plain multipart `POST` of `fields` and then the file (last, named `file`) to `upload.url`, using `XMLHttpRequest` for progress (`web/src/storageUpload.ts`, the one file besides `api.ts` allowed to send a request; `api.test.ts` enforces it); it must not go through the API fetch wrapper (which adds a body hash header for CloudFront's origin access control). In dev the form's URL is `/api/dev/uploads/public` (the fake); on AWS it is the bucket's regional endpoint (CORS allows `POST` from the app origin only).
3. **Confirm** (`POST …/assets/{asset_id}/confirm`, empty body). In one transaction with the asset row locked: `stat` the object; if there is none the asset stays *uploading* and the answer is `409 not_uploaded` (so a slow phone can retry); a size different from the declared one → `size_mismatch`; a content type different from the declared one → `type_mismatch`; first bytes that are not the declared type's magic number (`%PDF-`, `FFD8FF`, the PNG signature, `RIFF….WEBP`, `ftyp` at byte 4) → `content_mismatch`. On any of these the object is **deleted** and the asset marked *failed*: the answer is `422 {"error": "upload_failed", "reason", "message", "asset"}`. Otherwise it is *ready*: `200` with the asset and its `address`. Confirming a ready asset again returns it unchanged; confirming a failed one is `409 already_failed`.
4. **Remove** (`DELETE …/assets/{asset_id}` → `204`): only an *uploading* or *failed* asset (deletes its row and any stored object). A *ready* asset is `409 asset_is_ready`: retiring and permanent delete come with later tickets (the Super Admin's Delete Ceremony Asset Files).

An asset id used under a different Ceremony's path is `404 not_found` for confirm and remove.

### Listing

`GET /api/ceremonies/{ceremony_id}/assets` → `{assets: [...]}` oldest first, each `{id, ceremony_id, kind, label, status, content_type, size, file_name, uploaded_by (name), uploaded_at, address, failure}`. `address` is the provider's `public_address` and is present only once *ready*; `failure` is `{code, message}` for a failed one. File name and label are staff-only (this endpoint is staff-only).

### Keys and addresses

128 random bits (32 hex characters); never reused or overwritten; the file name is the original's ASCII form (accents transliterated, other characters `-`, 60 characters at most) plus the extension of the checked type, so a hostile name can't change the path, add a segment or serve as another type. The original name is kept in the row for staff.

### Endpoints

| Method and path | Needs |
| :-- | :-- |
| `GET /api/ceremonies/{ceremony_id}/assets` | `manage_invitations` or `send_to_circle` (`require_any`) |
| `POST /api/ceremonies/{ceremony_id}/assets` | `manage_invitations` |
| `POST /api/ceremonies/{ceremony_id}/assets/{asset_id}/confirm` | `manage_invitations` |
| `DELETE /api/ceremonies/{ceremony_id}/assets/{asset_id}` | `manage_invitations` |

Coordinators hold neither Permission: `403` with the fixed body; signed out is `401`.

### Web (`web/src/CeremonyAssets.tsx`)

The **Assets & links** section of the Ceremony screen (`/ceremonies/<id>`). It asks `/api/my-access` for Permissions only to show or hide controls (the API decides every call): nothing for a person with neither Permission; the list and Copy address for Send to Circle; the upload form (file, label, Kind, progress bar) and Remove for Manage Invitations. The public-address warning is always shown. Previews: images as thumbnails, videos in a player, PDFs as a link that opens in a new tab. Files the browser can tell are the wrong type or too big are refused before the API is called; the API checks again. The component is separate from the External Links one (#180) so the two merge cleanly.

## Permissions and access checks

`manage_invitations` (Admin default) writes; `manage_invitations` or `send_to_circle` (Inviter default) reads. Every route uses `require` / `require_any`, so the route-inventory test covers them. **These endpoints are wedding-level and take no Household id**: an asset belongs to a Ceremony, never to a Household, and the response holds no Guest data. There is no cross-Household access catalogue file yet (it comes with #6); when it exists, these four routes are recorded in it as wedding-level. Until then `test_the_endpoints_are_wedding_level_and_take_no_household_id` asserts that no route path has a Household parameter.

## Logs

Logger `wedding_api.ceremony_assets`: asset id, Ceremony id, kind, size, outcome (`ready` or the failure code) and the User id, and refusal codes. Never a file name, label or address. There is no scrubbing logging module yet (ADR-021 will add one); until then this module logs only those fields by construction, and a test fails if a seed file name or label appears in any log line.

## Tests

- `api/tests/test_ceremony_assets.py`, through the HTTP API against PostgreSQL and the fake storage: the full flow (start, upload to the form, confirm, served at its address with its content type, listed); every refusal before upload; HTML renamed `.jpg`, a renamed SVG, PDF/PNG swapped, a different size, and the form's own size range refused at confirm or upload (object deleted, status failed, nothing served); keys random, ASCII and never reused, a hostile name; undated Ceremony; unfinished and failed removal; ready not removable; Inviters list only; Coordinators and signed-out refused with no data on every endpoint; cross-Ceremony ids `404`; no Household in any path; no file name or label in logs; the seed assets served and the seed idempotent (a missing file is put back).
- `api/tests/test_migrations.py`: `0013` upgrades a database with a Ceremony on it, is an expand and has no downgrade.
- `web/src/CeremonyAssets.test.tsx` (warning, list and previews, PDF link, upload with the storage POST, refusal and Remove, Inviter read-only, Coordinator nothing) and `web/e2e/ceremonies.e2e.ts` (uploads an image at 390 px, Inviter view; a renamed web page fails and is removed).
- Screenshot routes `assets-admin`, `assets-inviter`, `assets-failed` (`web/e2e/routes.ts`, whose `upload` option picks a file first).

## Known issues

- A *ready* asset can't be removed or hidden yet (retire and permanent delete are later tickets of Spec 3.2). Test uploads on a shared environment therefore stay; use staging.
- An abandoned upload (tab closed mid-way) stays *uploading* until someone removes it; there is no automatic sweep. Its file, if it arrived, is reachable only at its unguessable address; Remove deletes it.
- Confirm reads only the first bytes: it proves the type's signature and size, not that the whole file is a valid PDF, image or video.
- The AWS adapter's presigned POST, the CloudFront behaviour and CORS are covered by #177's provider and OpenTofu tests; the whole browser-to-bucket path on AWS is first seen on staging.
