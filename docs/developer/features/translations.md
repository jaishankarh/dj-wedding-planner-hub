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

**Data** (migration `0010`, expand):

- `translation_sources`: one row per key: English, context note, placeholders, `legal`, `origin` (`catalogue`, or an owner kind such as `ceremony`), owner id, `retired_at`. Written by the catalogue sync and by registered staff-written text; retired keys are kept, never deleted.
- `translations`: per key and language (`kn`, `ta`, `hi`; English is never stored here): `machine_text`, `source_hash`, `state` (`machine`, `pending`, `failed`), the correction (`corrected_text`, `corrected_by`, `corrected_at`), `english_changed`.
- `translation_history`: every correction and revert (key, language, action, old and new text, who, when).

### The bundle endpoint

`GET /api/translations/{language}` (`en`, `kn`, `ta`, `hi`; anything else `404 {"error": "unknown_language"}`) returns `{key: text}` for every catalogue key that has usable text; missing keys are omitted so the page falls back to English. It is in the route policy's `PUBLIC` list: it serves only catalogue text, which holds no Household, Guest or Ceremony data by construction (a test checks that no seed name appears). It answers with an `ETag` and `Cache-Control: public, max-age=300`, and `304` to a matching `If-None-Match`.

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

- `api/tests/test_translations.py`: catalogue lint, the bundle (empty before translation, English, unknown language, machine text, older English, lost placeholders, retired keys, ETag and cache, no seed names, no sign-in needed), `text()`, `render()` and `render_message()` fallback and filling, and that logs carry no text or values.
- `web/src/guest/i18n.test.tsx`: `useT` in each case (English without a fetch, a bundle, a failed fetch, lost placeholders, missing values, one fetch per page load, `<html lang>`), `fill`, and the date, time and number helpers.
- `web/src/guest/GuestTextPreview.test.tsx`: the preview in a language, the language links, and not outside dev.
- `web/eslint-rules/no-literal-guest-text.test.js`: the lint rule and the catalogue-key check.
- `web/e2e/guest-text.e2e.ts`: the preview in a browser, `<html lang>`, and fonts loaded from the app's own origin. Screenshot routes `guest-text`, `guest-text-kn`, `guest-text-ta`, `guest-text-hi`.

## Known issues

None yet.
