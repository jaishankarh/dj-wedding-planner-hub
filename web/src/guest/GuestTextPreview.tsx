import { useEffect, useState } from "react";
import { GuestFrame } from "./GuestFrame";
import { formatDate, formatNumber, isLanguage, LANGUAGE_NAMES, LANGUAGES, type Language } from "./i18n";
import { useLanguage, useT } from "./useT";

// A dev-only screen (`/dev/guest-text?lang=kn`) that shows a few catalogue strings through the
// Guest page frame, so the frame, fonts and fallback can be screenshotted before real Guest pages
// exist. Sample values are invented, like the seed wedding.

const SAMPLE = { guest_name: "Meera Fakename", ceremony_english: "Reception", date: new Date(Date.UTC(2027, 1, 14, 12, 30)), count: 1234 };

function Sample() {
  const t = useT();
  const language = useLanguage();
  return (
    <main className="mx-auto max-w-md space-y-4 p-4">
      <h1 className="text-xl font-semibold">{t("guest.preview.title")}</h1>
      <nav aria-label={t("guest.language.label")} className="flex flex-wrap gap-2">
        {LANGUAGES.map((code) => (
          <a
            key={code}
            href={`?lang=${code}`}
            lang={code}
            aria-current={code === language ? "true" : undefined}
            className={`rounded-full border px-3 py-1 text-sm ${code === language ? "border-stone-900 bg-stone-900 text-white" : "border-stone-300 bg-white"}`}
          >
            {LANGUAGE_NAMES[code]}
          </a>
        ))}
      </nav>
      <section className="space-y-2 rounded-lg bg-white p-4 shadow-sm">
        <p className="text-lg">{t("guest.preview.greeting", { guest_name: SAMPLE.guest_name })}</p>
        <p>{t("guest.preview.invited", { ceremony: SAMPLE.ceremony_english, date: formatDate(SAMPLE.date, language) })}</p>
        <p>{t("guest.preview.guests", { count: formatNumber(SAMPLE.count, language) })}</p>
        <div className="flex gap-2 pt-2">
          <button type="button" className="rounded-md bg-emerald-700 px-4 py-2 font-semibold text-white">
            {t("rsvp.attending")}
          </button>
          <button type="button" className="rounded-md border border-stone-300 px-4 py-2">
            {t("rsvp.not_attending")}
          </button>
        </div>
        <button type="button" className="w-full rounded-md bg-stone-900 px-4 py-2 font-semibold text-white">
          {t("rsvp.save")}
        </button>
      </section>
    </main>
  );
}

function languageFromAddress(): Language {
  const asked = new URLSearchParams(window.location.search).get("lang");
  return isLanguage(asked) ? asked : "en";
}

export function GuestTextPreview() {
  const [environment, setEnvironment] = useState<string | null>(null);
  useEffect(() => {
    fetch("/config.json", { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => setEnvironment(typeof body?.environment === "string" ? body.environment : "unknown"))
      .catch(() => setEnvironment("unknown"));
  }, []);
  if (environment === null) return null;
  if (environment !== "dev") return <NotAvailable />;
  return (
    <GuestFrame language={languageFromAddress()}>
      <Sample />
    </GuestFrame>
  );
}

function NotAvailable() {
  const t = useT();
  return <p className="p-4">{t("guest.preview.not_available")}</p>;
}
