# Public home and privacy pages

**What it does:** lets anyone who opens the wedding domain without signing in see what it is (#378, part of [#377](https://github.com/jaishankarh/dj-wedding-planner-hub/issues/377): the AWS SES review, and Google's consent screen). Decisions: [ADR-024](../../adr/024-privacy-notice-recorded-consent-and-security-baseline.md), [ADR-017](../../adr/017-tech-deputies-and-operational-access.md) (the family mailbox).

## How it works

- **`/`** (`web/src/HomeScreen.tsx`): asks `GET /api/auth/me`. A `401` shows the public home page (`guest/PublicHome.tsx`); anything else, including no answer (offline), shows the signed-in home as before. Any unknown path does the same.
- **`/privacy`** (`guest/PrivacyPage.tsx`): public, signed in or not.
- Both sit in `guest/PublicFrame.tsx`, inside `GuestFrame`: the language picker (`?lang=`, else the browser's language), and every word from the Catalogue (`public.*`, and `privacy.*` marked **legal**). See [translations.md](translations.md).
- The headings use Cormorant Garamond (`font-formal` in `index.css`), bundled from `@fontsource`, so the Content Security Policy needs no change.
- **Data:** none. The only call that answers with anything is `GET /api/public-contact`.

## Contact address

`GET /api/public-contact` (`public_contact.py`, in the route policy's `PUBLIC` list) answers `{"email": ...}` from the `FAMILY_MAILBOX` setting (SSM `/wedding/<env>/family-mailbox`), or `{}` if it is missing or not one plain address; the pages then say to ask the family member who invited you. Dev answers `family@seed.invalid`. It is never in the repository or the database, and is read once at cold start, so a changed value takes effect at the next deploy.

## Changing the privacy words

The words are `privacy.*` in `api/src/wedding_api/catalogue/en.json`. They must agree with the Privacy Notice (#207) and ADR-024, and never name a consultancy. A change in what the app collects, who handles it or how long it is kept must change this page in the same change. Two promises are kept by people, not code: deletion within 90 days of the last Ceremony ([ADR-016](../../adr/016-manual-wind-down.md)), and stopping emails to an address when asked.

## Tests

- `api/tests/test_public_contact.py`: the route is declared public, answers signed out, and gives nothing for a missing or unusable setting.
- `web/src/guest/PublicPages.test.tsx`: both pages' content, that nothing but the contact address is asked for, the language, and signed in or out at `/`.
- `web/e2e/public-pages.e2e.ts`: under the production CSP at 390 px. Screenshot routes `public-home`, `public-home-kn`, `privacy`, `privacy-kn`.

## Known issues

- The pages need JavaScript, like the rest of the app.
- A signed-out staff member opening the app now sees the public page, with **Staff sign-in** at the foot, instead of going straight to sign-in. Opening a staff screen's address still does.
