# Translations

**What it does:** puts every Guest-facing page and message into the Household's **Preferred Language** (English, Kannada, Tamil or Hindi). One English **Catalogue** holds every fixed Guest-facing string; Guest pages take their words from it through `useT()`, and Guest messages through `render()`. Anything not yet translated shows in English, string by string, so a page never breaks for want of a translation. Staff screens are English only and never use this layer.

Spec 4.2 (#23). Decisions: [ADR-012](../../adr/012-india-data-residency-and-swappable-providers.md) (Google Cloud Translation is the accepted exception, for fixed text only), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (no text or values in logs), [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md) (consent in the Household's Preferred Language). Requirements: REQUIREMENTS § 4 (Languages).

## How it works

### The Catalogue

`api/src/wedding_api/catalogue/en.json` is the English source of every fixed Guest-facing string: labels, help, errors and message templates. It lives in the API package so the API image carries it; the web build imports the same file (`web/src/guest/catalogue.ts`, allowed by `server.fs.allow` in `vite.config.ts`). Translations are never committed; they live in the database.

```json
"rsvp.attending": {
  "en": "Attending",
  "note": "Button under each Ceremony on the Household Link: this Guest will come"
}
```

- **Keys** are dotted lowercase by area: `guest.*` (page chrome), `rsvp.*`, `link.*`, `message.<name>.subject` and `message.<name>.body`.
- **`en`** is the English text. **`note`** says where it appears, so whoever corrects a translation reads it in the right sense.
- **Placeholders** are `{lowercase_name}` in the English (`{guest_name}`, `{ceremony}`, `{date}`). They stand for anything that comes from data and are filled in only after the text is chosen, so names and answers are never translated and never sent to a translator.
- **`legal`** (optional, `true`): Privacy Notice and consent wording (Spec 4.1). Correcting it needs Edit Legal Translations (#167).

**The catalogue lint** (`translations.lint_catalogue`, run by `test_translations.py`) fails the build on a duplicate key, a key that isn't dotted lowercase, missing English or note, an unknown field, a non-boolean `legal`, or a malformed placeholder (any brace outside `{lowercase_name}`).

### Adding Guest-facing text

1. Add the key to `catalogue/en.json` with its English and a context note. Use placeholders for anything from data.
2. On a Guest page, show it with `t("your.key", { name: value })` from `useT()`. TypeScript only accepts catalogue keys.
3. For a message, add `message.<name>.subject` and `.body` and call `render_message(conn, "<name>", language, values)`.

Never write literal English on a Guest page: the lint rule below refuses it.

### The store (API)

`api/src/wedding_api/translations.py` is the one module that reads and writes translations. Its interface:

| Function | What it gives |
| :-- | :-- |
| `text(conn, key, language)` | The Translation Correction, else the current machine text, else the English. |
| `render(conn, key, language, values)` | `text()`, then the placeholders filled in one pass (a value is never filled into; a missing value is empty and logged by name only). |
| `render_message(conn, name, language, values)` | `Message(subject, body)` from `message.<name>.subject` and `.body`. |
| `bundle(conn, language)` | `{key: text}` for every current catalogue key with usable text in that language. English: the whole catalogue. |
| `save_machine(conn, key, language, text, english=None)` | Records machine text and the hash of the English it was made from (used by the catalogue sync). |

**Fallback, per string:** an unknown language (or none), a missing translation, machine text made from older English (its `source_hash` differs from the current English's), or a translation whose placeholders differ from the English all give the English. An unknown key raises `UnknownKey`: it is a programming error.

**Data** (migration `0013`, expand):

- `translation_sources`: one row per key: English, context note, placeholders, `legal`, `origin` (`catalogue`, or an owner kind such as `ceremony`), owner id, `retired_at`. Written by the catalogue sync and by registered staff-written text; retired keys are kept, never deleted.
- `translations`: per key and language (`kn`, `ta`, `hi`; English is never stored here): `machine_text`, `source_hash`, `state` (`machine`, `pending`, `failed`), the correction (`corrected_text`, `corrected_by`, `corrected_at`), `english_changed`.
- `translation_history`: every correction and revert (key, language, action, old and new text, who, when).

### Translatable text: fixed text staff write (#170)

Fixed text that staff write (Ceremony names now; the Privacy Notice's families' names, message templates and Ceremony Update text in Specs 4.1, 4.4, 4.5 and 5.4) is translated **once, when it is saved**, through the same store. Its owner module calls this interface and never the provider:

| Function | What it does |
| :-- | :-- |
| `register(conn, owner_kind, owner_id, field, english, note=None)` | In the owner's own transaction: stores (or updates) the English in `translation_sources` with `origin = owner_kind` and `owner_id`, under the generated key `<owner_kind>.<owner_id>.<field>` (e.g. `ceremony.<id>.name`), and returns the key. The same English again changes nothing. New English flags any correction `english_changed` (the correction keeps being served). A retired one comes back. `owner_kind` and `field` are lowercase words (`catalogue` is refused), `owner_id` a UUID; the note defaults to `OWNER_NOTES[(owner_kind, field)]`. |
| `translate_owner_text(engine, translator, key)` | Right **after** the owner's transaction commits: machine-translates the key into each language whose text is missing, made from older English, or pending (a `failed` one waits for new English or a retry). Never raises for a provider failure: the text stays `pending` and Guests see English. |
| `remove(conn, owner_kind, owner_id)` | Retires every piece of that owner's text: off the edit screen, but `text()` still finds it, so the previous Release keeps working. |
| `translate_owner_texts(engine, translator)` | Every pending piece of owner text; `wedding-ops translate-catalogue` runs it after the catalogue sync, so a save made while Google was down is filled by the next deploy (or by **Translate again** on the edit screen). |

Owner text is read **only** through `text(conn, key, language)` / `render()`, from link-scoped responses in the Household's Preferred Language. It is never in the public bundle (which serves catalogue keys only). Logs carry `owner_kind`, `owner_id`, `language` and `outcome` (`translated`, `pending`, `failed`) only (event `owner text translated`).

**Adding your own staff-written text (a later spec):**

1. Add a note for it to `OWNER_NOTES` (`(owner_kind, field)`: where Guests see it) and the owner kind to `ORIGINS` (so the edit screen's **Show** filter accepts it; add a label in `web/src/Translations.tsx`).
2. In the write that saves the text, call `register(...)` in the same transaction.
3. After the transaction commits, call `translate_owner_text(engine, request.app.state.providers.translation, key)` inside a `try` so nothing can fail the save (see `ceremonies_router`).
4. When the owner is removed, call `remove(...)`.
5. Guest-facing reads use `text(conn, key, language_for_household(...))`.
6. If rows of that owner may already exist, add an expand migration that inserts their `translation_sources` rows (as `0021_ceremony_name_sources` does), so the next sync translates them.

**The Invitation Message wording** ([invitation-dispatch](invitation-dispatch.md#wording-and-versions-invitation_wordingpy-219-migration-0059-expand)) uses it too, and `/translations?q=<key>` opens the screen on one string.

**Ceremony names** are wired this way: `ceremonies.add` and a rename in `ceremonies.edit` call `register_name`; the routes translate after the commit; `ceremonies.name_in(conn, id, language)` reads one, and `ceremonies.for_guest(conn, id, language)` (#190) renders the whole Ceremony for a Guest with it, plus the Catalogue strings `ceremony.date_tba` and `ceremony.venue_tba` for what isn't fixed yet ([ceremonies](ceremonies.md#ceremonies-for-guests-190)); the seed registers the seed Ceremonies (and `session-start.sh`'s sync translates them); migration `0021` registered Ceremonies made before this. Venues and cities are names of places and never translated.

### The catalogue sync

`wedding-ops translate-catalogue` (`translations.sync_catalogue(engine, translator)`) brings the store in line with the Catalogue, once per string and language, never per Guest:

- **New** keys and keys whose **English changed** are machine-translated into `kn`, `ta` and `hi`, in batches of at most 128 texts per language; **unchanged** ones are skipped, so a second run calls the provider zero times.
- Keys **gone** from the catalogue are marked `retired_at` but kept, with their translations, so the previous Release (which still has them in its catalogue) finds its text after a deploy or roll back. A key that comes back is un-retired without being translated again.
- A **Translation Correction** is never touched; if its English changed, it is flagged `english_changed` for a second look, and the machine text underneath it is updated.
- **States:** `machine` (served while its `source_hash` matches the current English); `pending` (the provider failed, was unreachable, or answered with the wrong number of texts: the next sync retries it, and so can a staff member); `failed` (the result lost or changed a placeholder: rejected, the string stays English until corrected, retried or its English changes). A provider failure never fails the command, so it never stops a deploy.
- It holds an advisory lock while it compares sources, so two syncs can't race. It reports counts only (`keys`, `translated`, `unchanged`, `pending`, `failed`, `retired`, `unretired`, `flagged`, then for staff-written text `owner_texts`, `owner_translated`, `owner_pending`, `owner_failed`), and logs the same plus languages and the error's type, never text.

It runs: as the Deploy Plan's `translate-catalogue` step after the database step and before `switch-api` (not on a production roll back; [deploys](deploys.md#reset-and-seed-migrate-ensure-super-admin-translate-catalogue)); and in every dev session from `scripts/dev/session-start.sh`, with the fake translator, so the preview and the bundles show `[ಕ] …` text.

### The translator

Only this module calls the `Translator` provider ([providers](providers.md#interfaces)); an import guard test fails the build if any other module calls `.translate(` or imports a translator class. It sends **only fixed text**: catalogue strings and registered staff-written text. Guest names, Contacts, answers, Staff Notes and Health Notes go into placeholders after translation and never reach it. In dev and tests it is `FakeTranslator` (`[ಕ] Attending`); in staging and production Google Cloud Translation v3 ([providers](providers.md#google-cloud-translation-adapter-staging-and-production)), set up by hand once ([getting-started](../getting-started.md#google-cloud-translation)).

### The translation edit screen

`/translations` (`web/src/Translations.tsx`), a staff screen in English at 390 px, linked from the home screen. Anyone with **Edit Translations** sees every string (this Release's catalogue plus registered staff-written text that isn't retired) with its context note, placeholders, English and its Kannada, Tamil and Hindi text, filters by language, state and **Show** (all text, Guest page text, Ceremony names, Invitation Message: the `origin` filter; `/translations?origin=ceremony` opens on it), Ceremony names tagged **Ceremony name**, and searches the English, the key and the translations. Opening a string shows all four languages; the person corrects one and saves, puts a correction back to the machine text, retries a pending or failed one, and sees **Earlier wordings**. Legal strings are read-only without Edit Legal Translations. The Super Admin also sees **Who holds Edit Translations by default** ([people-and-permissions](people-and-permissions.md#edit-translations-and-edit-legal-translations-spec-42-167)). The screen shows the Indian-script text in the same self-hosted Noto faces as Guest pages (`web/src/guest/fonts.ts`).

**Per-language states** (computed, not stored): `corrected` (a Translation Correction), `english_changed` (a correction whose English changed since), `pending`, `failed`, `machine` (current machine text), `missing` (nothing usable: Guests see English).

| Method and path | Access | Notes |
| :-- | :-- | :-- |
| `GET /api/staff/translations?language=&state=&q=&origin=&page=&per_page=` | `edit_translations` | `{strings, total, page, per_page, can_edit_legal}`. Each string: `key`, `english`, `note`, `legal`, `origin` (`catalogue`, `ceremony` or `invitation_message`), `owner_id` (the owner's id; null for catalogue text), `placeholders`, `languages.{kn,ta,hi}` = `text` (served, or null), `state`, `machine_text`, `corrected_by` (name), `corrected_at`, `hash`. `language` limits the state filter and search to it. `422` for an unknown language, state or origin, `page < 1` or `per_page` outside 1–200. |
| `PUT /api/staff/translations/{key}/{language}` | `edit_translations` (+ `edit_legal_translations` for a legal key) | `{"text": ...}`: the correction, trimmed, written with its history row in one transaction; clears `english_changed`. `422 {"error": "placeholders_mismatch", "expected": [...]}` (a placeholder dropped, added, misspelt or a stray brace), `422 empty`, `404` unknown key or language (`en` included). Returns the string. |
| `POST …/{key}/{language}/revert` | as above | Back to the machine text; history `reverted`. `409 not_corrected` without a correction. |
| `POST …/{key}/{language}/retry` | as above | Machine-translates now with the configured translator (pending or failed only, else `409 not_pending`). |
| `GET /api/staff/translations/{key}/history` | `edit_translations` | `{key, changes}`: `language`, `action` (`corrected`, `reverted`), `old`, `new`, `by` (name), `at`, newest first. |

`content_hash(conn, key, language)` is the SHA-256 of the text Guests are served (the `hash` in each row). It doesn't version consent wording: a consent's version follows the English wording only (Spec 4.1), so correcting a translation asks nobody to agree again ([privacy-and-consent.md](privacy-and-consent.md)). Logs carry the key, language, action and person id, never the text; validation errors never echo it.

### The bundle endpoint

`GET /api/translations/{language}` (`en`, `kn`, `ta`, `hi`; anything else `404 {"error": "unknown_language"}`) returns `{key: text}` for every catalogue key that has usable text; missing keys are omitted so the page falls back to English. It is in the route policy's `PUBLIC` list: it serves only catalogue text, which holds no Household, Guest or Ceremony data by construction (a test checks that no seed name appears). It answers with an `ETag` and `304` to a matching `If-None-Match`. Like every `/api` response it carries `Cache-Control: no-store` (Spec 0.2, #152; the middleware replaces any other value), so a browser or proxy never keeps it between visits; the earlier five-minute public cache was dropped when that rule landed.

### Guest pages (web)

Guest pages live in `web/src/guest/` and sit in `<GuestFrame language>`, never in the staff chrome:

- `GuestFrame.tsx`: the language context, `<html lang>` (put back to `en` when the page goes), and the Noto Sans Kannada, Tamil and Devanagari faces (`@fontsource/*`, weights 400 and 600, script subsets only), bundled by Vite and served from the app's own origin, so no third-party font host is needed (Content Security Policy). Each face's `unicode-range` covers only its script; Latin text uses the system font (`.guest-text` in `index.css`).
- `LanguageProvider.tsx`: fetches the page language's bundle once per page load (`loadBundle`, cached per language; `clearBundles()` forgets them). English is bundled at build, so pages render before the bundle arrives and stay English if it fails.
- `useT.ts`: `useT()` gives `t(key, values)` (the bundle's text if its placeholders match the English, else the English; placeholders filled after) and `useLanguage()`.
- `i18n.ts`: `LANGUAGES`, `LANGUAGE_NAMES` (each language in its own script: English, ಕನ್ನಡ, தமிழ், हिन्दी), `fill`, `choose`, and `formatDate`, `formatTime`, `formatNumber` with `Intl` and the `en-IN`, `kn-IN`, `ta-IN`, `hi-IN` locales in India's time zone.
- `GuestTextPreview.tsx`: the dev-only **Guest text preview** at `/dev/guest-text?lang=kn` shows a few catalogue strings through the frame, for screenshots; outside dev it says the page is not available.

**Build checks:**

- `web/eslint-rules/no-literal-guest-text.js` (rule `wedding/no-literal-guest-text`, on `src/guest/**/*.tsx`): no literal words in JSX text, string or template expressions, or the readable attributes (`alt`, `title`, `placeholder`, `aria-label`, `aria-description`, `aria-placeholder`, `label`). Whitespace and punctuation are fine.
- Its test file also checks that every `t("key")` under `src/guest/` names a catalogue key (TypeScript checks the same through `CatalogueKey`).

## Permissions and access

`GET /api/translations/{language}` is public and serves no personal data. Logs from this module carry keys, languages, placeholder names and counts only, never text or values (ADR-021).

## Tests

- `api/tests/test_translation_sync.py`: the fake's marks and call log; the sync (first run, idempotent second run with zero provider calls, changed English, new and retired keys kept and brought back, batches of 128, a provider failure left pending and retried, a lost placeholder rejected, a short answer, logs without text); `wedding-ops translate-catalogue` and the ops function; the **privacy guard** (after a seed and a sync, the fake's call log holds no seed staff or Guest name, email, phone or address); and the **import guard** (only this module calls the provider).
- `api/tests/test_translator_contract.py` and `test_google_translator.py`: see [providers](providers.md#tests).
- `api/tests/test_translations.py`: catalogue lint, the bundle (empty before translation, English, unknown language, machine text, older English, lost placeholders, retired keys, ETag and cache, no seed names, no sign-in needed), `text()`, `render()` and `render_message()` fallback and filling, and that logs carry no text or values.
- `api/tests/test_translation_edit.py`: the Permissions and their rule, access refusals, the list and its filters and paging, corrections (served at once in the bundle and `render()`, placeholder and empty refusals, survives a sync, flagged when the English changes, flag cleared on saving again), revert and history, retry, legal strings and the content hash, and logs without text.
- `api/tests/test_translatable_text.py` (#170): a Ceremony added or renamed is translated once (same name or a Kind change: zero provider calls), a correction survives a rename flagged `english_changed`, a provider failure never fails the save and leaves the name pending in English, retry and the next sync fill it, the seed Ceremonies are translated, owner text never in the bundle, the edit screen's origin filter and `owner_id`, `remove()`, `register()` refusals, the privacy guard after seeding and renaming, and logs without the name. `test_migrations.py` covers migration `0017`.
- `web/src/Translations.test.tsx` and `web/e2e/translations.e2e.ts`: the screen (list, filters including **Show**, the Ceremony name tag, a correction, the placeholder error, revert, retry, history, legal read-only, the Super Admin's default Roles, no permission). Screenshot routes `translations`, `translations-string`, `translations-placeholder-error`, `translations-super-admin`, `translations-ceremony-names`.
- `web/src/guest/i18n.test.tsx`: `useT` in each case (English without a fetch, a bundle, a failed fetch, lost placeholders, missing values, one fetch per page load, `<html lang>`), `fill`, and the date, time and number helpers.
- `web/src/guest/GuestTextPreview.test.tsx`: the preview in a language, the language links, and not outside dev.
- `web/eslint-rules/no-literal-guest-text.test.js`: the lint rule and the catalogue-key check.
- `web/e2e/guest-text.e2e.ts`: the preview in a browser, `<html lang>`, and fonts loaded from the app's own origin. Screenshot routes `guest-text`, `guest-text-kn`, `guest-text-ta`, `guest-text-hi`.

## Known issues

- Google Cloud Translation has no India location; it runs at `global`. ADR-012 accepts this for fixed text only, which is all this module sends.
