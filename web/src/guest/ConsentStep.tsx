import { useEffect, useState, type ReactNode } from "react";
import { linkFetch } from "../api";
import { useLanguage, useT } from "./useT";

// Consent at the point of use (Spec 4.1, #210): the catalogued wording of one kind of Consent for one
// Guest, which must be agreed to before the form behind it opens. `GET /api/link/consent-wording/{kind}`
// gives the words already in one language with their version; "I agree" hands both to the caller, who
// sends them with what the form saves (nothing is recorded until then). Spec 9.1 uses it for ID Proofs.
// Guardian consent (#211) is recorded at "I agree" (GuardianConsent.tsx), after who is agreeing is known.

export type ConsentKind = "health_note" | "id_proof" | "guardian";
export type Agreed = { wording_version: number; language: string };

type Wording = { version: number; language: string; text: string[] };

export function ConsentStep({ kind, guestId, token, changed, canAgree = true, children, onAgree, onCancel, onStale }: {
  kind: ConsentKind;
  guestId: string;
  token: string;
  changed?: boolean; // the wording changed since it was agreed to
  canAgree?: boolean; // false until what `children` asks for is filled in
  children?: ReactNode; // shown between the wording and "I agree"
  onAgree: (agreed: Agreed) => void;
  onCancel: () => void;
  onStale: () => void; // the link, or the Privacy Notice, is no longer what the page thinks
}) {
  const t = useT();
  const language = useLanguage();
  const [wording, setWording] = useState<Wording | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const response = await linkFetch(`/link/consent-wording/${kind}?guest=${encodeURIComponent(guestId)}&lang=${language}`, token);
        if (!live) return;
        if (response.status === 404 || response.status === 409) return onStale();
        if (!response.ok) return setFailed(true);
        const found = (await response.json()) as Wording;
        if (live) setWording(found);
      } catch {
        if (live) setFailed(true);
      }
    })();
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kind, guestId, token, language, attempt]);

  return (
    <section aria-label={t("consent_step.title")} className="flex flex-col gap-3 rounded-xl border border-amber-200 bg-amber-50 p-3">
      <h4 className="text-base font-semibold">{t("consent_step.title")}</h4>
      {changed && <p role="alert" className="text-sm font-medium text-rose-700">{t("consent_step.changed")}</p>}
      {failed ? (
        <div role="alert" className="flex flex-col items-start gap-2">
          <p className="text-base">{t("guest.fallback.error")}</p>
          <button type="button" onClick={() => { setFailed(false); setAttempt((n) => n + 1); }} className="min-h-11 rounded-lg bg-stone-900 px-4 text-base font-semibold text-white">
            {t("guest.fallback.retry")}
          </button>
        </div>
      ) : wording ? (
        <div lang={wording.language} className="flex flex-col gap-2">
          {wording.text.map((line) => <p key={line} className="text-base break-words">{line}</p>)}
        </div>
      ) : (
        <p role="status" className="text-base text-stone-600">{t("consent_step.loading")}</p>
      )}
      {children}
      <button
        type="button"
        disabled={!wording || failed || !canAgree}
        onClick={() => wording && onAgree({ wording_version: wording.version, language: wording.language })}
        className="min-h-11 rounded-xl bg-rose-700 px-4 text-base font-semibold text-white disabled:bg-stone-300"
      >
        {t("consent_step.agree")}
      </button>
      <button type="button" onClick={onCancel} className="min-h-11 text-base text-stone-700 underline underline-offset-4">
        {t("consent_step.cancel")}
      </button>
    </section>
  );
}
