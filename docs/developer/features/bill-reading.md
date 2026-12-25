# Bill Reading: the Bill Reader provider

**What it does:** reads a **Submitted Bill**'s photos or PDF into a **Bill Reading** (the Vendor, invoice number and date, GSTIN, base, extras, tax and total, line items, a suggested Expense Category, which fields are unsure, token counts), which later becomes a draft Expense a person confirms. Claude on Amazon Bedrock's **India geographic inference profile** reads it, with **no fallback outside India** ([ADR-025](../../adr/025-bill-reading-by-ai-inside-india-only.md)), behind a swappable provider ([ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md)). Spec 7.2 (#47), ticket #256.

**Status:** the provider kind only. Nothing calls it yet: submitting bills, the reading job and sweep, the draft Expense and the review screen arrive with #267, #268 and #271. Enabling the model in the AWS account is the human step #258.

## How it works

Code in `api/src/wedding_api/providers/`:

| File | Holds |
| :-- | :-- |
| `__init__.py` | `BillReader` (the interface), `BillReading`, `BillLineItem`, `BillReaderUnavailable`, `BillUnreadable`, the caps (`MAX_BILL_FILES` 10, `MAX_BILL_PAGES` 30, `MAX_BILL_PDFS` 5), `BILL_CONTENT_TYPES`, `EXPENSE_CATEGORIES`, `BILL_FIELDS` |
| `bill_files.py` | `check_bill_files(files) -> pages`: the caps every reader checks before any call |
| `bill_reading_prompt.py` | The fixed prompt (`PROMPT`), the forced tool (`record_bill`) and its JSON schema (`TOOL_SCHEMA`), and `parse_answer`, the strict parser both readers use |
| `bedrock.py` | `BedrockBillReader`, `NotSetUpBillReader`, `check_india_profile`, `build_bedrock_bill_reader` |
| `fake.py` | `FakeBillReader`, `SEED_ANSWERS` (the answers for the seed bills) |
| `bill_reader_log.py` | `LoggedBillReader`: the one log line per reading; the registry wraps every reader in it |

`api/src/wedding_api/seed_bills.py` builds the invented seed bills in code (a one-page hotel folio PDF that prints the Known Seed Guest's name, a cab bill PNG, an unreadable photo PNG), byte for byte the same every time, so their SHA-256s are stable.

### The interface

`providers.bill_reader.read(files)` with `files` a list of `(content_type, bytes)` in page order:

- returns a `BillReading`: `vendor_name`, `invoice_number`, `invoice_date` (a `date`), `gstin`, `base`, `extras`, `tax`, `total` (**paise**, integers), `line_items` (each: `description`, `quantity` (`Decimal`), `rate` and `amount` in paise (a discount line may be negative), and the `dates`, `room_numbers` and `vehicle_numbers` printed on it), `suggested_category` (one of `catering`, `accommodation`, `transport`, `decor`, `venue`, `printing`, `other`, or `None`), `confidence` (`sure` or `unsure` for every field in `BILL_FIELDS`; `unsure_fields()` lists the unsure ones), `input_tokens`, `output_tokens`, `pages`, and `raw` (the answer as the model gave it, to keep on the draft Expense; never log it);
- raises `BillUnreadable(kind)` before any call for: no files (`no_files`), more than 10 files (`too_many_files`), a type other than PDF, JPEG, PNG or WebP (`file_type`; HEIC included), bytes that don't match their type (`file_content`), more than 5 PDFs (`too_many_pdfs`: Bedrock's Converse takes 5 documents per request), a PDF `pypdf` can't open (`broken_pdf`) or more than 30 pages in all (`too_many_pages`; an image is one page);
- raises `BillUnreadable(kind)` after the call when the answer isn't a reading: the model says the files aren't a readable bill (`not_a_bill`), it answered without the tool or was cut off (`no_answer`), or the answer breaks the schema (`malformed_answer`: wrong types, a date not `YYYY-MM-DD`, a negative total, a fraction of a paisa, an unknown category or confidence, text over 500 characters); Bedrock refusing the request as invalid (a photo over its size limit, say) is `refused_as_invalid`. Reading the same files again won't help: the bill goes to entry by hand.
- raises `BillReaderUnavailable(kind)` when the reader can't be reached: `throttled`, `service`, `model`, `access` (model access not enabled, or IAM), `network`, `not_set_up`. A re-read later may work.

A field with no value is always `unsure`, whatever the model said; a field the model left out of its `confidence` is `unsure` too.

### What goes to the model (ADR-025)

Exactly one `Converse` request per read, holding **only the bill's files and the fixed prompt**:

- `modelId`: the India profile id (`BILL_READER_PROFILE_ID`, `in.anthropic.…`);
- one user message: each file as a content block, in order (PDFs as `document` blocks named `bill file 1`, …; photos as `image` blocks of format `jpeg`, `png` or `webp`), then `PROMPT`;
- `inferenceConfig`: `maxTokens` 8192, `temperature` 0;
- `toolConfig`: the one tool `record_bill` (input schema `TOOL_SCHEMA`) and `toolChoice` forcing it, so the answer is the tool's JSON input.

No Vendor list, booking, Guest, Household or Health Note data is ever sent: matching a bill to rooms and cabs happens in the app (#271). The prompt asks for values exactly as printed, amounts in rupees (the parser turns them into paise), `unsure` where the print is unclear, and `readable: false` for anything that isn't a bill. A test checks the prompt and schema hold no wedding data. Change them like code: every bill is asked the same thing.

### India only, no fallback

- `check_india_profile` accepts only `in.anthropic.<model>` (or its inference profile ARN in `ap-south-1`). `apac.`, `global.`, `us.`, `eu.`, a bare model id or another vendor's India profile are refused, by the adapter and by the registry at start-up.
- The client is built in `ap-south-1` only (an adapter given a client in any other region refuses), with retries off (`total_max_attempts` 1), a 10 s connect and 120 s read timeout.
- Every failure maps to `BillReaderUnavailable` or `BillUnreadable` after that **one** call. No second region, profile or model is ever tried; the caller (the reading job, #268) decides about the bill: *Ready to record (by hand)*, or a later re-read within the attempt cap.

### The fake

`FakeBillReader` (dev and tests) reads the seed bills to fixed answers (`SEED_ANSWERS`, keyed by SHA-256): the folio as a 2-room, 2-night Accommodation bill with an unsure GSTIN, the cab bill as Transport with vehicle `KA01AB1234` and no invoice number, and the unreadable photo raises `BillUnreadable` (`not_a_bill`). Any other bill reads as an empty reading with every field unsure. With several files, the first seed file decides. `make_unavailable()` (a flag file `bill-reader/unavailable` under `FAKE_PROVIDER_DIR`) makes every later read raise `BillReaderUnavailable` (`throttled`); `make_unavailable(False)` clears it. `calls()` reads `bill-reader/calls.jsonl` (each call's types, hashes and pages; never the bytes). It checks the same caps as Bedrock.

### Settings and registry

| Setting | Values | Default |
| :-- | :-- | :-- |
| `BILL_READER_PROVIDER` | `fake`, `bedrock` | `fake` in dev, `bedrock` elsewhere |
| `BILL_READER_PROFILE_ID` | the India inference profile id, or `unset` | required with `bedrock`; the stack writes `unset` to `/wedding/<env>/bill-reader-profile-id` |

Start-up refuses `bedrock` in dev, `fake` in staging and production, `bedrock` without a profile id, and any profile id that isn't the India one. While the id is the stack's placeholder `unset`, the registry builds `NotSetUpBillReader`: the API starts, and every read raises `BillReaderUnavailable("not_set_up")` without calling anything, so bills wait for entry by hand until #258 is done.

### IAM (OpenTofu)

- **API role** (`infra/modules/app`): `bedrock:InvokeModel` (which also authorizes `Converse`) on `arn:aws:bedrock:ap-south-1:<account>:inference-profile/in.anthropic.*`, and on the Anthropic foundation models in `ap-south-1` and `ap-south-2` **only when** `bedrock:InferenceProfileArn` is an India profile. No model can be called directly, through another profile or in another region; no other Bedrock action is allowed. The ops role gets nothing. When the reading job lands (#268) on another role, it moves these two statements there.
- **Region guard** (`infra/bootstrap/guards.tf`, every role's boundary): the Mumbai lock leaves out `bedrock:InvokeModel`, and `ModelCallsOnlyInIndia` denies it in any region but `ap-south-1` and `ap-south-2`. The India profile runs the model in Mumbai or Hyderabad and that second hop is authorized in Hyderabad, so without this the boundary would refuse it. (The boundaries also let a call through a Claude **global** profile run anywhere, for [Headcount's fallback](headcounts.md#ai-suggestion-adr-018); no role may use one for bills.) This is a bootstrap change: a person applies it from CloudShell (#258).

### Costs

One call per read, two automatic reads at most plus one re-read on request (Spec 7.2), so at most three calls per bill. A one-page photo is roughly 1,500 input and 400 output tokens; a 30-page folio about 30 times the input. At Claude Sonnet-class prices that is a few rupees per bill, as ADR-025 expects. The log line's token counts (below) let a Logs Insights query add up the month.

### Logging

One `bill reading` line per read, from `LoggedBillReader`: `provider` (`fake`, `bedrock`), `outcome` (`read`, `unavailable`, `unreadable`), `error_kind` (the error's `kind`), `files`, `pages`, `input_tokens`, `output_tokens`, `duration_ms`; level `warning` unless read. Never the extracted text, the answer, the prompt, a file name or a file's hash ([logging-and-alarms](logging-and-alarms.md)).

## Permissions and access checks

None here: the provider is internal. The endpoints that submit bills and read their drafts (#267, #268) check Submit Bills and Record Expenses.

## Tests

- `api/tests/test_bill_reader_contract.py` (fixture `bill_reader`: the fake through the registry, and the Bedrock adapter on a real boto3 client answered in-process by `ModelStandIn` in `api/tests/bill_reader_harness.py`): the folio's fields, line items and unsure fields; the cab bill's vehicle number; token counts; the unreadable photo; an unavailable reader after exactly one call; every cap refused with no call; 30 pages in 10 files accepted.
- `api/tests/test_bedrock_bill_reader.py` (botocore `Stubber`): the exact request (only the files and the prompt, the India profile, the forced tool), Mumbai and no retries, non-India profiles and non-Mumbai clients refused, each service error and network failure as `BillReaderUnavailable` after one call, `ValidationException` and malformed answers as `BillUnreadable`, missing confidences unsure, the prompt free of wedding data, and the log line holding no extracted text, name, amount, invoice number, GSTIN, prompt or hash.
- `api/tests/test_provider_startup.py`: the start-up refusals and defaults above, the profile id from SSM, and the `unset` placeholder.
- `infra/modules/app/tests/test_iam_policies.py` (`BillReadingOnlyThroughTheIndiaProfile`), `infra/modules/parameters/tests` (`BillReaderProfileId`) and `infra/bootstrap/tests` (`test_hyderabad_is_reachable_only_for_a_model_call`).

## Known issues

- The adapter is tested only against a stubbed client; the first real call happens on staging once #258 is done. Check then that the India profile's id matches `in.anthropic.…` and that the Hyderabad hop passes the region guard (if Bedrock answers `AccessDeniedException`, Read logs shows `error_kind: access`).
- Bedrock limits images to 3.75 MB and 8,000 px and documents to 4.5 MB per block; larger files come back as `refused_as_invalid` and go to entry by hand. Shrinking photos in the browser before upload belongs to #267.
- PDFs are counted with `pypdf`; one it can't open is `broken_pdf` even if a viewer would show it.
