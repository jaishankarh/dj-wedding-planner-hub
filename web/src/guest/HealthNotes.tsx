import { useState, type FormEvent } from "react";
import { linkFetch } from "../api";
import type { CatalogueKey } from "./catalogue";
import { ConsentStep, type Agreed } from "./ConsentStep";
import { GuardianConsent } from "./GuardianConsent";
import type { LinkGuest } from "./linkTypes";
import { useT } from "./useT";

// Health Notes on a link (Spec 4.1, #210): add or replace (the consent step first) and withdraw. A link
// is write-only: it says that a note is saved, never what it says. A child's note waits until an adult
// of the family has given guardian consent (#211, GuardianConsent.tsx).

const MAX_NOTE = 4096;
const CONDITIONS = ["diabetic", "high_bp", "other"] as const;
const CONDITION_KEYS: Record<(typeof CONDITIONS)[number], CatalogueKey> = {
  diabetic: "health.diabetic", high_bp: "health.high_bp", other: "health.other",
};

type Step = { step: "closed" } | { step: "guardian" } | { step: "consent"; changed?: boolean } | { step: "form"; agreed: Agreed } | { step: "withdraw" };

const primary = "min-h-11 rounded-xl bg-rose-700 px-4 text-base font-semibold text-white disabled:bg-stone-300";
const secondary = "min-h-11 rounded-xl border border-rose-700 bg-white px-4 text-base font-semibold text-rose-700";
const quiet = "min-h-11 text-base text-stone-700 underline underline-offset-4";

export function HealthNotes({ guests, adults, self, agreed, saved, token, onChanged, onStale }: {
  guests: LinkGuest[];
  adults: LinkGuest[];
  self: LinkGuest | null; // a Guest Link's own Guest
  agreed: Set<string>; // the children with a current guardian consent
  saved: Set<string> | null; // the Guests with a saved note; null until known
  token: string;
  onChanged: () => void;
  onStale: () => void;
}) {
  const t = useT();
  if (!saved || guests.length === 0) return null;
  return (
    <section aria-labelledby="health-notes-title" className="flex flex-col gap-3">
      <h2 id="health-notes-title" className="text-lg font-semibold">{t("health.title")}</h2>
      <p className="text-base text-stone-600">{t("health.intro")}</p>
      <ul className="flex flex-col gap-3">
        {guests.map((guest) => (
          <li key={guest.id} className="flex flex-col gap-2 rounded-2xl border border-stone-200 bg-white px-4 py-3">
            <GuestNote guest={guest} adults={adults} self={self} agreed={agreed.has(guest.id)} saved={saved.has(guest.id)} token={token} onChanged={onChanged} onStale={onStale} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function GuestNote({ guest, adults, self, agreed, saved, token, onChanged, onStale }: {
  guest: LinkGuest;
  adults: LinkGuest[];
  self: LinkGuest | null;
  agreed: boolean;
  saved: boolean;
  token: string;
  onChanged: () => void;
  onStale: () => void;
}) {
  const t = useT();
  const [state, setState] = useState<Step>({ step: "closed" });
  const [failed, setFailed] = useState(false);
  const needsGuardian = guest.age_group !== "adult" && !agreed;
  const name = guest.name;
  const close = () => setState({ step: "closed" });
  const open = (step: "guardian" | "consent" | "withdraw") => {
    setFailed(false);
    setState({ step });
  };

  async function withdraw() {
    setFailed(false);
    try {
      const response = await linkFetch(`/link/guests/${guest.id}/health-note`, token, { method: "DELETE" });
      if (response.status === 204) {
        close();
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
      <p className="text-base font-medium">{name}</p>
      {saved && <p role="status" className="text-base text-stone-800">{t("health.saved", { name })}</p>}
      {saved && state.step === "closed" && <p className="text-sm text-stone-600">{t("health.write_only")}</p>}
      {needsGuardian && <p className="text-sm text-stone-600">{t("guardian.intro", { name })}</p>}
      {failed && <p role="alert" className="text-sm font-medium text-rose-700">{t("health.failed")}</p>}

      {state.step === "closed" && needsGuardian && (
        <button type="button" onClick={() => open("guardian")} className={secondary}>
          {t("guardian.give", { name })}
        </button>
      )}
      {state.step === "guardian" && (
        <GuardianConsent child={guest} adults={adults} self={self} token={token} onDone={() => { close(); onChanged(); }} onCancel={close} onStale={onStale} />
      )}
      {state.step === "closed" && !needsGuardian && !saved && (
        <button type="button" onClick={() => open("consent")} aria-label={t("health.add_for", { name })} className={secondary}>
          {t("health.add")}
        </button>
      )}
      {state.step === "closed" && saved && (
        <div className="grid grid-cols-2 gap-2">
          {!needsGuardian && (
            <button type="button" onClick={() => open("consent")} aria-label={t("health.replace_for", { name })} className={secondary}>
              {t("health.replace")}
            </button>
          )}
          <button type="button" onClick={() => open("withdraw")} aria-label={t("health.withdraw_for", { name })} className={secondary}>
            {t("health.withdraw")}
          </button>
        </div>
      )}

      {state.step === "consent" && (
        <ConsentStep
          kind="health_note" guestId={guest.id} token={token} changed={state.changed}
          onAgree={(agreed) => setState({ step: "form", agreed })} onCancel={close} onStale={onStale}
        />
      )}
      {state.step === "form" && (
        <NoteForm
          guest={guest} token={token} agreed={state.agreed} onCancel={close} onStale={onStale}
          onChangedWording={() => setState({ step: "consent", changed: true })}
          onSaved={() => { close(); onChanged(); }}
        />
      )}
      {state.step === "withdraw" && (
        <div className="flex flex-col gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3">
          <p className="text-base">{t("health.confirm_withdraw", { name })}</p>
          <button type="button" onClick={withdraw} className={primary}>{t("health.confirm_yes")}</button>
          <button type="button" onClick={close} className={secondary}>{t("health.confirm_no")}</button>
        </div>
      )}
    </>
  );
}

function NoteForm({ guest, token, agreed, onSaved, onCancel, onChangedWording, onStale }: {
  guest: LinkGuest;
  token: string;
  agreed: Agreed;
  onSaved: () => void;
  onCancel: () => void;
  onChangedWording: () => void;
  onStale: () => void;
}) {
  const t = useT();
  const [conditions, setConditions] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState<CatalogueKey | null>(null);
  const [saving, setSaving] = useState(false);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (conditions.length === 0) return setProblem("health.need_condition");
    if (conditions.includes("other") && !note.trim()) return setProblem("health.need_note");
    setProblem(null);
    setSaving(true);
    try {
      const response = await linkFetch(`/link/guests/${guest.id}/health-note`, token, {
        method: "PUT",
        body: JSON.stringify({ conditions, note, consent: agreed }),
      });
      if (response.status === 204) return onSaved();
      if (response.status === 409 && (await response.json()).error === "wording_changed") return onChangedWording();
      if (response.status === 404 || response.status === 409) return onStale();
      setProblem("health.failed");
    } catch {
      setProblem("health.failed");
    }
    setSaving(false);
  }

  const toggle = (c: string) => setConditions((now) => (now.includes(c) ? now.filter((x) => x !== c) : [...now, c]));

  return (
    <form onSubmit={save} aria-label={t("health.form_title", { name: guest.name })} className="flex flex-col gap-3 rounded-xl bg-stone-50 p-3">
      <h4 className="text-base font-semibold">{t("health.form_title", { name: guest.name })}</h4>
      <fieldset className="flex flex-col gap-1">
        <legend className="mb-1 text-sm text-stone-600">{t("health.conditions")}</legend>
        {CONDITIONS.map((c) => (
          <label key={c} className="flex min-h-11 items-center gap-3 text-base">
            <input type="checkbox" checked={conditions.includes(c)} onChange={() => toggle(c)} className="size-5" />
            {t(CONDITION_KEYS[c])}
          </label>
        ))}
      </fieldset>
      <label className="flex flex-col gap-1 text-sm text-stone-600">
        {t("health.note")}
        <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={4} maxLength={MAX_NOTE} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900" />
      </label>
      {problem && <p role="alert" className="text-sm font-medium text-rose-700">{t(problem)}</p>}
      <button type="submit" disabled={saving} className={primary}>{t("health.save")}</button>
      <button type="button" onClick={onCancel} className={quiet}>{t("consent_step.cancel")}</button>
    </form>
  );
}
