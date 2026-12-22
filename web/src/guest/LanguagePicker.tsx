import { LANGUAGE_NAMES, LANGUAGES, type Language } from "./i18n";
import { useLanguage, useT } from "./useT";

/** The language switcher at the top of every link page: each language in its own script. Picking one
 * changes the page (and `?lang=`) only; saving it as the Household's Preferred Language is #168. */
export function LanguagePicker({ onPick }: { onPick: (language: Language) => void }) {
  const t = useT();
  const current = useLanguage();
  return (
    <nav aria-label={t("guest.language.label")} className="flex flex-wrap gap-2">
      {LANGUAGES.map((code) => (
        <button
          key={code}
          type="button"
          lang={code}
          aria-pressed={code === current}
          onClick={() => onPick(code)}
          className={`inline-flex min-h-11 items-center rounded-full border px-4 text-sm ${code === current ? "border-stone-900 bg-stone-900 text-white" : "border-stone-300 bg-white text-stone-800"}`}
        >
          {LANGUAGE_NAMES[code]}
        </button>
      ))}
    </nav>
  );
}
