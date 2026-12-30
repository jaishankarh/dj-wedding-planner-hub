import { useEffect, useState } from "react";
import { linkFetch, linkToken } from "../api";
import { DeleteOurDetails } from "./DeleteOurDetails";
import { GuestFrame } from "./GuestFrame";
import { HelpLine } from "./HelpLine";
import { isLanguage, languageFromAddress, type Language } from "./i18n";
import { LanguagePicker } from "./LanguagePicker";
import { LinkHome } from "./LinkHome";
import type { LinkHomeData, PrivacyNoticeData } from "./linkTypes";
import { PrivacyNotice } from "./PrivacyNotice";
import { useT } from "./useT";

// The page of a Magic Link: `/h#<token>` for a Household Link, `/g#<token>` for a Guest Link (ADR-030;
// Spec 0.2 #155, Spec 4.3 #195). The token is read from the address's fragment, which browsers never
// send to a server, and goes to the API only in the X-Link-Token header. The page is in the language
// picked (`?lang=`), else the Household's Preferred Language; a link that doesn't work has no
// Household to go by, so it follows the browser's. Until this link has accepted the Privacy Notice
// (Spec 4.1, #207) the API refuses its data (409) and the notice is the whole page.

type State = { state: "checking" } | { state: "ok"; home: LinkHomeData } | { state: "notice"; notice: PrivacyNoticeData } | { state: "broken" } | { state: "failed" };

function languageInAddress(): Language | null {
  const asked = new URLSearchParams(window.location.search).get("lang");
  return isLanguage(asked) ? asked : null;
}

export function LinkPage() {
  const [result, setResult] = useState<State>({ state: "checking" });
  const [picked, setPicked] = useState<Language | null>(languageInAddress);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    const show = (next: State) => live && setResult(next);
    const token = linkToken(window.location.hash);
    (async () => {
      if (!token) return show({ state: "broken" });
      try {
        const query = picked ? `?lang=${picked}` : "";
        let response = await linkFetch(`/link/home${query}`, token);
        if (response.ok) return show({ state: "ok", home: (await response.json()) as LinkHomeData });
        if (response.status === 409) {
          response = await linkFetch(`/link/privacy-notice${query}`, token);
          if (response.ok) return show({ state: "notice", notice: (await response.json()) as PrivacyNoticeData });
        }
        show({ state: response.status === 404 ? "broken" : "failed" });
      } catch {
        show({ state: "failed" });
      }
    })();
    return () => {
      live = false;
    };
  }, [picked, attempt]);

  function pick(language: Language) {
    // In the address too, so a reload keeps it; the fragment (the link itself) stays as it is.
    window.history.replaceState(null, "", `${window.location.pathname}?lang=${language}${window.location.hash}`);
    setPicked(language);
  }

  const answered = result.state === "ok" ? result.home.language : result.state === "notice" ? result.notice.language : null;
  const households = isLanguage(answered) ? answered : null;
  const again = () => setAttempt((n) => n + 1);
  return (
    <GuestFrame language={picked ?? households ?? languageFromAddress()}>
      <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-6">
        <LanguagePicker onPick={pick} />
        <Eyebrow />
        {result.state === "ok" ? (
          <>
            <LinkHome home={result.home} onStale={again} />
            {result.home.kind === "household" && <DeleteOurDetails token={linkToken(window.location.hash) ?? ""} onStale={again} />}
          </>
        ) : result.state === "notice" ? (
          <PrivacyNotice notice={result.notice} token={linkToken(window.location.hash) ?? ""} onAccepted={again} onChanged={again} />
        ) : result.state === "checking" ? (
          <Checking />
        ) : result.state === "failed" ? (
          <Failed onRetry={() => { setResult({ state: "checking" }); setAttempt((n) => n + 1); }} />
        ) : (
          <Broken />
        )}
      </main>
    </GuestFrame>
  );
}

function Eyebrow() {
  const t = useT();
  return <p className="-mb-4 text-sm font-medium text-rose-700">{t("link.eyebrow")}</p>;
}

function Checking() {
  const t = useT();
  return <p className="text-base text-stone-600" role="status">{t("link.checking")}</p>;
}

function Failed({ onRetry }: { onRetry: () => void }) {
  const t = useT();
  return (
    <section role="alert" className="flex flex-col items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-5 py-6">
      <p className="text-base text-stone-800">{t("guest.fallback.error")}</p>
      <button type="button" onClick={onRetry} className="min-h-11 rounded-lg bg-stone-900 px-4 text-base font-semibold text-white">
        {t("guest.fallback.retry")}
      </button>
    </section>
  );
}

function Broken() {
  const t = useT();
  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-5 py-6">
      <h1 className="text-2xl font-semibold text-stone-900">{t("link.not_found.title")}</h1>
      <p className="text-base text-stone-700">{t("link.not_found.body")}</p>
      <HelpLine />
    </section>
  );
}
