import { useCallback, useEffect, useState } from "react";
import { linkFetch } from "../api";
import { formatDate } from "./i18n";
import { useLanguage, useT } from "./useT";

// "Delete our details" at the foot of the Household Link (Spec 4.1, #212): the confirmation says what
// will happen, then the page shows when it was asked, with Cancel request until the Super Admin acts.

type Status = "idle" | "confirming" | "sending" | "failed";
const WHAT_HAPPENS = ["link.delete.told", "link.delete.erased", "link.delete.links", "link.delete.messages", "link.delete.travel"] as const;

export function DeleteOurDetails({ token, onStale }: { token: string; onStale: () => void }) {
  const t = useT();
  const language = useLanguage();
  const [asked, setAsked] = useState<string | null | undefined>(undefined); // undefined: not known yet
  const [status, setStatus] = useState<Status>("idle");

  const load = useCallback(async () => {
    const response = await linkFetch("/link", token);
    if (response.ok) setAsked(((await response.json()) as { deletion_requested_at?: string }).deletion_requested_at ?? null);
  }, [token]);
  useEffect(() => {
    (async () => load())().catch(() => undefined);
  }, [load]);

  async function send(method: "POST" | "DELETE") {
    setStatus("sending");
    try {
      const response = await linkFetch("/link/deletion-request", token, { method });
      if (response.status === 201) {
        setAsked(((await response.json()) as { deletion_requested_at: string }).deletion_requested_at);
      } else if (response.status === 204) {
        setAsked(null);
      } else if (response.status === 409 && (await response.clone().json()).error === "already_requested") {
        await load();
      } else if (response.status === 409 || response.status === 404) {
        onStale(); // the Privacy Notice changed, or the link stopped working, while the page was open
      } else {
        return setStatus("failed");
      }
      setStatus("idle");
    } catch {
      setStatus("failed");
    }
  }

  if (asked === undefined) return null;
  const sending = status === "sending";
  const problem = status === "failed" && (
    <p role="alert" className="text-base font-medium text-rose-700">{t("link.delete.failed")}</p>
  );

  if (asked !== null) {
    return (
      <section className="flex flex-col gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-4">
        <h2 className="text-lg font-semibold">{t("link.delete.waiting", { date: formatDate(new Date(asked), language) })}</h2>
        <p className="text-base text-stone-700">{t("link.delete.waiting_note")}</p>
        {problem}
        <button type="button" onClick={() => send("DELETE")} disabled={sending} className="min-h-11 rounded-xl border border-stone-300 bg-white px-4 text-base font-semibold disabled:opacity-60">
          {t("link.delete.cancel")}
        </button>
      </section>
    );
  }

  if (status === "idle") {
    return (
      <button type="button" onClick={() => setStatus("confirming")} className="min-h-11 self-center text-base text-stone-700 underline underline-offset-4">
        {t("link.delete.action")}
      </button>
    );
  }

  return (
    <section aria-labelledby="delete-heading" className="flex flex-col gap-3 rounded-2xl border border-rose-300 bg-white px-4 py-4">
      <h2 id="delete-heading" className="text-lg font-semibold">{t("link.delete.title")}</h2>
      <p className="text-base text-stone-700">{t("link.delete.intro")}</p>
      <ul className="flex list-disc flex-col gap-2 pl-6 text-base marker:text-rose-700">
        {WHAT_HAPPENS.map((line) => <li key={line}>{t(line)}</li>)}
      </ul>
      <p className="text-base text-stone-700">{t("link.delete.undo")}</p>
      {problem}
      <button type="button" onClick={() => send("POST")} disabled={sending} className="min-h-12 rounded-xl bg-rose-700 px-4 text-base font-semibold text-white disabled:bg-stone-300">
        {t(sending ? "link.delete.sending" : "link.delete.confirm")}
      </button>
      <button type="button" onClick={() => setStatus("idle")} disabled={sending} className="min-h-11 rounded-xl border border-stone-300 bg-white px-4 text-base font-semibold">
        {t("link.delete.keep")}
      </button>
    </section>
  );
}
