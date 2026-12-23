# Card QR

**What it does:** every printed wedding card carries the same **Card QR**, with its address printed underneath (`thedjwedding.com/card`). Scanning it will let a Guest who can't find their Household Link prove they are a Contact with a One-Time Code and reach their Household's pages. When a Guest gets stuck, the **Help Number** tells them who to call.

Spec 5.1 (issue #28). Decisions: [ADR-010](../../adr/010-card-qr-with-one-time-code.md) (one QR for every card, codes by email only), [ADR-011](../../adr/011-channel-agnostic-dispatch-email-first.md), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md).

Built so far: the Help Number (#273) and the Card QR artwork (#280). Still to come: the `/card` page and the code (#275), phone numbers and choosing among Households (#277), languages (#278).

## Help Number (#273)

The name and phone number of the person a Guest calls when they can't get into their link or the Card QR. One for the whole wedding (the page can't know the visitor's Side without revealing it).

**Data** (migration `0022`, expand):

- `help_number`: one row (`id = 1`, inserted empty by the migration so every environment has it): `name` (1 to 80 characters), `phone` (E.164, checked by the database), `updated_at`, `updated_by`. Both set or both null (a check constraint).
- `settings_history` gains `old_text` and `new_text`: changes are recorded as `help_number_name` and `help_number_phone`, one row per value that changed, in the same transaction. `GET /api/settings/history` (Super Admin) shows them with the labels *Help Number name* and *Help Number phone*.

**Module** `api/src/wedding_api/help_number.py`:

- `help_number(conn)` → `{"name", "phone"}` or `None`. The one read: the "link not found" page, the Card QR page and the Auto-Reply (Spec 5.3) all use it.
- `change(conn, name, phone, by)`: both given sets, both `None` clears. The name's spaces are collapsed; the phone goes through Spec 2.1's `normalise_phone` (`098450 12345` → `+919845012345`). Refusals (`HelpNumberError`): `name_and_phone_needed`, `invalid_name`, `invalid_phone`, never echoing the value.
- `help_number_step`: the seed step. Fills a blank with the invented `SEED_HELP_NUMBER` (*Seema Helpwell*, `+919000000999`, in `seed_data.py`), so dev, CI and staging show one; a change made in the app survives a re-seed. Production never seeds, so it starts empty.

**Endpoints**

| Method and path | Who | Answer |
| :-- | :-- | :-- |
| `GET /api/help-number` | anyone (`PUBLIC` in the route policy) | `{name, phone}` or `{}`; `429 {"error": "rate_limited"}` past `HELP_NUMBER_READS_PER_MINUTE` (default 30) per client address |
| `GET /api/settings/help-number` | `manage_setup` | the same, for the Setup screen |
| `PUT /api/settings/help-number` | `manage_setup` | `{name, phone}` sets, `{name: null, phone: null}` clears; `422 {"error": …}` as above; 401 signed out, the fixed 403 without the Permission |

The public read is counted by `ReportLimiter` (the client error reports' limiter, `client_errors.py`) under its own purpose, `help-number`: one row per read in `client_error_hits`, holding only an HMAC of the purpose and the client address. The Playwright stack raises the limit to 1000.

**Screens**

- **Setup → Help Number** (`web/src/HelpNumberSetup.tsx`, `/help-number`, registered in `setupSectionList.ts`): name and phone, **Save** and **Clear**. English only (staff). `web/src/helpNumber.ts` has the type and `phoneText` (`+919845012345` → `+91 98450 12345`).
- **"Link not found"** (`web/src/guest/LinkPage.tsx` and `HelpLine.tsx`): the broken-link answer now sits in `GuestFrame` and goes through the translation layer (catalogue keys `link.checking`, `link.not_found.title`, `link.not_found.body`, `help_number.line`). `HelpLine` reads `GET /api/help-number` (a plain call: no link token, no session) and shows *Can't get in? Call {name} on {phone}.* with the phone as a `tel:` link, wherever the translation puts `{phone}`; with none set the line is left out. The page's language is `?lang=` in the address, else the browser's first language that is one of ours, else English (`languageFromAddress` in `guest/i18n.ts`) until Spec 4.2's picker (#168) reaches link pages.

**Logs:** `help number changed` with the count and the acting User's id; never the name or the phone. The seed Help Number is part of the suite-wide "no seed person in any log line" check (`api/tests/conftest.py`).

## Card QR artwork (#280)

**Setup → Card QR** (`web/src/card/CardQrSetup.tsx`, `/card-qr`, Manage Setup only; the menu item is hidden from everyone else and a stale link shows the no-permission message). There is no API: the artwork is drawn in the browser.

- **Address:** this app's own origin plus `/card` (`cardAddress`); printed without the scheme (`printedAddress`, e.g. `thedjwedding.com/card`). In production that is the production origin. Any other environment (from `/config.json`) shows a **TEST** mark: never print a staging code.
- **Drawing** (`web/src/card/cardQr.ts`): `qrcode-generator` pinned to `2.0.4` (exact, in `web/package.json`), byte mode, error correction level **M**, version chosen automatically. `qrSvg` writes one white square plus one path of 1×1 dark modules, with a **4-module quiet zone** included in the artwork. `drawPng` paints the same modules onto a 1200 px canvas with whole-pixel edges. No third-party QR service sees the address.
- **Downloads:** **Download SVG** (`card-qr.svg`) and **Download PNG** (`card-qr.png`, 1200 × 1200), saved through a `blob:` link; the page shows the code inline as SVG markup, which the Content Security Policy allows (no script, no style).

## Tests

- `api/tests/test_help_number.py`: no Help Number on a fresh migrate; the seed's readable by anyone; a Manage Setup holder (`admin-2`) sets it and the phone is stored E.164; clearing; settings history with old and new; invalid phone refused without echo; name and phone go together; Inviter, Coordinator and an Admin without the Permission get the fixed 403; signed out 401; the public read's rate limit; the name and phone never in a log line.
- `api/tests/test_migrations.py`: `0022` is an expand that upgrades from `0021` with history kept, and the database refuses a name without a phone or a non-E.164 phone.
- `web/src/HelpNumber.test.tsx`: the Setup section, save, clear, the invalid-phone message, no permission; `phoneText`; the link-not-found line, no line when none is set, Kannada from `?lang=kn`.
- `web/src/card/cardQr.test.ts`: the generated SVG is rasterised and decoded with `jsqr` (dev dependency, `1.4.0`) back to exactly the configured `/card` address (production and staging origins); the quiet zone; level M.
- `web/src/card/CardQrSetup.test.tsx`: the Setup section, the address, image, both buttons and the proof note, the TEST mark outside production, no permission.
- Playwright: `web/e2e/help-number.e2e.ts` (the line in English and Kannada, changing it in Setup and a Guest seeing it next) and `web/e2e/card-qr.e2e.ts` (the PNG download is a 1200 px PNG, the SVG download, an Inviter refused).
- Screenshots: `help-number`, `card-qr`, `link-broken`, `link-broken-kn` in `web/e2e/routes.ts`.

## Known issues

- The link-not-found page can't know the Household's Preferred Language (the link didn't resolve), so it follows `?lang=` or the browser until Spec 4.2's language picker reaches link pages (#168).
