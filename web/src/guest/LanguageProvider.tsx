import { useEffect, useState, type ReactNode } from "react";
import { loadBundle, type Bundle, type Language } from "./i18n";
import { LanguageContext } from "./useT";

/** Gives the page its language; fetches that language's bundle once per page load (English is bundled). */
export function LanguageProvider({ language, children }: { language: Language; children: ReactNode }) {
  const [loaded, setLoaded] = useState<{ language: Language; bundle: Bundle } | null>(null);
  useEffect(() => {
    if (language === "en") return;
    let live = true;
    loadBundle(language).then((bundle) => live && setLoaded({ language, bundle }));
    return () => {
      live = false;
    };
  }, [language]);
  const bundle = loaded?.language === language ? loaded.bundle : undefined;
  return <LanguageContext.Provider value={{ language, bundle }}>{children}</LanguageContext.Provider>;
}
