# Ceremony Assets and links

The Ceremony's **Assets & links** section: Ceremony Assets (cards, images, short videos; #178 and later tickets) and **External Links**.

**What it does:** an Admin uploads a **Ceremony Asset** (a Card, an Image or a Video designed outside the app) for a Ceremony, from their phone, through the API (ADR-033), into the public bucket. The API checks the file, up to **4 MB**, and the Ceremony screen lists the assets with a preview and a **Copy address** button for the asset's permanent public address. Staff who send Invitations (Inviters) see the same list read-only. This page covers #178 (upload, list, remove a leftover unfinished or failed row) and #179 (edit, order, language, Shared by default, retire and restore, permanent delete, the schedule-change flag and the read interface); External Links (#180) are at the end.

Spec 3.2 (issue #19), tickets #178 and #179. Decisions: [ADR-032](../../adr/032-ceremony-asset-public-addresses.md) (the address shape, why not signed links; its direct-upload part is superseded), [ADR-033](../../adr/033-ceremony-assets-upload-through-the-api.md) (upload through the API, the 4 MB cap), [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) (storage behind the provider interface), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (logs). The storage operations it uses are in [providers.md](providers.md) (#177).

## How it works

### Data (migration `0027`, phase `expand`, no downgrade)

`ceremony_assets`: `id` (UUID), `ceremony_id` (references `ceremonies`), `kind` (`card`, `image`, `video`; `CHECK`), `label` (1–80, staff-written; Guests see it on the link pages), `status` (`uploading`, `ready`, `failed`; text with a `CHECK` so a later expand can extend it; since ADR-033 every new row is `ready`, the other two only survive on rows an older version left behind), `failure_code` (set exactly when `failed`), `storage_key` (unique), `content_type`, `size_bytes` (the file's size in bytes), `original_file_name` (1–200, staff-only), `uploaded_by`, `uploaded_at`, `confirmed_at`. Leftover unfinished or failed rows stay until staff remove them. A Ceremony that is Date to be announced takes assets like any other.

### Upload (ADR-033)

1. **Upload** (`POST /api/ceremonies/{ceremony_id}/assets`, one `multipart/form-data` request: the fields `kind`, `label`, optional `language`, and the file, named `file`; no other field). The route's body is read with the shared helper `wedding_api/uploads.py` (`MAX_UPLOAD_BYTES` = 4 MiB, `declared_too_large`, `read_capped`, `too_large_response`): a request whose `Content-Length` is far over the cap is refused before it is read, and the file is read at most one byte past the cap. Refusals, none of which store anything or leave a row: `413 {"error": "file_too_large"}` (never echoes the file); `422 {"error": code}` for `unknown_kind`, `type_not_allowed` (Cards and Images: PDF, JPEG, PNG, WebP; Videos: MP4 only; SVG, HTML and everything else refused), `invalid_size` (empty), `content_mismatch` (first bytes are not the type's magic number: `%PDF-`, `FFD8FF`, the PNG signature, `RIFF….WEBP`, `ftyp` at byte 4; this answer also carries a `message`), `invalid_label`, `invalid_file_name`, `unknown_language`, `invalid_request` (not multipart, no or several files, an unknown field); `404 not_found` for an unknown or removed Ceremony; `502 storage_unavailable` if the storage provider fails. Otherwise the API writes the file to the public bucket with `storage.put("public", key, data, content_type=…)` under `ceremony-assets/<secrets.token_hex(16)>/<ascii-safe name>`, adds the row as *ready* (deleting the object again if the row can't be written) and answers `201` with the asset, its `address` included.
2. **Remove** (`DELETE …/assets/{asset_id}` → `204`): only a leftover *uploading* or *failed* row (deletes it and any stored object). A *ready* asset is `409 asset_is_ready`: retiring and permanent delete are below (the Super Admin's Delete Ceremony Asset Files).

**Why 4 MB, not 6.** The API is a Lambda behind CloudFront. Lambda's request payload limit is 6 MB *after* base64 encoding of a binary body, which inflates a file by a third, so the largest file that fits is about 4.5 MB; 4 MB leaves room for the form around it. One constant, `uploads.MAX_UPLOAD_BYTES` (API) mirrored by `MAX_UPLOAD_BYTES` in `web/src/uploads.ts` (a test keeps them equal), governs every browser upload. A video or a big album goes in as an External Link (below).

**What was removed (Ceremony Assets only).** The three-step presigned flow: `POST …/assets` (start) returning an upload form, `POST …/assets/{asset_id}/confirm`, the 15 MB / 50 MB per-type caps, `web/src/storageUpload.ts` (the `XMLHttpRequest` upload to the bucket) and its `api.test.ts` rule, the progress bar. Still in the code and unused by Ceremony Assets: `ObjectStorage.upload_form` and its AWS and fake implementations, the fake's `POST /api/dev/uploads/{bucket}` route, the bucket's CORS and the `upload_endpoint` stack output (no browser upload uses them: ADR-033 routes every browser upload through the API, so they stay in the code for a possible future larger-file route, ADR-033 option 1).

The web app sends the form through `apiFetch(path, {method: "POST", form})` (`web/src/api.ts`): the form is encoded to multipart bytes there and the `x-amz-content-sha256` header is the hash of exactly those bytes, as CloudFront's origin access control needs. There is no progress bar (a file is at most 4 MB).

An asset id used under a different Ceremony's path is `404 not_found` for remove.

### Listing

`GET /api/ceremonies/{ceremony_id}/assets` → `{assets: [...]}` oldest first, each `{id, ceremony_id, kind, label, status, content_type, size, file_name, uploaded_by (name), uploaded_at, address, failure}`. `address` is the provider's `public_address` and is present only once *ready*; `failure` is `{code, message}` for a failed one. File name is staff-only; the label is also shown on the link pages (below).

### Keeping assets right (#179; migration `0028`, expand, no downgrade)

`ceremony_assets` gains `language` (`en`, `kn`, `ta`, `hi`; NULL = any language), `position` (new uploads take max + 1), `shared_by_default`, `retired_at`/`retired_by`, `deleted_at`/`deleted_by`. Checks: a deleted asset is retired; a Shared by default asset is not retired. The partial unique index `ceremony_assets_one_shared_per_language` on `(ceremony_id, COALESCE(language, 'any')) WHERE shared_by_default` makes "at most one Shared by default per Ceremony and language" a database rule (any language is its own value). Start also takes an optional `language`. The listing now orders by `position, uploaded_at, id` and each asset adds `language`, `position`, `shared_by_default`, `retired`, `deleted`, `before_schedule_change`.

| Action | Endpoint (`manage_invitations` unless noted) | Result |
| :-- | :-- | :-- |
| Edit | `PATCH …/assets/{asset_id}` `{label?, kind?, language?}` | `422` `invalid_request` (empty or unknown keys), `invalid_label`, `unknown_kind`, `unknown_language`, `type_not_allowed` (a PDF or image can't become a Video, nor an MP4 a Card); `409 asset_deleted`. Changing the language gives up Shared by default |
| Reorder | `PUT …/assets/order` `{order: [ids]}` | positions 1..n in that order; ids must be unique and belong to this Ceremony (`422 invalid_order`); returns `{assets}` |
| Shared by default | `POST` / `DELETE …/assets/{asset_id}/shared-by-default` | POST clears the previous holder of the same Ceremony and language in the same transaction; `409 not_current` unless ready and not retired, `409 asset_deleted` |
| Retire | `POST …/{asset_id}/retire` | sets `retired_at`, clears Shared by default; the file keeps serving; idempotent; `409 not_ready` for an unfinished upload |
| Restore | `POST …/{asset_id}/restore` | clears `retired_at`; idempotent; `409 asset_deleted` |
| Delete file | `POST …/{asset_id}/delete-file` (`delete_ceremony_asset_files`) | deletes the object, sets `deleted_at` (and retires it, clears Shared by default); the row stays, `address` becomes `null`; idempotent; `409 not_ready` for an unfinished upload |

An asset id under another Ceremony's path is `404` everywhere. A retired asset can't be removed with `DELETE …/assets/{asset_id}` (`409 asset_is_ready`).

**Retire versus delete.** Retire is the normal way to take an asset out of use: it leaves the object in the bucket, so the permanent address (ADR-032) keeps working for messages already sent, and it is reversible. Delete file removes the object for good; CloudFront caches asset paths for at most an hour, so links already sent stop working within the hour. The new Permission **`delete_ceremony_asset_files`** (group Setup) is registered with `grantable_by=()` and in no Role's bundle, so only the Super Admin holds it; a grant naming it is `400 not_grantable`.

**The schedule-change flag.** `before_schedule_change` is true when the Ceremony has a *confirmed* Schedule Change (Spec 3.1) decided after the asset's `uploaded_at`. It's advice and blocks nothing; a Proposed, declined or withdrawn change doesn't count.

### The read interface (for Spec 4.4 and later)

`ceremony_assets.ready_assets(conn, storage, ceremony_ids, language=None) -> {ceremony_id: [asset, ...]}`. A module function, not an endpoint. Every requested Ceremony id is a key, exactly as given (text or UUID) (an empty list when it has no assets); an empty input gives `{}`. Only assets that are *ready*, not retired and not deleted are returned: uploading, failed, retired and deleted ones never are. Per Ceremony the order is: the asset **Shared by default for `language`** first (with `language=None`, the Shared by default *any-language* asset); then every **any-language** asset; then **the rest** (other languages, and the same language when not shared); each group by `position`, then upload time. Each asset is `{id, ceremony_id, kind, language, content_type, size, address}`: codes only (`card`/`image`/`video`, `en`/`kn`/`ta`/`hi`/`None`), never a label, file name or display text; Guest-facing wording belongs to the screens that show it (Spec 4.2). `ceremony_assets.labels(conn, asset_ids) -> {id: label}` gives the staff-written labels to a screen that names the files.

**Where Guests see them (Spec 4.3, #206).** `GET /api/link/home` ([rsvp.md](rsvp.md)) sends, per Ceremony on the page, each asset's id, kind, label, public address and content type, plus the External Links; `web/src/guest/CeremonyMedia.tsx` shows them. So an asset's **label is visible to Guests**. The addresses are on the app's own origin (CloudFront `/ceremony-assets/*`; the fake's `/api/dev/public/*`), so the CSP's `default-src 'self'` covers images and video without widening. External Links come from `external_links.links_by_ceremony`.

### Keys and addresses

128 random bits (32 hex characters); never reused or overwritten; the file name is the original's ASCII form (accents transliterated, other characters `-`, 60 characters at most) plus the extension of the checked type, so a hostile name can't change the path, add a segment or serve as another type. The original name is kept in the row for staff.

### Endpoints

| Method and path | Needs |
| :-- | :-- |
| `GET /api/ceremonies/{ceremony_id}/assets` | `manage_invitations` or `send_to_circle` (`require_any`) |
| `POST /api/ceremonies/{ceremony_id}/assets` | `manage_invitations` |
| `DELETE /api/ceremonies/{ceremony_id}/assets/{asset_id}` | `manage_invitations` |
| `PATCH …/assets/{asset_id}`, `PUT …/assets/order`, `POST`/`DELETE …/{asset_id}/shared-by-default`, `POST …/{asset_id}/retire`, `POST …/{asset_id}/restore` | `manage_invitations` |
| `POST …/assets/{asset_id}/delete-file` | `delete_ceremony_asset_files` (Super Admin only) |

Coordinators hold neither Permission: `403` with the fixed body; signed out is `401`.

### Web (`web/src/CeremonyAssets.tsx`)

The **Assets & links** section of the Ceremony screen (`/ceremonies/<id>`). It asks `/api/my-access` for Permissions only to show or hide controls (the API decides every call): nothing for a person with neither Permission; the list and Copy address for Send to Circle; the upload form (file, label, Kind, Language; 4 MB), Remove, Edit (label, Kind, Language), Move up/down, Make Shared by default, Retire and Restore for Manage Invitations; **Delete file** (with its warning that links already sent stop working within the hour) for the holder of Delete Ceremony Asset Files only. Retired and deleted assets are listed apart under **Retired**; the schedule-change flag is a badge. The public-address warning is always shown. Previews: images as thumbnails, videos in a player, PDFs as a link that opens in a new tab. Files the browser can tell are the wrong type or over 4 MB are refused before the API is called (the 4 MB message points to External Links; `web/src/uploads.ts` has the shared cap and message); the API checks again. The component is separate from the External Links one (#180) so the two merge cleanly.

## Permissions and access checks

`manage_invitations` (Admin default) writes; `manage_invitations` or `send_to_circle` (Inviter default) reads. Every route uses `require` / `require_any`, so the route-inventory test covers them. **These endpoints are wedding-level and take no Household id**: an asset belongs to a Ceremony, never to a Household, and the response holds no Guest data. There is no cross-Household access catalogue file yet (it comes with #6); when it exists, these routes are recorded in it as wedding-level. Until then `test_the_endpoints_are_wedding_level_and_take_no_household_id` asserts that no route path has a Household parameter.

## Logs

Logger `wedding_api.ceremony_assets` (lines like `ceremony asset retired asset=… ceremony=… kind=… by=…`, also `edited` with the names of the fields changed, `reordered` with a count, `shared by default`, `restored`, `file deleted`): asset id, Ceremony id, kind, size, outcome (`ready` or the failure code) and the User id, and refusal codes. Never a file name, label or address. There is no scrubbing logging module yet (ADR-021 will add one); until then this module logs only those fields by construction, and a test fails if a seed file name or label appears in any log line.

## Tests

- `api/tests/test_ceremony_assets.py`, through the HTTP API against PostgreSQL and the fake storage: the full flow (one multipart upload, served at its address with its content type, listed); every refusal and that nothing is stored or listed after it; HTML renamed `.jpg`, a renamed SVG, PDF/PNG swapped refused; exactly 4 MB accepted, over it `413` (a file, a video, far over); storage down `502`; keys random, ASCII and never reused, a hostile name; undated Ceremony; leftover unfinished and failed rows removed (made by SQL, as no upload makes one now); ready not removable; Inviters list only; Coordinators and signed-out refused with no data on every endpoint; cross-Ceremony ids `404`; no Household in any path; no file name or label in logs; the seed assets served and the seed idempotent (a missing file is put back).
- `api/tests/test_uploads.py`: the shared cap helper (read at most cap + 1 bytes, refuse over, early Content-Length refusal, the fixed `413` body) and that the web constant equals the API's. `api/tests/test_migrations.py`: `0027` upgrades a database with a Ceremony on it, is an expand and has no downgrade.
- `web/src/CeremonyAssets.test.tsx` (warning, list and previews, PDF link, one multipart upload to the API origin only, the API's refusal, the 4 MB check before sending and the `413` message, Inviter read-only, Coordinator nothing) and `web/e2e/ceremonies.e2e.ts` (uploads an image at 390 px, Inviter view; a renamed web page is refused; a file over 4 MB is refused on the screen with nothing sent; all under the app's strict CSP) and `web/src/uploads.test.ts`.
- `api/tests/test_ceremony_assets_keeping.py` (#179): edit, bad edits, reorder, Shared by default (per language, cleared, language change, the database's own unique index), retire and restore (still served, gone from the read interface), delete file (not served, not restorable, Super Admin only, grant refused), the schedule-change flag, the read interface called as Spec 4.4 will (by language, several Ceremonies, never uploading/failed/retired/deleted, codes only), access (Inviters, Coordinators, signed-out, an Admin can't delete, cross-Ceremony `404`), logs, no Household in any path. `test_migrations.py` covers `0028`.
- Web: `CeremonyAssets.test.tsx` (edit, language on upload, reorder, Shared by default, retire/restore and the Retired list, Delete file warning and Super Admin only, deleted, flag, Inviter) and two e2e tests in `web/e2e/ceremonies.e2e.ts` (keeping flow with a real delete; the flag after a confirmed change).
- Screenshot routes `assets-retired` and `assets-delete-warning` (the flag is photographed by the e2e test when `SCREENSHOT_DIR` is set), and `assets-admin`, `assets-inviter`, `assets-failed` (`web/e2e/routes.ts`, whose `upload` option picks a file first).

## Known issues

- A *ready* asset is never removed outright: Retire hides it and the Super Admin's Delete file removes the file, leaving a *File deleted* row. Test uploads on a shared environment therefore stay; use staging.
- Reordering sends the ids of the current ready assets; two Admins reordering at once is last-writer-wins.
- An asset uploaded after the Ceremony's last confirmed change but before an earlier one is not flagged; only the latest confirmed change counts.
- An upload is one request, so nothing is left half-done; only rows made before ADR-033 can still be *uploading* or *failed*, and Remove deletes them.
- The API checks the type's signature and the size, not that the whole file is a valid PDF, image or video.
- Writing to the public bucket on AWS goes through the adapter's `put` (covered by #177's provider tests); the whole path through CloudFront and Lambda is first seen on staging.
- Fixed before merge (#179 review): `ready_assets` keyed its answer by the database's UUIDs, so a caller passing Ceremony ids as text got a `KeyError` once any asset was ready. It now answers with the caller's own keys; `test_the_read_interface_takes_ceremony_ids_as_text_or_uuid_and_answers_with_the_same_keys` covers it.
- **Files are limited to 4 MB (ADR-033).** Uploads used to go straight from the browser to the bucket, which the app's Content Security Policy (`connect-src 'self'`) blocks on staging and production. They now go through the API, whose Lambda request limit (6 MB after base64) sets the cap. Over 4 MB: *"That file is over 4 MB…"* on the screen, or `413 file_too_large` from the API. Add videos and albums as External Links. Larger files later: a bucket host in `connect-src` (ADR-033's next step).

## External Links

**What it does.** At most one **Photo Album** and one **Live Stream** link per Ceremony (#180). Staff store and read them; Specs 4.3 and the Itinerary show them to Guests through the read interface. The app **never fetches, previews or checks** an address.

**Data.** `ceremony_external_links` (migration `0026`, expand-only): `ceremony_id`, `kind` (`photo_album` | `live_stream`, a check constraint), `url`, `set_by`, `set_at`; primary key `(ceremony_id, kind)`, so a second link of a kind replaces the first. The database also checks `https://` and at most 2,000 characters.

**Rules.** `external_links.checked_url`: an absolute `https` address with a host, at most 2,000 characters, no whitespace or control characters; any host. Refusal is `422 invalid_link` and never echoes the value.

**Endpoints** (`external_links.py`), all keyed by a Ceremony id:

| Route | Needs |
| :-- | :-- |
| `GET /api/ceremonies/{id}/external-links` → `{links: {photo_album, live_stream}}` (each `{url, set_by, set_at}` or `null`) | `manage_invitations` or `send_to_circle` (`require_any`) |
| `PUT /api/ceremonies/{id}/external-links/{kind}` body `{"url": "https://…"}` | `manage_invitations` |
| `DELETE /api/ceremonies/{id}/external-links/{kind}` (clearing nothing is fine) | `manage_invitations` |

An unknown Ceremony or kind is `404 not_found`. Coordinators and signed-out callers get the fixed `403` / `401` with no data.

**Read interface.** `external_links.links_by_ceremony(conn, ceremony_ids) -> {ceremony id (text): {kind: address}}` for several Ceremonies at once; a Ceremony with no links is absent. It returns the kind codes (`external_links.KINDS`), never display text: Guest-facing labels belong to the screens that show them (Spec 4.2).

**Access.** These endpoints are **wedding-level**: they take a Ceremony id and no Household id, and hold no Guest data, so no cross-Household path exists. (The cross-Household access catalogue arrives with Spec 2; these three routes belong in it as wedding-level.) A test proves no External Link route path takes a household parameter and that the route inventory passes. A link set through one Ceremony's path never changes another's.

**Logging.** Logger `wedding_api.external_links`: Ceremony id, kind, outcome (`set`, `cleared`, `refused code=…`) and the User id. Never an address; a test exercises every endpoint and checks no address and no Known Seed Guest detail is in the logs.

**Web.** `web/src/ExternalLinks.tsx`, mounted on the Ceremony screen under **Assets & links**: an Admin's form (Set, Clear per kind), an Inviter's read-only view with Copy; Coordinators don't see the section. Screenshot routes `external-links-admin` and `external-links-inviter`.

**Seed.** The Muhurtham gets an invented album and stream address (`*.seed-wedding.invalid`, which never resolves), inserted only if absent, so a re-seed overwrites nothing.

**Tests.** `api/tests/test_external_links.py` (HTTP API on real PostgreSQL: set, replace, clear, refusals, 2,000 limit, no outbound request, access, logs, read interface, seed); `test_migrations.py`; `web/src/ExternalLinks.test.tsx`; `web/e2e/external-links.e2e.ts`.

**Known issues.** None.
