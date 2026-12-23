import "@fontsource/cormorant-garamond/latin-500.css";
import "@fontsource/cormorant-garamond/latin-600.css";
import { useState, type MouseEvent, type ReactNode } from "react";
import { navigate } from "../router";
import { GuestFrame } from "./GuestFrame";
import { languageFromAddress, type Language } from "./i18n";
import { LanguagePicker } from "./LanguagePicker";
import { useLanguage, useT } from "./useT";

// The frame of the public pages (#378): anyone may open them, so they read nothing about the
// wedding from the API beyond the contact address. Ivory, wine and gold, in a serif.

export function PublicFrame({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(() => languageFromAddress());
  function pick(next: Language) {
    window.history.replaceState(null, "", `${window.location.pathname}?lang=${next}`);
    setLanguage(next);
  }
  return (
    <GuestFrame language={language}>
      <div className="min-h-dvh bg-[#fbf7f0] px-4 py-5 text-stone-800">
        <div className="mx-auto flex max-w-md flex-col gap-5">
          <div className="flex justify-center">
            <LanguagePicker onPick={pick} />
          </div>
          {children}
        </div>
      </div>
    </GuestFrame>
  );
}

/** The gold double rule around a page's content. */
export function Card({ children }: { children: ReactNode }) {
  return (
    <div className="border border-amber-700/40 bg-[#fffdf9] p-1.5 shadow-sm">
      <main className="flex flex-col gap-8 border border-amber-700/30 px-5 py-10">{children}</main>
    </div>
  );
}

export function Ornament() {
  return (
    <svg aria-hidden="true" viewBox="0 0 120 12" className="mx-auto h-3 w-32 text-amber-700">
      <path d="M2 6h44M74 6h44" stroke="currentColor" strokeWidth="0.75" fill="none" />
      <path d="M60 1l5 5-5 5-5-5z" fill="currentColor" />
      <circle cx="50" cy="6" r="1.5" fill="currentColor" />
      <circle cx="70" cy="6" r="1.5" fill="currentColor" />
    </svg>
  );
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="font-formal text-2xl font-semibold text-rose-900">{title}</h2>
      {children}
    </section>
  );
}

/** A link between the public pages, keeping the language picked. */
export function PageLink({ to, children }: { to: string; children: ReactNode }) {
  const href = `${to}?lang=${useLanguage()}`;
  function go(event: MouseEvent) {
    event.preventDefault();
    navigate(href);
    window.scrollTo(0, 0);
  }
  return (
    <a href={href} onClick={go} className="inline-flex min-h-11 items-center px-2 underline underline-offset-4">
      {children}
    </a>
  );
}

export function Footer({ children }: { children: ReactNode }) {
  const t = useT();
  return (
    <footer className="pb-4">
      <nav aria-label={t("public.nav.label")} className="flex justify-center gap-6 text-sm text-rose-900">
        {children}
      </nav>
    </footer>
  );
}

export function Contact({ email }: { email: string | null | undefined }) {
  const t = useT();
  if (email === undefined) return null;
  return (
    <Section title={t("public.contact.title")}>
      {email ? (
        <p>
          {t("public.contact.body")}
          <a href={`mailto:${email}`} className="block py-2 font-semibold break-all text-rose-900 underline underline-offset-4">
            {email}
          </a>
        </p>
      ) : (
        <p>{t("public.contact.none")}</p>
      )}
    </Section>
  );
}
