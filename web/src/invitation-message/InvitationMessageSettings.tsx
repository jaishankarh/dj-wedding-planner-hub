import { useCallback, useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "../api";
import "../guest/fonts";
import { NoPermission } from "../NoPermission";
import { Go, Page, card, input, primary, secondary } from "../ui";
import { useMyAccess } from "../useMyAccess";

// The Invitation Message settings (Spec 4.4, #219): Manage Invitations edits the English wording and
// previews the message for a Household in each language. Spec 4.2 translates it; corrections are made
// on the translation edit screen.

type Name = "subject" | "greeting" | "intro" | "link" | "signoff";
type Field = { name: Name; english: string; default: string; required: string[]; max_length: number; one_line: boolean };
type Overview = { version: string; fields: Field[]; households: { id: string; name: string }[] };
type Preview = {
  language: string; subject: string; text: string;
  fields: { name: Name; key: string; english_changed: boolean }[];
};

const LABELS: Record<Name, string> = {
  subject: "Email subject",
  greeting: "Greeting",
  intro: "How the Ceremonies are introduced",
  link: "Before the Household Link",
  signoff: "Closing line",
};
const SHORT: Record<Name, string> = {
  subject: "subject", greeting: "greeting", intro: "introduction", link: "link line", signoff: "closing line",
};
const LANGUAGES = [["en", "English"], ["kn", "Kannada"], ["ta", "Tamil"], ["hi", "Hindi"]] as const;

const placeholder = (name: string) => `{${name}}`;

function problem(code: string, field: Field | undefined): string {
  const required = (field?.required ?? []).map(placeholder).join(" and ");
  const messages: Record<string, string> = {
    empty: "Write something here.",
    too_long: `Keep it to ${field?.max_length} characters or fewer.`,
    one_line: "Keep this to one line.",
    stray_brace: "Curly brackets are only for the placeholders.",
    missing_placeholder: `Keep ${required} in this line.`,
    unknown_placeholder: required ? `Only ${required} can be used in this line.` : "No placeholders can be used in this line.",
  };
  return messages[code] ?? "This wording can't be saved.";
}

export function InvitationMessageSettings() {
  const access = useMyAccess();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [denied, setDenied] = useState(false);
  const [wording, setWording] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [status, setStatus] = useState<{ kind: "status" | "alert"; text: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [household, setHousehold] = useState("");
  const [language, setLanguage] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewError, setPreviewError] = useState("");

  const apply = useCallback((got: Overview) => {
    setOverview(got);
    setWording(Object.fromEntries(got.fields.map((f) => [f.name, f.english])));
  }, []);

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch("/invitation-message");
      if (!live) return;
      if (response.status === 403) setDenied(true);
      else if (response.ok) apply(await response.json());
      else setStatus({ kind: "alert", text: "The wording couldn't be loaded. Please try again." });
    })().catch(() => live && setStatus({ kind: "alert", text: "The wording couldn't be loaded. Please try again." }));
    return () => {
      live = false;
    };
  }, [apply]);

  const version = overview?.version;
  useEffect(() => {
    if (!household) return;
    let live = true;
    const query = language ? `?language=${language}` : "";
    (async () => {
      const response = await apiFetch(`/households/${household}/invitation-message/preview${query}`);
      if (!live) return;
      if (!response.ok) {
        setPreview(null);
        setPreviewError("This Household can't be previewed.");
        return;
      }
      setPreviewError("");
      setPreview(await response.json());
    })().catch(() => live && setPreviewError("The preview couldn't be loaded. Please try again."));
    return () => {
      live = false;
    };
  }, [household, language, version]);

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setErrors({});
    setStatus(null);
    try {
      const response = await apiFetch("/invitation-message", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ wording }),
      });
      if (response.ok) {
        apply(await response.json());
        setStatus({ kind: "status", text: "Saved. Messages made from now on use this wording." });
      } else if (response.status === 422) {
        setErrors((await response.json()).fields ?? {});
        setStatus({ kind: "alert", text: "Nothing was saved. Fix the lines marked below." });
      } else {
        setStatus({ kind: "alert", text: "The wording couldn't be saved. Please try again." });
      }
    } catch {
      setStatus({ kind: "alert", text: "The wording couldn't be saved. Please try again." });
    } finally {
      setSaving(false);
    }
  }

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  const stale = preview?.fields.filter((f) => f.english_changed) ?? [];

  return (
    <Page eyebrow="Invitations" title="Invitation Message" back={{ to: "/", label: "Home" }}>
      <p className="text-sm text-stone-600">
        The message every family receives, written in English. It is translated into Kannada, Tamil and Hindi for you.
        The words in curly brackets are filled in for each family and must stay.
      </p>

      {status && (
        <p role={status.kind} className={`rounded-lg px-3 py-2 text-sm ${status.kind === "alert" ? "bg-rose-50 text-rose-800" : "bg-emerald-50 text-emerald-800"}`}>
          {status.text}
        </p>
      )}

      {overview && (
        <form onSubmit={save} className={card} aria-label="Wording">
          {overview.fields.map((f) => (
            <div key={f.name} className="flex flex-col gap-1">
              <label htmlFor={`wording-${f.name}`} className="text-sm font-medium text-stone-700">{LABELS[f.name]}</label>
              {f.one_line ? (
                <input id={`wording-${f.name}`} className={input} value={wording[f.name] ?? ""} onChange={(e) => setWording({ ...wording, [f.name]: e.target.value })} />
              ) : (
                <textarea id={`wording-${f.name}`} rows={3} className={input} value={wording[f.name] ?? ""} onChange={(e) => setWording({ ...wording, [f.name]: e.target.value })} />
              )}
              {f.required.length > 0 && <p className="text-xs text-stone-500">Must keep {f.required.map(placeholder).join(" and ")}</p>}
              {errors[f.name] && <p className="text-sm text-rose-700">{problem(errors[f.name], f)}</p>}
              {wording[f.name] !== f.default && (
                <button type="button" className="self-start text-sm font-medium text-rose-700" onClick={() => setWording({ ...wording, [f.name]: f.default })}>
                  Use the original {SHORT[f.name]}
                </button>
              )}
            </div>
          ))}
          <button type="submit" disabled={saving} className={primary}>Save wording</button>
        </form>
      )}

      {overview && (
        <section className={card} aria-labelledby="preview-heading">
          <h2 id="preview-heading" className="text-lg font-semibold text-stone-900">Preview</h2>
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            Household to preview
            <select className={input} value={household} onChange={(e) => { setHousehold(e.target.value); setLanguage(""); setPreview(null); }}>
              <option value="">Choose a Household</option>
              {overview.households.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
            </select>
          </label>
          {overview.households.length === 0 && <p className="text-sm text-stone-600">No Household in your reach is invited to a Ceremony yet.</p>}
          {previewError && <p role="alert" className="text-sm text-rose-700">{previewError}</p>}
          {preview && (
            <>
              <div role="group" aria-label="Language" className="grid grid-cols-4 gap-2">
                {LANGUAGES.map(([code, name]) => (
                  <button key={code} type="button" aria-pressed={preview.language === code} onClick={() => setLanguage(code)} className={preview.language === code ? "rounded-lg bg-rose-700 px-1 py-2 text-sm font-medium text-white" : "rounded-lg border border-stone-300 bg-white px-1 py-2 text-sm font-medium text-stone-800"}>
                    {name}
                  </button>
                ))}
              </div>
              {stale.length > 0 && (
                <p role="alert" className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
                  The English changed after these translations were corrected: {stale.map((f) => LABELS[f.name]).join(", ")}. The old correction is still what families read.
                </p>
              )}
              <p className="text-xs text-stone-500">Subject (email only)</p>
              <p lang={preview.language} className="guest-text -mt-2 text-base font-medium text-stone-900">{preview.subject}</p>
              <p lang={preview.language} className="guest-text whitespace-pre-wrap break-words rounded-lg bg-stone-50 px-3 py-3 text-base text-stone-900">{preview.text}</p>
              <p className="text-xs text-stone-500">{"{household_link}"} stands for the family's own link, made only when the message is sent.</p>
              {preview.language !== "en" && access?.permissions.includes("edit_translations") && (
                <ul className="flex flex-col gap-2" aria-label="Correct a translation">
                  {preview.fields.map((f) => (
                    <li key={f.name} className="flex">
                      <Go to={`/translations?q=${encodeURIComponent(f.key)}`} className={`w-full ${secondary}`}>Correct the {SHORT[f.name]}</Go>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </section>
      )}
    </Page>
  );
}
