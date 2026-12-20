import { useEffect, type ReactNode } from "react";
import "./fonts";
import type { Language } from "./i18n";
import { LanguageProvider } from "./LanguageProvider";

// The frame every Guest page sits in: the language context, <html lang>, and the Indian-script
// fonts, served from the app's own origin (bundled by Vite; no third-party font host, per the CSP).
// Each font face covers only its own script's characters, so the browser picks per character.

export function GuestFrame({ language, children }: { language: Language; children: ReactNode }) {
  useEffect(() => {
    document.documentElement.lang = language;
    return () => {
      document.documentElement.lang = "en";
    };
  }, [language]);
  return (
    <LanguageProvider language={language}>
      <div className="guest-text min-h-screen bg-stone-50 text-stone-900">{children}</div>
    </LanguageProvider>
  );
}
