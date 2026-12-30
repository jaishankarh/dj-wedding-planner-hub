# Providers: object storage, email, sealed data, translation, the scheduler, place search, Bill Reading and Headcount estimates

**What it does:** lets domain code store files, send email and seal sensitive bytes without importing any provider SDK ([ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md)). Each kind of provider has a small interface, a fake for dev sessions and tests, and an AWS adapter for staging and production (S3, SES and KMS in Mumbai, [ADR-013](../../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md)). A provider registry picks the implementation per kind from settings and refuses unsafe mixes at startup. Spec 0.1 (#5), ticket #61; sealed data and the storage purpose: Spec 0.2 (#6), ticket #158 (KMS in staging and production). Direct uploads, stat, first bytes and public addresses: Spec 3.2 (#19), ticket #177. Private upload prefixes, server-side writes and five-minute private links: Spec 7.1 (#46), ticket #238. The scheduler: Spec 4.5 (#26), ticket #185. The Bill Reader (Bedrock India profile, no fallback): Spec 7.2 (#47), ticket #256, described on its own page, [bill-reading.md](bill-reading.md).

## How it works

Code lives in `api/src/wedding_api/providers/`:

| File | Holds |
| :-- | :-- |
| `__init__.py` | The interfaces `ObjectStorage`, `EmailSender`, `SealedData`, `Translator`, `Scheduler` and `PlaceSearch` (with `PlaceSuggestion`, `PlaceDetails`, `PlacePin`), `SentEmail`, `UploadForm`, `ObjectInfo`, the buckets (`private`, `public`), `PUBLIC_ASSET_PREFIXES`, `UPLOAD_FORM_SECONDS`, the Email Streams (`invites`, `rsvp`, `codes`, `updates`), the purposes (`id_proofs`, `health_notes`) and the errors `ProviderError`, `ObjectNotFound`, `SealRefused`, `PlaceNotFound`, `PlaceSearchUnavailable` |
| `sealed_format.py` | The sealed bytes format both sealed data providers share (AES-256-GCM, wrapped data key) |
| `fake.py` | `FakeStorage`, `FakeEmailSender`, `FakeSealedData`, `FakeTranslator`, `FakeInbound`, `FakeScheduler` and `FakePlaceSearch`, plus `FakeGmailSender`, `FakeGoogleOAuth` and `FakeRefreshTokenStore` for the Gmail flow: everything on local disk |
| `fake_places.py` | The fake place search's fixed list of places (below) |
| `google_places.py` | `GooglePlaceSearch` (Places API (New)), `NotSetUpPlaceSearch`, `build_google_place_search`: plain HTTPS with an injected client, no SDK |
| `place_log.py` | `LoggingPlaceSearch`: the one log line per call, wrapped round either implementation by the registry |
| `aws.py` | `S3Storage`, `SesEmailSender` (SES v2 API), `KmsSealedData` and `EventBridgeScheduler` and `SsmRefreshTokenStore` (the Gmail refresh token, one SecureString), always `ap-south-1`. The only module (besides `settings.py`, for SSM) that may import `boto3` |
| `registry.py` | `KINDS`, `Providers`, `build_providers(settings)`, `ProviderConfigError`. `Providers.email` is the Wedding domain's sender; `Providers.gmail_email` is the Gmail account's sender (the `fake-gmail` fake in dev; the Gmail adapter in staging and production once the OAuth client is set up, else `None`); `Providers.gmail_oauth` and `Providers.gmail_tokens` are Connect Gmail's OAuth client and refresh-token store; `check_gmail_settings` refuses a half-configured Gmail at startup |
| `gmail.py` | The Gmail account's adapter (#188): `GmailSender` (`users.messages.send` over plain HTTPS from a refreshed access token; `invalid_grant` is `GrantRefused`) and `GoogleOAuth` (authorization-code flow with PKCE, scope `gmail.send` only). No Google SDK; endpoints and HTTP client injectable for the contract tests against a stub server |
| `bedrock_headcount.py`, `headcount_prompt.py`, `headcount_log.py` | The Headcount estimator's Bedrock adapter, fixed prompt and parser, and log line ([headcounts.md](headcounts.md)) |
| `bedrock.py`, `bill_files.py`, `bill_reading_prompt.py`, `bill_reader_log.py` | The Bill Reader's Bedrock adapter, its file caps, fixed prompt and parser, and log line ([bill-reading.md](bill-reading.md)) |

`api/src/wedding_api/dev_routes.py` holds the dev-only routes for the fakes.

### Interfaces

Domain code receives the providers from `app.state.providers` (a `Providers` with `.storage`, `.email`, `.gmail_email`, `.sealed_data`, `.translation`, `.scheduler`, `.place_search`, `.bill_reader` and `.headcount_estimator`) and uses only these methods. **Email is the exception: no domain code touches `.email` or `.gmail_email`.** Everything the app emails goes through the Sending Account module's `submit` ([sending-account.md](sending-account.md)), which picks the sender for the chosen account; a test fails if any module outside `providers/`, `app.py`, `dev_routes.py` and `sending_account.py` imports an `EmailSender` or calls one.

- **Object storage** (`ObjectStorage`), for the `private` and the `public` bucket:
  - `put(bucket, key, data, content_type=..., purpose=None)`: with `purpose="id_proofs"` (private bucket only) the file is encrypted with the ID Proofs KMS key (**storage purpose**, below); any other purpose, or `id_proofs` in the public bucket, raises `ProviderError` and stores nothing. Without a purpose the bucket's own encryption applies, also when the same key was stored for a purpose before.
  - `get(bucket, key) -> bytes`; raises `ObjectNotFound` when missing
  - `delete(bucket, key)`; deleting a missing file is not an error
  - `link(bucket, key, expires_in=900) -> str`: a URL that serves the file for `expires_in` seconds; for a private upload key (below) at most 5 minutes (`PRIVATE_LINK_SECONDS`), whatever is asked (`link_seconds`)
  - `upload_form(bucket, key, content_type, content_disposition, max_size, min_size=1) -> UploadForm(url, fields, expires_at)`: a **direct upload** form. The browser POSTs `fields` in order, then the file last as `file`, to `url`, straight to the bucket. **No browser upload uses it** (ADR-033: every browser upload goes through the API, at most 4 MB, `uploads.py`; Ceremony Assets and Spec 7.1's private uploads use `put`); it stays in the code for a possible future larger-file route (ADR-033, option 1). The form works for 5 minutes (`UPLOAD_FORM_SECONDS`) and only for exactly that key, content type and disposition and a file of `min_size`…`max_size` bytes; anything else is refused (`403`, or `400` for size on the fake) and stores nothing.
  - `stat(bucket, key) -> ObjectInfo(size, content_type)`; raises `ObjectNotFound` when missing
  - `first_bytes(bucket, key, count) -> bytes`: at most the first `count` bytes (`b""` for an empty file), for content checks without downloading a whole video; `ObjectNotFound` when missing
  - `public_address(bucket, key) -> str`: the **permanent public address** of a public asset: the app's origin (`APP_ORIGIN`) plus the key, served by CloudFront's `/ceremony-assets/*` behaviour ([infrastructure](infrastructure.md)). No expiry, no signature; the same key always gives the same address.
  - `upload_form` and `public_address` accept only the **public asset paths**: the `public` bucket and a key under `PUBLIC_ASSET_PREFIXES` (`ceremony-assets/`). The rest of the public bucket (the web app itself: `index.html`, `assets/…`) raises `ProviderError`.
  - **Private upload keys** (Spec 7.1, #238): in the `private` bucket a key `<prefix><32 lower-case hex>/<ascii-safe name>` under `PRIVATE_UPLOAD_PREFIXES` (`invoices/` for Expense invoice files, `bills/` for Submitted Bills). A browser never gets an upload form for them: `upload_form` stays for public asset paths only, because the app's CSP blocks direct uploads to S3 on staging and production ([ADR-033](../../adr/033-ceremony-assets-upload-through-the-api.md)). The API writes them with `put` through `private_uploads.store_private_upload` (below). `public_address` is always refused for the private bucket. `check_private_upload_key(key)` is the one check for such a key.
  - `private_upload_key(prefix, file_name) -> str` (a function, not a provider method) makes a new private upload key: a 128-bit random id (`secrets.token_hex(16)`) and the name with everything but letters, digits, `.`, `_` and `-` turned into `-` (leading `.`, `-` and `_` dropped, so the name starts with a letter or digit, as `check_private_upload_key` requires; at most 100 characters, `file` if nothing is left). Keep the original name in the database (cost holders only), never in the key's meaning.
  - `private_uploads.py` (a module, not a provider method) is the server-side write path for those keys: `await store_private_upload(storage, prefix, upload_file) -> StoredUpload(key, size, content_type)` reads at most `uploads.MAX_UPLOAD_BYTES` (4 MB; `UploadTooLarge` before anything is stored), allows only PDF, JPEG and PNG whose first bytes match (`PrivateUploadRefused`: `type_not_allowed`, `content_mismatch`, `empty_file`), makes the key with `private_upload_key` and `put`s it to the private bucket. `read_link(storage, key)` gives a signed link of at most 5 minutes for an invoice or bill key and refuses any other (`ProviderError`). The module logs nothing; callers log ids only, never a key or file name. A route calls `declared_too_large(request)` first and answers `too_large_response()` (`413 file_too_large`) like the other uploads.
  - An unknown bucket, or a key that is empty, absolute or contains `.`/`..` segments, raises `ProviderError`.
- **Email sender** (`EmailSender`):
  - `send(stream, to, subject, text, html=None) -> SentEmail(provider, provider_message_id)`
  - `stream` is one of the four Email Streams; the message goes from `<stream>@<EMAIL_FROM_DOMAIN>`, matching the SES addresses in the architecture diagram. Any other stream raises `ProviderError` and sends nothing.
  - A failed send on a real sender (SES, later Gmail) is logged as `email send failed` (Email Stream and error type only) by `FailureLoggingEmailSender`, which the registry wraps around it, and raised again; this line feeds the failed-email Error Alarm ([logging and alarms](logging-and-alarms.md#error-alarms)).
  - Store `provider` (`fake`, `fake-gmail` or `ses`) and `provider_message_id` with whatever records the send, so history survives a provider change (the Sending Account's Email record does).
  - **Two senders, one interface.** The Wedding domain's sender is SES (staging, production) or `FakeEmailSender` (`provider = "fake"`, `<stream>@<domain>`). The Gmail account's sender is the same fake built as `provider = "fake-gmail"` with one `From` address for every Stream (`wedding.dev@gmail.invalid`), writing into the same outbox so the Dev Outbox shows which account sent each message. Outside dev there is no Gmail sender yet (`Providers.gmail_email` is `None`); the Gmail API adapter is a later ticket of Spec 4.5. Staging's allow-list guard wraps whichever senders exist ([staging-safety.md](staging-safety.md)).
- **Sealed data** (`SealedData`), see below:
  - `seal(purpose, context, plaintext) -> bytes`
  - `open(purpose, context, sealed) -> bytes`; raises `SealRefused` (a `ProviderError`) for another purpose or context, tampered bytes or bytes never sealed.

- **Scheduler** (`Scheduler`, Spec 4.5), called **only by the Hot Periods module** (`hot_periods.py`):
  - `put(name, starts_at, ends_at, payload)`: create the schedule `name`, or update it if it exists. It runs `rate(5 minutes)` in `Asia/Kolkata` between the two timezone-aware instants and delivers `payload` to the API function. `name` is 1–64 letters, digits, `-`, `_` or `.`; a naive time or an end before the start raises `ProviderError`.
  - `delete(name)`: deleting a missing schedule is not an error.
  - A refusal or an unreachable service raises `ProviderError` naming only the AWS error code, never the request. The caller records *not in place* ([hot-periods.md](hot-periods.md)).

### Sealed data

For the few things that must be encrypted with their own key beyond the database's own encryption: Health Notes (Spec 2.4) and anything about an ID Proof kept outside its file (Spec 9.1). The keys and who may use them: [security baseline → Keys](security-baseline.md#keys).

- **Purposes:** `id_proofs` and `health_notes`, each with its own key. Anything else raises `ProviderError`.
- **Context:** a small `dict[str, str]` naming what the bytes belong to, e.g. `{"record": "<health note id>"}`. Opening needs the very same dict. Names can't be empty, `purpose` or start with `aws:`; values must be strings. Never put personal data in it: KMS logs the context to CloudTrail.
- **Format** (`sealed_format.py`): `b"WS1"`, the wrapped data key's length (2 bytes) and the wrapped data key, a 12-byte nonce, then AES-256-GCM ciphertext and tag. Each seal uses a fresh 256-bit data key, so sealing the same bytes twice gives different results. The binding `{"purpose": <purpose>, **context}` is the KMS encryption context and, as canonical JSON, the GCM associated data. Store the sealed bytes in a `bytea` column.
- **AWS (`KmsSealedData`):** `GenerateDataKey` with the purpose's key and the binding as encryption context; `open` calls `Decrypt` with the same context and the purpose's key id. KMS refusals (`InvalidCiphertextException`, `IncorrectKeyException`) become `SealRefused`; any other KMS error is a `ProviderError` naming only its code.
- **Fake (`FakeSealedData`):** the same format, with a local random key per purpose (`sealed-keys/<purpose>` under `FAKE_PROVIDER_DIR`) wrapping each data key, bound to the same context; it refuses exactly what KMS refuses.

### Storage purpose

`put(..., purpose="id_proofs")` in the private bucket:

- **S3:** `ServerSideEncryption=aws:kms` with `ID_PROOFS_KEY_ARN`, `{"purpose": "id_proofs"}` as the extra encryption context (the key policy requires it) and no bucket key, so each object is its own audited KMS call. Reading it back is an ordinary `get`: S3 decrypts with the stored context.
- **Fake:** stores the file as usual and records the purpose next to it (`<key>.~purpose`); `FakeStorage.purpose(bucket, key)` returns it (or `None`) so tests can check.
- **Translator** (`Translator`, Spec 4.2), called **only by the translation store** (`translations.py`; an import guard test enforces it) and only with fixed text, never Guest data:
  - `translate(texts, target_language) -> list[str]`: up to `MAX_TRANSLATION_BATCH` (128) short English texts into `kn`, `ta` or `hi`, one result per text, in order, every `{placeholder}` kept as it was.
  - More than 128 texts, an unknown target (English included), an unreachable service or a rate limit raises `ProviderError`. The store then leaves the strings pending (shown in English) and retries them; a result that lost a placeholder is rejected by the store, not the provider ([translations.md](translations.md#the-catalogue-sync)).

- **Headcount estimator** (`HeadcountEstimator`, Spec 6c.1): `suggest(aggregates, allow_fallback) -> HeadcountSuggestion | HeadcountUnavailable`. Fake: deterministic. Real: `BedrockHeadcountEstimator`, India profile first, a global profile only when allowed. Details: [headcounts.md](headcounts.md#ai-suggestion-adr-018).
- **Bill Reader** (`BillReader`, Spec 7.2): `read(files) -> BillReading` for one bill's files as `(content_type, bytes)`; raises `BillUnreadable` (files outside the caps, or an answer that isn't a reading) or `BillReaderUnavailable` (can't be reached; never tries elsewhere). Fake: fixed answers for the seed bills by SHA-256, `make_unavailable()`. Real: `BedrockBillReader`, the India inference profile in `ap-south-1` only. Details: [bill-reading.md](bill-reading.md).

### Fakes (dev and tests)

Everything lives under `FAKE_PROVIDER_DIR` (default `/tmp/wedding-fakes`):

```
storage/<bucket>/<key>      stored files (plus a .~content-type file each, and .~purpose when put for one)
outbox/<seq>-<id>.json      one file per email "sent"
link-secret                 signs time-limited links, made on first use
sealed-keys/<purpose>       the fake sealed data's key per purpose, made on first use
translator/calls.jsonl      one line per translate() call: the language and the texts sent
inbound/<hash>.eml          one email "received" (with <hash>.json: its provider message id and verdicts)
scheduler/schedules.json    the schedules the fake scheduler holds, by name
bill-reader/calls.jsonl     one line per Bill Reader read(): each file's type and SHA-256, the pages
bill-reader/unavailable     present while the fake Bill Reader is "down" (make_unavailable())
```

- **Translator:** `FakeTranslator` prefixes each text with the target script's first letter in brackets (`[ಕ] Attending`, `[த] …`, `[ह] …`) and leaves placeholders alone, so dev screenshots show which strings went through the layer without calling Google. `calls()` reads the call log; the privacy guard test checks that no seed person appears in it.

- **Inbound mail** (`InboundMail`, Spec 5.3 #287): `FakeInbound.receive(raw, verdicts=None, message_id=None)` stores a raw email as if the wedding domain had received it (verdicts default to `pass`) and returns its provider message id; `fetch(id)` returns the `ReceivedEmail` the Triage module files. `POST /api/dev/inbound` and the **Receive an email** form on `/api/dev/outbox` call both ([triage-inbox](triage-inbox.md)). Outside dev, `INBOUND_PROVIDER=aws` builds `SesInbound` (reads what SES's receipt rule stored; only the ops function has the bucket). Staging wraps it in `AllowListInbound`.

- **Scheduler:** `FakeScheduler` keeps each schedule (`expression`, `timezone`, `starts_at`, `ends_at`, `payload`) in `scheduler/schedules.json`; `schedules()` reads them. Set `failing = True` on `app.state.providers.scheduler` to make every call raise `ProviderError`, to try the *not in place* paths in tests or a dev session.
- **Storage links** look like `/api/dev/files/<bucket>/<key>?expires=<unix time>&signature=<hmac>`. The route serves the file until `expires`, then answers `403`; a changed signature or key also gets `403`, a deleted file `404`.
- **Direct uploads** post to `/api/dev/uploads/<bucket>`. The form's fields are `key`, `Content-Type`, `Content-Disposition`, `x-fake-expires`, `x-fake-size-range` and `x-fake-signature` (an HMAC over all of them with `link-secret`), so a changed key, type or disposition, or an expired form, answers `403`, and a file outside the size range `400`; a good upload answers `204`, like S3.
- **Public addresses** look like `<APP_ORIGIN>/api/dev/public/<key>` (just `/api/dev/public/<key>` when `APP_ORIGIN` isn't set, as in most dev sessions). The route serves public asset paths only (anything else `404`) with the headers CloudFront adds to them: `X-Robots-Tag: noindex`, `Content-Security-Policy: sandbox`, `X-Content-Type-Options: nosniff`.
- **Outbox:** `GET /api/dev/outbox` is a phone-sized page listing every message, newest first. `GET /api/dev/outbox.json` returns `{"messages": [...]}` for tests and scripts; each message has `provider`, `provider_message_id`, `sent_at`, `stream`, `from`, `to`, `subject`, `text`, `html`. In tests, `app.state.providers.email.messages()` reads the same list.
- The `/api/dev/...` routes are mounted only when `APP_ENV=dev`; in staging and production they don't exist (`404`). They are in the route policy's `PUBLIC` list. The upload route parses forms with `python-multipart`, a dev dependency only (the Lambda image never mounts the route).

### AWS adapters (staging and production)

- `S3Storage` maps `private` and `public` to `PRIVATE_BUCKET` and `PUBLIC_BUCKET`; links are S3 presigned `GET` URLs.
- `S3Storage` writes files put for a purpose with that purpose's KMS key (storage purpose, above).
- `KmsSealedData` uses `ID_PROOFS_KEY_ARN` and `HEALTH_NOTES_KEY_ARN` (sealed data, above).
- Direct upload forms are S3 **presigned POSTs** with the conditions `Content-Type`, `Content-Disposition` and `content-length-range` (the key is fixed by boto3), posted to the bucket's **regional** endpoint `https://<bucket>.s3.ap-south-1.amazonaws.com/`: a new bucket's global name can answer with a redirect, which a browser's cross-origin POST won't follow, (`upload_endpoint` stack output). The app's Content Security Policy (`connect-src 'self'`) does not allow that host, which is why browser uploads go through the API instead (ADR-033); re-adding the path means adding it as a named entry in `security/headers.json` ([widening process](security-baseline.md#widening-the-policy-for-one-screen)). The public bucket allows `POST` from the app's own origin only (CORS, [infrastructure](infrastructure.md)).
- `stat` is `HeadObject`; `first_bytes` is a ranged `GetObject` (skipped for an empty object, where S3 refuses a range).
- Public addresses are `APP_ORIGIN` plus the URL-quoted key; `public_address` raises `ProviderError` if `APP_ORIGIN` is missing (staging and production refuse to start without it anyway).
- `SesEmailSender` calls SES v2 `SendEmail` from `<stream>@<EMAIL_FROM_DOMAIN>`, tagging each message `stream=<stream>`. The domain must be a verified SES identity (infrastructure, #64).
- Credentials come from the Lambda's role; nothing is configured in code.

### EventBridge Scheduler adapter (staging and production)

`EventBridgeScheduler(client, group, target_arn, role_arn)` (`SCHEDULER_PROVIDER=aws`, the default outside dev) makes one schedule per call to `put`: name `hot-period-<id>` in the stack's schedule group (`SCHEDULE_GROUP`), `ScheduleExpression=rate(5 minutes)`, `ScheduleExpressionTimezone=Asia/Kolkata`, `StartDate` and `EndDate` as given, `FlexibleTimeWindow` `OFF`, `ActionAfterCompletion=DELETE`, and a target of the API function (`WARM_PING_TARGET_ARN`) through the scheduler role (`SCHEDULER_ROLE_ARN`) with the payload as `Input` and no retries (the next ping is five minutes away). A `ConflictException` on create becomes an update. `delete` treats `ResourceNotFoundException` as done. The API's IAM allows this only for `hot-period-*` schedules in that group ([hot-periods.md](hot-periods.md#infrastructure)).

### Google Cloud Translation adapter (staging and production)

`providers/google.py`, `GoogleTranslator(project_id, http, token)`, chosen by `TRANSLATION_PROVIDER=google` (the default outside dev):

- Calls Cloud Translation **v3 `translateText`** at `https://translation.googleapis.com/v3/projects/<project>/locations/global:translateText`, the **NMT model** (`…/locations/global/models/general/nmt`), source `en`, mime type `text/html`. Google offers no India location for this API; ADR-012 accepts it for fixed text only.
- Each text is HTML-escaped and each `{placeholder}` wrapped in `<span translate="no">…</span>`; the answer's spans are unwrapped and its HTML entities decoded (`&#39;` → `'`). Only the texts are sent: no ids, nothing else.
- `429` becomes `ProviderError("… rate limit …")`; any other status, an unexpected answer, a network failure or a token failure becomes a `ProviderError` that names the status only, never the body, the key or the account.
- The HTTP client (`UrllibHttp`, standard library, 20 s timeout) and the token source are injected; `build_google_translator(project_id, key_json)` makes the real ones. The key is the service account's JSON key; its shape (`type: service_account`, `client_email`, `private_key`, `token_uri`) is checked at start-up, the access token (scope `cloud-translation`) made with `google-auth` on first use and refreshed when it expires.
- While `GOOGLE_PROJECT_ID` is the stack's placeholder `unset`, the registry builds `NotSetUpTranslator`, which fails every call, so the API starts and Guests see English until the Google Cloud setup is done ([getting-started](../getting-started.md#google-cloud-translation)).

### Place search (`place_search`, Spec 6.1, #301)

`PlaceSearch` answers the **place picker** (staff screens and link pages, built on it by Spec 6.1's later tickets). Domain code calls only:

- `suggest(text, session, near_city=None) -> list[PlaceSuggestion(place_ref, name, secondary, city)]`: at most 5 places for what is typed so far, those in `near_city` first; blank text gives `[]`. `city` is filled when the provider knows it before `details` (the fake does, Google doesn't).
- `details(place_ref, session) -> PlaceDetails(name, address, city, lat, lng, google_place_id)`: the picked suggestion; it ends the session.
- `refresh(google_place_id) -> PlacePin(lat, lng)`: the pin again, outside a session (the 25-day pin refresh job, #311).
- `session` is one search's token: 8 to 36 letters, digits, `-` or `_` (anything else is a `ProviderError`). The caller makes it per picker use; it is never a Guest or Household identity.
- Errors: `PlaceNotFound` (unknown ref; Google no longer has the place) and `PlaceSearchUnavailable`, whose `error` is `place_search_unavailable` and whose `code` is `not_set_up` (the key is still the placeholder), `quota` (HTTP 429 or `RESOURCE_EXHAUSTED`), `unreachable`, `refused` (any other status, in `status`) or `bad_answer`. Neither message holds the search text, a result, an answer's words or the key.

**The fake** answers by the start of **any word** of a place's name, in any case (`maa`, `central`, `Chennai Cen`), from `fake_places.py`: real public stations, airports and bus stands, and invented hotels and venues, of every seed city.

| City | Places |
| :-- | :-- |
| Chennai | Chennai International Airport (MAA), Chennai Central, Chennai Egmore, Marina Bay Residency (hotel) |
| Puducherry | Puducherry Railway Station, Puducherry New Bus Stand, Promenade Heritage Hotel, Ocean Breeze Convention Hall (venue) |
| Bengaluru | Kempegowda International Airport Bengaluru (BLR), KSR Bengaluru City Junction, Yesvantpur Junction, Bengaluru Cantonment Railway Station, Gulmohar Grand Hotel, Lalbagh View Banquet Hall (venue) |
| Mysuru, Hyderabad, Mumbai, Delhi, Pune, Kochi, Coimbatore | the airport and main station of each |

A fake place's `place_ref` and `google_place_id` are the same stable id `fake:<slug>` (`fake:maa`, `fake:chennai-central`). Pins are approximate. For tests: `providers.place_search.fail_refresh("fake:maa")` makes `refresh` of that place raise `PlaceNotFound` (also from another fake over the same `FAKE_PROVIDER_DIR`), `restore_refresh("fake:maa")` undoes it (no argument: all of them).

**The Google adapter** (`GooglePlaceSearch(key, http)`, chosen by `PLACE_SEARCH_PROVIDER=google`, the default outside dev) calls Places API (New):

- `suggest`: `POST https://places.googleapis.com/v1/places:autocomplete` with `input`, `sessionToken`, `includedRegionCodes: ["in"]`, `regionCode: "in"`, `languageCode: "en"`, and the field mask `suggestions.placePrediction.placeId,…structuredFormat`. Text is cut to 200 characters. `near_city` only reorders (suggestions whose secondary text names it first); it is not sent.
- `details`: `GET /v1/places/{id}?sessionToken=…&languageCode=en`, mask `id,displayName,formattedAddress,location,addressComponents`. The city is the `locality` component, else `administrative_area_level_3`, else `_2`. An id that isn't letters, digits, `-` or `_` is `PlaceNotFound` without a call.
- `refresh`: the same `GET` with mask `id,location` only, and no session.
- The key goes in the `X-Goog-Api-Key` header, never in a URL. `404` is `PlaceNotFound` (details and refresh); `429` or `RESOURCE_EXHAUSTED` is `quota`; any other status is `refused` with the status; a network failure is `unreachable`.
- The HTTP client (`Http.request(method, url, headers, body)`; `UrllibHttp`, standard library, 15 s) is injected; tests use `StubPlaces` in `api/tests/place_search_harness.py`.
- While `GOOGLE_MAPS_KEY` is the stack's placeholder `unset`, the registry builds `NotSetUpPlaceSearch`: the API starts and every call raises `PlaceSearchUnavailable("not_set_up")` ([getting-started](../getting-started.md#google-maps-platform-place-search)).

**Logging.** The registry wraps both implementations in `LoggingPlaceSearch`: one `place search` line per call with `kind` (`suggest`, `details`, `refresh`), `outcome` (`ok`, `not_found`, `unavailable`), `count` (suggestions returned) and, when unavailable, `result` (the code) and `status`. Never the search text, a ref or ID, an address, a pin or the key (ADR-021); tests prove a seed search text and a known seed Guest's name never appear in a line.

### Registry and settings

Each kind is chosen by a setting (environment variable, or SSM parameter under `/wedding/<APP_ENV>/` in staging and production):

| Setting | Values | Default |
| :-- | :-- | :-- |
| `STORAGE_PROVIDER` | `fake`, `aws` | `fake` in dev, `aws` elsewhere |
| `EMAIL_PROVIDER` | `fake`, `aws` | `fake` in dev, `aws` elsewhere |
| `SEALED_DATA_PROVIDER` | `fake`, `aws` | `fake` in dev, `aws` elsewhere |
| `PRIVATE_BUCKET`, `PUBLIC_BUCKET` | S3 bucket names | required when `STORAGE_PROVIDER=aws` |
| `ID_PROOFS_KEY_ARN` | the ID Proofs KMS key; the stack writes `/wedding/<env>/id-proofs-key-arn` | required when `STORAGE_PROVIDER=aws` or `SEALED_DATA_PROVIDER=aws` |
| `HEALTH_NOTES_KEY_ARN` | the Health Notes KMS key; the stack writes `/wedding/<env>/health-notes-key-arn` | required when `SEALED_DATA_PROVIDER=aws` |
| `EMAIL_FROM_DOMAIN` | e.g. the wedding domain | required when `EMAIL_PROVIDER=aws`; `dev.invalid` for the fake |
| `TRANSLATION_PROVIDER` | `fake`, `google` | `fake` in dev, `google` elsewhere |
| `GOOGLE_PROJECT_ID` | the Google Cloud project id, or `unset` | required when `TRANSLATION_PROVIDER=google`; the stack writes `unset` |
| `GOOGLE_TRANSLATION_KEY` | the service account's JSON key (SecureString) | required once `GOOGLE_PROJECT_ID` is a real project |
| `INBOUND_PROVIDER` | `fake`, `aws` | `fake` in dev, `aws` elsewhere |
| `SCHEDULER_PROVIDER` | `fake`, `aws` | `fake` in dev, `aws` elsewhere |
| `SCHEDULE_GROUP` | the stack's EventBridge Scheduler group; the stack writes `/wedding/<env>/schedule-group` | required when `SCHEDULER_PROVIDER=aws` |
| `SCHEDULER_ROLE_ARN` | the role Scheduler assumes to invoke the API; the stack writes `scheduler-role-arn` | required when `SCHEDULER_PROVIDER=aws` |
| `WARM_PING_TARGET_ARN` | the API function's ARN; the stack writes `warm-ping-target-arn` | required when `SCHEDULER_PROVIDER=aws` |
| `PLACE_SEARCH_PROVIDER` | `fake`, `google` | `fake` in dev, `google` elsewhere |
| `GOOGLE_MAPS_KEY` | the Google Maps Platform API key (SecureString), or `unset` | required when `PLACE_SEARCH_PROVIDER=google`; the stack writes `unset` at `/wedding/<env>/google-maps-key` (API path only) |
| `BILL_READER_PROVIDER` | `fake`, `bedrock` | `fake` in dev, `bedrock` elsewhere |
| `BILL_READER_PROFILE_ID` | Bedrock's India inference profile id (`in.anthropic.…`), or `unset` | required when `BILL_READER_PROVIDER=bedrock`; the stack writes `unset` |
| `HEADCOUNT_ESTIMATOR_PROVIDER` | `fake`, `bedrock` | `fake` in dev, `bedrock` elsewhere |
| `HEADCOUNT_MODEL_ID`, `HEADCOUNT_PROFILE_ID` | the Claude model id and its India profile (`in.<model id>`), or `unset` | optional: unset means only the baseline |
| `HEADCOUNT_FALLBACK_PROFILE_ID` | a `global.anthropic.…` profile, or `unset` | optional; also the IAM switch for the fallback |
| `FAKE_PROVIDER_DIR` | a directory | `/tmp/wedding-fakes` |

`create_app` calls `build_providers(settings)` before anything else, so a bad mix stops the API at cold start with `ProviderConfigError` naming every problem:

- any kind set to `fake` in staging or production;
- any kind set to anything but `fake` in dev (cloud sessions hold no cloud credentials);
- a Bill Reader profile id that isn't Bedrock's India inference profile (`apac.`, `global.`, a bare model id …; ADR-025);
- an unknown value, or a choice missing its settings (`GOOGLE_PROJECT_ID`; `GOOGLE_MAPS_KEY`; `GOOGLE_TRANSLATION_KEY` once the project id is real; a key that isn't a service account key is refused without echoing it).

The Headcount estimator is the exception to refusing to start: a wrong or missing id only makes it unavailable ([headcounts.md](headcounts.md#ai-suggestion-adr-018)).

`build_translator(settings)` builds the translation kind alone, checked the same way: the ops function's `translate-catalogue` uses it.

### Adding a kind

Kinds arrive with the slices that need them (translation: Spec 4.2; place search: Spec 6.1; Bill Reading: Spec 7.2, and the Headcount estimator: Spec 6c.1, which followed these steps). For each:

1. Add the interface (a `Protocol`) and any errors to `providers/__init__.py`, in domain terms, never the SDK's.
2. Write the fake in `fake.py`: deterministic, local, no network. If people need to see what it did, add a dev-only route in `dev_routes.py`.
3. Write the real adapter in its own module (e.g. `providers/bedrock.py`, `providers/google.py`), taking the SDK client in its constructor plus a `build_...` function that creates the client. Add the module to `ALLOWED` in `api/tests/test_provider_imports.py`. Bedrock must use the India profile; only Headcount aggregates may fall back outside India (ADR-018, 025).
4. Add a `Kind` to `KINDS` in `registry.py` (with `needs` for required settings), a field to `Providers`, and the kind's name to `PROVIDER_KINDS` in `settings.py`. A choice name other than `fake`/`aws` (e.g. `google`) is fine: dev refuses anything but `fake`, staging and production refuse `fake`.
5. Write one contract suite (`api/tests/test_<kind>_contract.py`) run against both, through the `provider_harness` fixture; extend `api/tests/providers_harness.py`. Third-party services without a moto equivalent get a stubbed client in the harness (the translator's `translator` fixture and `translator_harness.StubGoogle` are the example).
7. Outside dev a new kind's settings are needed at start-up: give staging and production a stack-written placeholder (as `GOOGLE_PROJECT_ID=unset` and `GOOGLE_MAPS_KEY=unset`) so a merge doesn't stop the API before the human setup is done.
6. Update this page, the architecture page if the picture changes, and the CHANGELOG.

## Permissions and access checks

None yet: the providers are internal. Endpoints that hand out storage links or upload forms must check access first (one access check, ADR-024); links to the private bucket should be short-lived. Never log recipients, subjects or bodies (ADR-021). Storage log lines (`wedding_api.storage`) carry the bucket, the operation and the outcome only: never a key, a file name or an upload form field.

## Tests

- `api/tests/test_storage_contract.py`: put/get, missing file, delete (twice), separate buckets, a link serving the file, bad buckets and keys; the storage purpose (a file put for `id_proofs` is stored with the ID Proofs key, none without a purpose, other purposes and the public bucket refused); direct uploads (a matching upload stored with its type; another key, the app shell's key, another type, an empty or oversized file, or a form older than 5 minutes refused and nothing stored), `stat`, `first_bytes`, permanent public addresses, both refused outside the public asset paths, and no key, file name or form field in a log line; private files (#238: keys and links in `test_storage_contract.py`: no upload form for the private bucket, links at most 5 minutes whatever is asked, `public_address` refused, no key or file name logged, `private_upload_key` shapes); each against the fake and S3 (with a KMS key) under moto.
- `api/tests/test_private_uploads.py`: `store_private_upload` and `read_link` against the fake and S3 under moto: an invoice stored privately under an unguessable key with a safe name, the allow-list and content check, an over-cap file refused with nothing stored (and one exactly at the cap stored), unknown prefixes refused, signed links of at most 5 minutes and only for invoice and bill keys, no key or file name in a log line.
- `api/tests/test_sealed_data_contract.py`: round-trip for both purposes, sealed bytes never contain the plaintext and differ each time, wrong purpose or context refused, tampered and foreign bytes refused, unknown purpose and bad context names refused; against the fake and KMS under moto (`sealed_data` fixture).
- `api/tests/s3_post_policy.py`: moto stores any POST without checking its policy, so the moto harness checks each upload the way S3 does first (SigV4 signature over the policy, expiration, every condition, no field outside the policy).
- `api/tests/test_email_contract.py`: each stream delivers with the right sender, `provider` and distinct `provider_message_id`, unknown stream refused and nothing sent; against the fake and SES under moto.
- `api/tests/test_sending_account.py` and `api/tests/test_staging_email_guard.py`: the Sending Account through the HTTP API with both fake senders, and the guard against both ([sending-account.md](sending-account.md)).
- `api/tests/test_fake_providers.py`: fake files on disk, expired and tampered links refused, deleted file `404`, outbox readable in tests and on the dev page; the upload route storing a matching upload and refusing a tampered signature; public files served with CloudFront's asset headers and only on asset paths; `APP_ORIGIN` in the fake's public addresses.
- `api/tests/test_provider_startup.py`: through `create_app`: fakes refused in staging and production (also when set in SSM), AWS refused in dev, unknown choice and missing AWS settings refused, defaults per environment, dev routes absent outside dev.
- `api/tests/test_provider_imports.py`: no module outside `providers/aws.py`, `providers/bedrock.py`, `providers/google.py` and `settings.py` imports `boto3`, `google` or another provider SDK.
- `api/tests/test_translator_contract.py` (fixture `translator`: the fake through the registry, and the Google adapter against `StubGoogle`): results in order, placeholders kept, a full batch of 128, more refused, unknown target refused, empty input.
- `api/tests/test_google_translator.py`: request shape (URL, model, mime type, spans, bearer token), only the texts sent, escaping and entity decoding, `429` and other statuses, unexpected answers, token and network failures, nothing logged, the key's shape checked without echoing it.
- `api/tests/test_provider_startup.py` also: `google` refused in dev, `fake` refused in staging and production, missing project or key refused, `google` by default, settings from SSM, and the `unset` placeholder starting the API with every translation failing.
- `api/tests/test_place_search_contract.py` (fixture `place_search`: the fake through the registry, and the Google adapter against `StubPlaces`): the seed cities' places found by the start of a word in any case, the Puducherry venue, hotel and bus stand, nothing for unknown or blank text, `near_city` first, details with name, address, city and pin, stable Google place IDs, refresh matching details, unknown places `PlaceNotFound`, bad session tokens refused.
- `api/tests/test_fake_place_search.py`: stable `fake:` ids, `fail_refresh` and `restore_refresh` (also across instances), every seed city covered, and no search text, result or seed Guest in a log line.
- `api/tests/test_google_places.py`: request shape (URL, key header, field masks, session token, India bias), the city rule, `404`, quota (`429` and `RESOURCE_EXHAUSTED`), other statuses saying the status only, network failure, unexpected answers, the placeholder key failing every call, and nothing logged.
- `test_provider_startup.py` also: `place_search=fake` refused in staging and production, `google` refused in dev, the missing key refused, `google` by default, the key from SSM and the `unset` placeholder starting the API with every search `not_set_up`. `infra/modules/parameters/tests/` pins the stack's `google-maps-key` placeholder.
- `api/tests/test_bedrock_headcount_estimator.py`: the Headcount estimator ([headcounts.md](headcounts.md#tests)).
- `api/tests/test_bill_reader_contract.py` and `api/tests/test_bedrock_bill_reader.py`: the Bill Reader ([bill-reading.md](bill-reading.md#tests)).
- `api/tests/providers_harness.py` and the `provider_harness`, `storage`, `email_sender` and `sealed_data` fixtures in `conftest.py` build each implementation for the contract suites.

## Known issues

- `EMAIL_FROM_DOMAIN` is written by the stack (`/wedding/<env>/email-from-domain`): the wedding domain, else `email.invalid` while `WEDDING_DOMAIN` is unset. The domain is wired (#225): the bootstrap makes the SES identity, so with it set codes can go out (to verified addresses until SES production access is granted: [troubleshooting](../troubleshooting.md#ses-still-in-the-sandbox)). With the placeholder the API starts but SES refuses every send. Before 2026-12-20 the stack wrote nothing without a domain and the API refused to start.
- Link expiry is tested only on the fake; moto doesn't enforce presigned URL expiry.
- moto's KMS doesn't enforce key policies, so the contract tests prove the format and refusals but not who may use a key; the key policy tests in `infra/modules/keys/tests` do that ([security baseline](security-baseline.md#keys)).
- moto doesn't enforce presigned POST policies either; the S3 upload contract tests rely on `api/tests/s3_post_policy.py`, our model of S3's check. A real S3 refusal that model misses would only show on staging.
- Fixed in #177: the public bucket had no permanent (CloudFront) URL helper; `public_address` is it, for public asset paths only.
- No code outside `sending_account.py` may send email: sign-in codes and welcome emails used to call `providers.email.send` directly (moved in #183).
- Inbound email (the receiver half of ADR-012's Email Channel) is not built here.
- The Google adapter is tested only against `StubGoogle`; the first real call happens on staging once the Google Cloud setup is done ([RUNBOOK](../../RUNBOOK.md#guest-pages-stay-in-english)).
