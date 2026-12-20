# Providers: object storage and email

**What it does:** lets domain code store files and send email without importing any provider SDK ([ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md)). Each kind of provider has a small interface, a fake for dev sessions and tests, and an AWS adapter for staging and production (S3 and SES in Mumbai, [ADR-013](../../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md)). A provider registry picks the implementation per kind from settings and refuses unsafe mixes at startup. Spec 0.1 (#5), ticket #61.

## How it works

Code lives in `api/src/wedding_api/providers/`:

| File | Holds |
| :-- | :-- |
| `__init__.py` | The interfaces `ObjectStorage` and `EmailSender`, `SentEmail`, the buckets (`private`, `public`), the Email Streams (`invites`, `rsvp`, `codes`, `updates`) and the errors `ProviderError`, `ObjectNotFound` |
| `fake.py` | `FakeStorage` and `FakeEmailSender`: everything on local disk |
| `aws.py` | `S3Storage` and `SesEmailSender` (SES v2 API), always `ap-south-1`. The only module (besides `settings.py`, for SSM) that may import `boto3` |
| `registry.py` | `KINDS`, `Providers`, `build_providers(settings)`, `ProviderConfigError` |

`api/src/wedding_api/dev_routes.py` holds the dev-only routes for the fakes.

### Interfaces

Domain code receives the providers from `app.state.providers` (a `Providers` with `.storage` and `.email`) and uses only these methods:

- **Object storage** (`ObjectStorage`), for the `private` and the `public` bucket:
  - `put(bucket, key, data, content_type=...)`
  - `get(bucket, key) -> bytes`; raises `ObjectNotFound` when missing
  - `delete(bucket, key)`; deleting a missing file is not an error
  - `link(bucket, key, expires_in=900) -> str`: a URL that serves the file for `expires_in` seconds
  - An unknown bucket, or a key that is empty, absolute or contains `.`/`..` segments, raises `ProviderError`.
- **Email sender** (`EmailSender`):
  - `send(stream, to, subject, text, html=None) -> SentEmail(provider, provider_message_id)`
  - `stream` is one of the four Email Streams; the message goes from `<stream>@<EMAIL_FROM_DOMAIN>`, matching the SES addresses in the architecture diagram. Any other stream raises `ProviderError` and sends nothing.
  - Store `provider` (`fake` or `ses`) and `provider_message_id` with whatever records the send, so history survives a provider change.

### Fakes (dev and tests)

Everything lives under `FAKE_PROVIDER_DIR` (default `/tmp/wedding-fakes`):

```
storage/<bucket>/<key>      stored files (plus a .~content-type file each)
outbox/<seq>-<id>.json      one file per email "sent"
link-secret                 signs time-limited links, made on first use
```

- **Storage links** look like `/api/dev/files/<bucket>/<key>?expires=<unix time>&signature=<hmac>`. The route serves the file until `expires`, then answers `403`; a changed signature or key also gets `403`, a deleted file `404`.
- **Outbox:** `GET /api/dev/outbox` is a phone-sized page listing every message, newest first. `GET /api/dev/outbox.json` returns `{"messages": [...]}` for tests and scripts; each message has `provider`, `provider_message_id`, `sent_at`, `stream`, `from`, `to`, `subject`, `text`, `html`. In tests, `app.state.providers.email.messages()` reads the same list.
- The `/api/dev/...` routes are mounted only when `APP_ENV=dev`; in staging and production they don't exist (`404`).

### AWS adapters (staging and production)

- `S3Storage` maps `private` and `public` to `PRIVATE_BUCKET` and `PUBLIC_BUCKET`; links are S3 presigned `GET` URLs.
- `SesEmailSender` calls SES v2 `SendEmail` from `<stream>@<EMAIL_FROM_DOMAIN>`, tagging each message `stream=<stream>`. The domain must be a verified SES identity (infrastructure, #64).
- Credentials come from the Lambda's role; nothing is configured in code.

### Registry and settings

Each kind is chosen by a setting (environment variable, or SSM parameter under `/wedding/<APP_ENV>/` in staging and production):

| Setting | Values | Default |
| :-- | :-- | :-- |
| `STORAGE_PROVIDER` | `fake`, `aws` | `fake` in dev, `aws` elsewhere |
| `EMAIL_PROVIDER` | `fake`, `aws` | `fake` in dev, `aws` elsewhere |
| `PRIVATE_BUCKET`, `PUBLIC_BUCKET` | S3 bucket names | required when `STORAGE_PROVIDER=aws` |
| `EMAIL_FROM_DOMAIN` | e.g. the wedding domain | required when `EMAIL_PROVIDER=aws`; `dev.invalid` for the fake |
| `FAKE_PROVIDER_DIR` | a directory | `/tmp/wedding-fakes` |

`create_app` calls `build_providers(settings)` before anything else, so a bad mix stops the API at cold start with `ProviderConfigError` naming every problem:

- any kind set to `fake` in staging or production;
- any kind set to `aws` in dev (cloud sessions hold no AWS credentials);
- an unknown value, or an `aws` choice missing its settings.

### Adding a kind (Bedrock, Google place search, Google Translation)

Those kinds arrive with the slices that need them. For each:

1. Add the interface (a `Protocol`) and any errors to `providers/__init__.py`, in domain terms, never the SDK's.
2. Write the fake in `fake.py`: deterministic, local, no network. If people need to see what it did, add a dev-only route in `dev_routes.py`.
3. Write the real adapter in its own module (e.g. `providers/bedrock.py`, `providers/google.py`), taking the SDK client in its constructor plus a `build_...` function that creates the client. Add the module to `ALLOWED` in `api/tests/test_provider_imports.py`. Bedrock must use the India profile with no fallback (ADR-018, 025).
4. Add a `Kind` to `KINDS` in `registry.py` (with `needs` for required settings), a field to `Providers`, and the kind's name to `PROVIDER_KINDS` in `settings.py`. A choice name other than `fake`/`aws` (e.g. `google`) is fine: dev refuses anything but `fake`, staging and production refuse `fake`.
5. Write one contract suite (`api/tests/test_<kind>_contract.py`) run against both, through the `provider_harness` fixture; extend `api/tests/providers_harness.py`. Third-party services without a moto equivalent get a stubbed client in the harness.
6. Update this page, the architecture page if the picture changes, and the CHANGELOG.

## Permissions and access checks

None yet: the providers are internal. Endpoints that hand out storage links must check access first (one access check, ADR-024); links to the private bucket should be short-lived. Never log recipients, subjects or bodies (ADR-021).

## Tests

- `api/tests/test_storage_contract.py`: put/get, missing file, delete (twice), separate buckets, a link serving the file, bad buckets and keys; each against the fake and S3 under moto.
- `api/tests/test_email_contract.py`: each stream delivers with the right sender, `provider` and distinct `provider_message_id`, unknown stream refused and nothing sent; against the fake and SES under moto.
- `api/tests/test_fake_providers.py`: fake files on disk, expired and tampered links refused, deleted file `404`, outbox readable in tests and on the dev page.
- `api/tests/test_provider_startup.py`: through `create_app`: fakes refused in staging and production (also when set in SSM), AWS refused in dev, unknown choice and missing AWS settings refused, defaults per environment, dev routes absent outside dev.
- `api/tests/test_provider_imports.py`: no module outside `providers/aws.py` and `settings.py` imports `boto3` or another provider SDK.
- `api/tests/providers_harness.py` and the `provider_harness`, `storage` and `email_sender` fixtures in `conftest.py` build each implementation for the contract suites.

## Known issues

- `EMAIL_FROM_DOMAIN` is written by the stack (`/wedding/<env>/email-from-domain`): the wedding domain, else `email.invalid` while `WEDDING_DOMAIN` is unset. The domain is wired (#225): the bootstrap makes the SES identity, so with it set codes can go out (to verified addresses until SES production access is granted: [troubleshooting](../troubleshooting.md#ses-still-in-the-sandbox)). With the placeholder the API starts but SES refuses every send. Before 2026-12-20 the stack wrote nothing without a domain and the API refused to start.
- Link expiry is tested only on the fake; moto doesn't enforce presigned URL expiry.
- The public bucket has no permanent (CloudFront) URL helper yet; files there are reached by `link` like private ones. Add one when Ceremony Assets need it.
- Inbound email (the receiver half of ADR-012's Email Channel) is not built here.
