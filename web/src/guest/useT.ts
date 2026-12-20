import { createContext, useContext } from "react";
import type { CatalogueKey } from "./catalogue";
import { choose, fill, type Bundle, type Language, type Values } from "./i18n";

// The page's language and its bundle, set by <LanguageProvider> (inside <GuestFrame>).
export type LanguageState = { language: Language; bundle: Bundle | undefined };
export const LanguageContext = createContext<LanguageState>({ language: "en", bundle: undefined });

export function useLanguage(): Language {
  return useContext(LanguageContext).language;
}

/** `t(key, values)`: the string in the page's language, else the bundled English; placeholders filled after. */
export function useT(): (key: CatalogueKey, values?: Values) => string {
  const { bundle } = useContext(LanguageContext);
  return (key, values) => fill(choose(bundle, key), values);
}
