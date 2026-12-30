import { useState } from "react";
import { linkFetch } from "../api";
import type { CatalogueKey } from "./catalogue";
import type { LinkConsent } from "./linkTypes";
import { useLanguage, useT } from "./useT";

// Your consents (Spec 4.1, #210): what was agreed, for whom, when and by whom, on this link. An
// optional one can be taken back after one confirmation, which deletes what it covers at once; the
// Privacy Notice can't be taken back on its own.

const KIND_KEYS: Record<string, CatalogueKey> = {
  privacy_notice: "consents.kind.privacy_notice", health_note: "consents.kind.health_note",
  guardian: "consents.kind.guardian", id_proof: "consents.kind.id_proof",
};
const VIA_KEYS: Record<string, CatalogueKey> = {
  household_link: "consents.via.household_link", guest_link: "consents.via.guest_link",
  staff_on_behalf: "consents.via.staff", card_qr: "consents.via.card_qr",
};

export function YourConsents({ consents, token, onChanged, onStale }: {
  consents: LinkConsent[] | null;
  token: string;
  onChanged: () => void;
  onStale: () => void;
}) {
  const t = useT();
  if (!consents || consents.length === 0) return null;
  return (
    <section aria-labelledby="your-consents-title" className="flex flex-col gap-3">
      <h2 id="your-consents-title" className="text-lg font-semibold">{t("consents.title")}</h2>
      <ul className="flex flex-col gap-3">
        {consents.map((consent) => (
          <li key={consent.id} className="flex flex-col gap-1 rounded-2xl border border-stone-200 bg-white px-4 py-3">
            <Entry consent={consent} token={token} onChanged={onChanged} onStale={onStale} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function Entry({ consent, token, onChanged, onStale }: { consent: LinkConsent; token: string; onChanged: () => void; onStale: () => void }) {
  const t = useT();
  const language = useLanguage();
  const [asking, setAsking] = useState(false);
  const [failed, setFailed] = useState(false);
  const kind = t(KIND_KEYS[consent.kind] ?? "consents.title");
  const name = consent.guest?.name;
  const day = (iso: string) => new Intl.DateTimeFormat(`${language}-IN`, { day: "numeric", month: "short", year: "numeric" }).format(new Date(iso));

  async function takeBack() {
    setFailed(false);
    try {
      const response = await linkFetch(`/link/consents/${consent.id}/withdraw`, token, { method: "POST" });
      if (response.status === 204) {
        setAsking(false);
        return onChanged();
      }
      if (response.status === 404 || response.status === 409) return onStale();
      setFailed(true);
    } catch {
      setFailed(true);
    }
  }

  return (
    <>
      <h3 className="text-base font-semibold">{kind}</h3>
      <p className="text-base">{name ? t("consents.for", { name }) : t("consents.household")}</p>
      {consent.given_by && (
        <p className="text-base">
          {t(consent.given_as === "guardian" ? "consents.by_guardian" : "consents.by", { name: consent.given_by.name })}
        </p>
      )}
      <p className="text-sm text-stone-600">
        {t("consents.given", { when: day(consent.given_at), how: t(VIA_KEYS[consent.via] ?? "consents.via.staff") })}
      </p>
      {consent.withdrawn_at && <p className="text-sm font-medium text-stone-800">{t("consents.taken_back", { when: day(consent.withdrawn_at) })}</p>}
      {consent.kind === "privacy_notice" && <p className="text-sm text-stone-600">{t("consents.notice_fixed")}</p>}
      {failed && <p role="alert" className="text-sm font-medium text-rose-700">{t("health.failed")}</p>}
      {consent.withdrawable && !asking && (
        <button
          type="button"
          onClick={() => setAsking(true)}
          aria-label={t("consents.withdraw_for", { kind, name: name ?? "" })}
          className="min-h-11 self-start text-base font-semibold text-rose-700 underline underline-offset-4"
        >
          {t("consents.withdraw")}
        </button>
      )}
      {asking && (
        <div className="flex flex-col gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3">
          <p className="text-base">{consent.kind === "guardian" ? t("consents.confirm_guardian", { name: name ?? "" }) : t("consents.confirm")}</p>
          <button type="button" onClick={takeBack} className="min-h-11 rounded-xl bg-rose-700 px-4 text-base font-semibold text-white">
            {t("consents.confirm_yes")}
          </button>
          <button type="button" onClick={() => setAsking(false)} className="min-h-11 rounded-xl border border-rose-700 bg-white px-4 text-base font-semibold text-rose-700">
            {t("consents.confirm_no")}
          </button>
        </div>
      )}
    </>
  );
}
