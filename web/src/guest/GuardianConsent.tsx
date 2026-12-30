import { useState } from "react";
import { linkFetch } from "../api";
import { ConsentStep, type Agreed } from "./ConsentStep";
import type { LinkGuest } from "./linkTypes";
import { useT } from "./useT";

// Guardian consent before a child's details (Spec 4.1, #211): an adult of the family, picked by name,
// agrees to the guardian wording; only then can the child's optional details be entered. Spec 4.3's
// details form uses it too. A Guest Link's own Guest is the only one who can agree there.

export function GuardianConsent({ child, adults, self, token, onDone, onCancel, onStale }: {
  child: LinkGuest;
  adults: LinkGuest[]; // the family's adults
  self: LinkGuest | null; // a Guest Link's own Guest, who alone can agree there
  token: string;
  onDone: () => void;
  onCancel: () => void;
  onStale: () => void;
}) {
  const t = useT();
  const [picked, setPicked] = useState("");
  const [changed, setChanged] = useState(false);
  const [wordingRead, setWordingRead] = useState(0); // remounts the step to read a changed wording
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const giver = self?.id ?? picked;

  async function agree(agreed: Agreed) {
    setFailed(false);
    setSaving(true);
    try {
      const response = await linkFetch(`/link/guests/${child.id}/guardian-consent`, token, {
        method: "POST",
        body: JSON.stringify({ given_by_guest_id: giver, version: agreed.wording_version, language: agreed.language }),
      });
      if (response.status === 204) return onDone();
      if (response.status === 409 && (await response.json()).error === "wording_changed") {
        setChanged(true);
        setWordingRead((n) => n + 1);
      } else if (response.status === 404 || response.status === 409) return onStale();
      else setFailed(true);
    } catch {
      setFailed(true);
    }
    setSaving(false);
  }

  return (
    <ConsentStep
      key={wordingRead} kind="guardian" guestId={child.id} token={token} changed={changed} canAgree={!!giver && !saving}
      onAgree={agree} onCancel={onCancel} onStale={onStale}
    >
      {self ? (
        <p className="text-base font-medium">{t("guardian.as", { name: self.name })}</p>
      ) : (
        <label className="flex flex-col gap-1 text-sm text-stone-600">
          {t("guardian.who")}
          <select value={picked} onChange={(e) => setPicked(e.target.value)} className="min-h-11 rounded-lg border border-stone-300 bg-white px-3 text-base text-stone-900">
            <option value="">{t("guardian.choose")}</option>
            {adults.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        </label>
      )}
      {failed && <p role="alert" className="text-sm font-medium text-rose-700">{t("health.failed")}</p>}
    </ConsentStep>
  );
}
