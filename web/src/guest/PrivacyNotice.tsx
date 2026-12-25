import { useEffect, useState } from "react";
import { linkFetch } from "../api";
import { HelpLine } from "./HelpLine";
import type { PrivacyNoticeData } from "./linkTypes";
import { useT } from "./useT";

// The Privacy Notice (Spec 4.1, #207): the first screen of every link page until it is accepted. The
// wording comes from the API already in one language with its version; this screen has the short
// notice, the Read more page, "I agree" and what to do if you don't. Declining sends nothing.

type View = "short" | "more" | "declined";
type Status = "idle" | "saving" | "failed";

export function PrivacyNotice({ notice, token, onAccepted, onChanged }: {
  notice: PrivacyNoticeData;
  token: string;
  onAccepted: () => void;
  onChanged: () => void; // the wording changed while it was on screen: fetch it again
}) {
  const t = useT();
  const [view, setView] = useState<View>("short");
  const [status, setStatus] = useState<Status>("idle");
  const [changedMeanwhile, setChangedMeanwhile] = useState(false);

  useEffect(() => {
    window.scrollTo?.(0, 0); // braces: newer browsers return a Promise, which React would take for a cleanup
  }, [view, changedMeanwhile]);

  async function agree() {
    setStatus("saving");
    setChangedMeanwhile(false);
    try {
      const response = await linkFetch("/link/privacy-notice/accept", token, {
        method: "POST",
        body: JSON.stringify({ version: notice.version, language: notice.language }),
      });
      if (response.status === 204) return onAccepted();
      if (response.status === 409 || response.status === 404) {
        setStatus("idle");
        setView("short");
        if (response.status === 409) setChangedMeanwhile(true);
        return onChanged();
      }
      setStatus("failed");
    } catch {
      setStatus("failed");
    }
  }

  if (view === "declined") {
    return (
      <section className="flex flex-col gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-5 py-6">
        <h1 className="text-2xl font-semibold">{t("privacy_notice.declined.title")}</h1>
        <p className="text-base">{t("privacy_notice.declined.body")}</p>
        {notice.contact && (
          <a href={`mailto:${notice.contact}`} className="py-2 text-base font-semibold break-all text-rose-700 underline">
            {notice.contact}
          </a>
        )}
        <HelpLine />
        <button type="button" onClick={() => setView("short")} className="min-h-11 rounded-xl border border-stone-300 bg-white px-4 text-base font-semibold">
          {t("privacy_notice.declined.back")}
        </button>
      </section>
    );
  }

  const back = (
    <button type="button" onClick={() => setView("short")} className="min-h-11 self-start text-base font-semibold text-rose-700 underline underline-offset-4">
      {t("privacy_notice.back")}
    </button>
  );

  if (view === "more") {
    return (
      <article className="flex flex-col gap-5">
        {back}
        <h1 className="text-2xl font-semibold">{t("privacy_notice.title")}</h1>
        {notice.more.map((section) => (
          <section key={section.title} className="flex flex-col gap-2">
            <h2 className="text-lg font-semibold">{section.title}</h2>
            {section.text.map((line) => (
              <p key={line} className="text-base break-words text-stone-700">{line}</p>
            ))}
          </section>
        ))}
        {back}
      </article>
    );
  }

  return (
    <article className="flex flex-col gap-4">
      <header className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">{t(notice.update ? "privacy_notice.updated" : "privacy_notice.title")}</h1>
        <p className="text-base text-stone-600">{t("privacy_notice.intro")}</p>
      </header>
      {notice.change && <p className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-base">{notice.change}</p>}
      <ul className="flex list-disc flex-col gap-3 rounded-2xl border border-stone-200 bg-white py-4 pr-4 pl-8 text-base marker:text-rose-700">
        {notice.summary.map((line) => <li key={line} className="break-words">{line}</li>)}
      </ul>
      <button type="button" onClick={() => setView("more")} className="min-h-11 rounded-xl border border-rose-700 bg-white px-4 text-base font-semibold text-rose-700">
        {t("privacy_notice.read_more")}
      </button>
      {(changedMeanwhile || status === "failed") && (
        <p role="alert" className="text-base font-medium text-rose-700">
          {t(changedMeanwhile ? "privacy_notice.changed" : "privacy_notice.failed")}
        </p>
      )}
      <p role="status" className="text-sm text-stone-700 empty:hidden">{status === "saving" ? t("privacy_notice.saving") : ""}</p>
      <button type="button" onClick={agree} disabled={status === "saving"} className="min-h-12 rounded-xl bg-rose-700 px-4 text-lg font-semibold text-white disabled:bg-stone-300">
        {t("privacy_notice.agree")}
      </button>
      <button type="button" onClick={() => setView("declined")} className="min-h-11 text-base text-stone-700 underline underline-offset-4">
        {t("privacy_notice.decline")}
      </button>
    </article>
  );
}
