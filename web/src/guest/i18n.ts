import { ENGLISH, type CatalogueKey } from "./catalogue";

// The web translation layer, for Guest pages only (staff screens stay English). `useT()` gives
// `t(key, values)`: the string in the page's language if its bundle has a usable one, else the
// bundled English, string by string. Placeholders are filled after the text is chosen.

export const LANGUAGES = ["en", "kn", "ta", "hi"] as const;
export type Language = (typeof LANGUAGES)[number];

/** Each language in its own script, so a Guest finds theirs whatever the page is in. Not translated. */
export const LANGUAGE_NAMES: Record<Language, string> = { en: "English", kn: "ಕನ್ನಡ", ta: "தமிழ்", hi: "हिन्दी" };

export function isLanguage(value: unknown): value is Language {
  return typeof value === "string" && (LANGUAGES as readonly string[]).includes(value);
}

/** The language a page with no Household to go by opens in: `?lang=` in the address, else the first
 * of the browser's languages that is one of ours, else English. */
export function languageFromAddress(search: string = window.location.search, preferred: readonly string[] = navigator.languages ?? []): Language {
  const asked = new URLSearchParams(search).get("lang");
  if (isLanguage(asked)) return asked;
  const known = preferred.map((tag) => tag.toLowerCase().split("-")[0]).find(isLanguage);
  return known ?? "en";
}

export type Values = Record<string, string | number>;
export type Bundle = Partial<Record<string, string>>;

const PLACEHOLDER = /\{([a-z][a-z0-9_]*)\}/g;

function placeholderSet(text: string): string {
  return [...new Set(Array.from(text.matchAll(PLACEHOLDER), (m) => m[1]))].sort().join(",");
}

/** Fill `{name}` placeholders in one pass; a missing value is empty, never an error. */
export function fill(template: string, values: Values = {}): string {
  return template.replace(PLACEHOLDER, (_, name: string) => (name in values ? String(values[name]) : ""));
}

/** The text for a key from a bundle, or the English when the bundle lacks it or broke its placeholders. */
export function choose(bundle: Bundle | undefined, key: CatalogueKey): string {
  const english = ENGLISH[key];
  const translated = bundle?.[key];
  if (translated && placeholderSet(translated) === placeholderSet(english)) return translated;
  return english;
}

// Each language's bundle is fetched once per page load and kept here.
const bundles = new Map<Language, Promise<Bundle>>();

export function loadBundle(language: Language): Promise<Bundle> {
  let pending = bundles.get(language);
  if (!pending) {
    pending = fetch(`/api/translations/${language}`)
      .then((res) => (res.ok ? (res.json() as Promise<Bundle>) : {}))
      .catch(() => ({}));
    bundles.set(language, pending);
  }
  return pending;
}

/** Forget fetched bundles (tests; and after a correction, so the next page load fetches afresh). */
export function clearBundles() {
  bundles.clear();
}

// Dates, times and numbers the way each language writes them, in India's time zone.
const locale = (language: Language) => `${language}-IN`;
const TIME_ZONE = "Asia/Kolkata";

export function formatDate(date: Date, language: Language, options: Intl.DateTimeFormatOptions = {}): string {
  return new Intl.DateTimeFormat(locale(language), { day: "numeric", month: "short", year: "numeric", timeZone: TIME_ZONE, ...options }).format(date);
}

export function formatTime(date: Date, language: Language): string {
  return new Intl.DateTimeFormat(locale(language), { hour: "numeric", minute: "2-digit", timeZone: TIME_ZONE }).format(date);
}

export function formatNumber(value: number, language: Language): string {
  return new Intl.NumberFormat(locale(language)).format(value);
}
