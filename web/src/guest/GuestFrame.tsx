import { useEffect, type ReactNode } from "react";
import "@fontsource/noto-sans-kannada/kannada-400.css";
import "@fontsource/noto-sans-kannada/kannada-600.css";
import "@fontsource/noto-sans-tamil/tamil-400.css";
import "@fontsource/noto-sans-tamil/tamil-600.css";
import "@fontsource/noto-sans-devanagari/devanagari-400.css";
import "@fontsource/noto-sans-devanagari/devanagari-600.css";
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
