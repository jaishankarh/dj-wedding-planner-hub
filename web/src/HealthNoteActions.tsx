import { useState } from "react";
import { apiFetch } from "./api";
import { card, input, label, primary, secondary } from "./householdUi";

// Health Notes on a Guest row (Spec 2.4, ADR-023). With Enter RSVPs: "Add or replace Health Note"
// and "Withdraw any Health Note", shown for EVERY Guest so the screen never reveals who has one.
// Adding starts with the Consent wording read to the Guest; only after the person confirms it does
// the form open. A save answers "Health Note saved" and never shows the contents back. With View
// Health Notes: "Show Health Note", fetched only on tap (every view is logged). Staff screen, English only.

export type NoteGuest = { id: string; name: string; age_group?: string };

type Wording = { key: string; version: number; text: string };
type Shown = {
  guest: { id: string; name: string };
  conditions: string[];
  note: string;
  entered_by: { id: string; name: string } | null; // null: added on a Household or Guest Link
  entered_at: string;
  on_behalf: boolean;
  consent: { given_by: { id: string; name: string }; given_as: string; given_via: string; relayed_by: { id: string; name: string } | null; wording_version: number; given_at: string };
};

export const CONDITION_LABELS: Record<string, string> = { diabetic: "Diabetic", high_bp: "High BP", other: "Other" };
const MAX_NOTE = 4096;

const PROBLEMS: Record<string, string> = {
  consent_required: "Consent is needed before a Health Note can be saved.",
  stale_wording: "The consent wording has changed. Close this and start again so it can be read out afresh.",
  minor_needs_guardian: "A minor needs an adult of the same Household to agree as guardian.",
  invalid_guardian: "Choose an adult Guest of this Household as the guardian.",
  self_must_be_the_guest: "Only the Guest themself can agree for themself.",
  adult_consents_for_themself: "An adult agrees for themself, not through a guardian.",
  invalid_conditions: "Choose from Diabetic, High BP and Other.",
  note_too_long: `The note can be at most ${MAX_NOTE} characters.`,
  note_required_with_other: "Write a note when you choose Other.",
  invalid_as: "Choose who agreed.",
};

async function problemOf(response: Response): Promise<string> {
  const body = await response.json().catch(() => ({}));
  const fields: Record<string, string> = body && typeof body.fields === "object" && body.fields ? body.fields : {};
  const messages = Object.values(fields).map((code) => PROBLEMS[code] ?? "That didn't work. Try again.");
  if (messages.length) return messages.join(" ");
  if (response.status === 404) return "That Guest isn't in your reach any more.";
  return "That didn't work. Try again.";
}

export function dateOf(iso: string): string {
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

type Step = "closed" | "consent" | "form" | "withdraw";

export function HealthNoteActions({ guest, guests, canEnter, canView }: { guest: NoteGuest; guests: NoteGuest[]; canEnter: boolean; canView: boolean }) {
  const [step, setStep] = useState<Step>("closed");
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const [wording, setWording] = useState<Wording | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [givenAs, setGivenAs] = useState<"self" | "guardian" | "">(guest.age_group === undefined ? "" : guest.age_group === "adult" ? "self" : "guardian");
  const [guardian, setGuardian] = useState("");
  const [conditions, setConditions] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [shown, setShown] = useState<Shown | null | "none">(null);

  const adults = guests.filter((g) => g.id !== guest.id && (g.age_group ?? "adult") === "adult");
  const ageKnown = guest.age_group !== undefined;

  function reset(next: Step) {
    setStep(next);
    setMessage("");
    setProblem("");
    setConfirmed(false);
    setGuardian("");
    setConditions([]);
    setNote("");
  }

  async function startAdd() {
    reset("consent");
    const response = await apiFetch("/health-notes/consent-wording");
    if (response.ok) setWording(await response.json());
    else setProblem(await problemOf(response));
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!wording) return;
    setProblem("");
    const given_by_guest_id = givenAs === "self" ? guest.id : guardian;
    const response = await apiFetch(`/guests/${guest.id}/health-note`, {
      method: "PUT",
      body: JSON.stringify({ conditions, note, consent: { given_by_guest_id, as: givenAs, wording_version: wording.version } }),
    });
    if (response.ok) {
      reset("closed");
      setMessage("Health Note saved");
    } else setProblem(await problemOf(response));
  }

  async function withdraw() {
    setProblem("");
    const response = await apiFetch(`/guests/${guest.id}/health-note`, { method: "DELETE" });
    if (response.ok) {
      reset("closed");
      setMessage(`Done. Any Health Note for ${guest.name} has been withdrawn.`);
    } else setProblem(await problemOf(response));
  }

  async function show() {
    setProblem("");
    const response = await apiFetch(`/guests/${guest.id}/health-note`);
    if (response.ok) setShown(await response.json());
    else if (response.status === 404) setShown("none");
    else setProblem(await problemOf(response));
  }

  function toggle(c: string) {
    setConditions(conditions.includes(c) ? conditions.filter((x) => x !== c) : [...conditions, c]);
  }

  if (!canEnter && !canView) return null;
  const ready = confirmed && givenAs !== "" && (givenAs === "self" || guardian !== "");

  return (
    <div data-testid="health-note-actions" className="flex flex-col gap-2 border-t border-stone-100 pt-2">
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {canEnter && (
          <>
            <button type="button" onClick={startAdd} aria-label={`Add or replace Health Note for ${guest.name}`} className="text-sm font-medium text-rose-700">Add or replace Health Note</button>
            <button type="button" onClick={() => { reset("withdraw"); }} aria-label={`Withdraw any Health Note for ${guest.name}`} className="text-sm font-medium text-rose-700">Withdraw any Health Note</button>
          </>
        )}
        {canView && (
          <button type="button" onClick={show} aria-label={`Show Health Note for ${guest.name}`} className="text-sm font-medium text-rose-700">Show Health Note</button>
        )}
      </div>
      {canView && <p className="text-xs text-stone-500">Every view is logged.</p>}
      {message && <p role="status" className="text-sm font-medium text-stone-800">{message}</p>}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}

      {step === "withdraw" && (
        <div className="flex flex-col gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3">
          <p className="text-sm text-stone-800">Withdraw any Health Note for {guest.name}? If there is one, it is deleted at once. This can't be undone.</p>
          <button type="button" onClick={withdraw} className={primary}>Yes, withdraw</button>
          <button type="button" onClick={() => reset("closed")} className={secondary}>Keep as it is</button>
        </div>
      )}

      {step === "consent" && (
        <section aria-label="Health Note consent" className="flex flex-col gap-3 rounded-lg bg-stone-50 p-3">
          <h3 className="text-base font-semibold text-stone-900">Health Note consent</h3>
          <p className="text-sm text-stone-600">Read this to the Guest before they tell you anything.</p>
          {wording && <p data-testid="consent-wording" className="whitespace-pre-line rounded-lg border border-stone-200 bg-white p-3 text-sm text-stone-800">{wording.text}</p>}
          {!ageKnown && (
            <fieldset className="flex flex-col gap-1 text-sm text-stone-700">
              <legend className="mb-1 text-sm text-stone-600">Who agreed?</legend>
              <label className="flex items-center gap-2"><input type="radio" name={`as-${guest.id}`} checked={givenAs === "self"} onChange={() => setGivenAs("self")} />{guest.name} agreed themself</label>
              <label className="flex items-center gap-2"><input type="radio" name={`as-${guest.id}`} checked={givenAs === "guardian"} onChange={() => setGivenAs("guardian")} />A guardian agreed (an adult of the Household)</label>
            </fieldset>
          )}
          {givenAs === "self" && ageKnown && <p className="text-sm text-stone-800">{guest.name} agreed themself</p>}
          {givenAs === "guardian" && (
            <label className={label}>
              Guardian (an adult of this Household)
              <select value={guardian} onChange={(e) => setGuardian(e.target.value)} className={input}>
                <option value="">Choose a guardian</option>
                {adults.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
              </select>
            </label>
          )}
          <label className="flex items-start gap-2 text-sm text-stone-800">
            <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} className="mt-1" />
            I read this and they agreed
          </label>
          <button type="button" disabled={!ready || !wording} onClick={() => setStep("form")} className={primary}>Continue</button>
          <button type="button" onClick={() => reset("closed")} className={secondary}>Cancel</button>
        </section>
      )}

      {step === "form" && (
        <form onSubmit={save} aria-label={`Health Note for ${guest.name}`} className="flex flex-col gap-3 rounded-lg bg-stone-50 p-3">
          <fieldset className="flex flex-col gap-1 text-sm text-stone-800">
            <legend className="mb-1 text-sm text-stone-600">Conditions</legend>
            {Object.entries(CONDITION_LABELS).map(([value, text]) => (
              <label key={value} className="flex items-center gap-2">
                <input type="checkbox" checked={conditions.includes(value)} onChange={() => toggle(value)} />
                {text}
              </label>
            ))}
          </fieldset>
          <label className={label}>
            Note
            <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={4} maxLength={MAX_NOTE} className={input} />
            <span className="text-xs text-stone-500">{note.length} / {MAX_NOTE}</span>
          </label>
          <p className="text-sm text-amber-900">The Staff Note is not for diagnoses: health conditions go only here, where they are protected.</p>
          <button type="submit" className={primary}>Save Health Note</button>
          <button type="button" onClick={() => reset("closed")} className={secondary}>Cancel</button>
        </form>
      )}

      {shown !== null && (
        <div data-testid="health-note-shown" className={`${card} bg-stone-50`}>
          {shown === "none" ? (
            <p className="text-sm text-stone-800">No Health Note for {guest.name}.</p>
          ) : (
            <>
              <p className="text-sm font-medium text-stone-900">{shown.conditions.map((c) => CONDITION_LABELS[c] ?? c).join(", ") || "No conditions ticked"}</p>
              {shown.note && <p className="whitespace-pre-line break-words text-sm text-stone-800">{shown.note}</p>}
              <p className="text-xs text-stone-500">
                Consent given by {shown.consent.given_by.name} ({shown.consent.given_as === "self" ? "themself" : "as guardian"}) on {dateOf(shown.consent.given_at)}
              </p>
              {shown.on_behalf && <p className="text-xs text-stone-500">Entered on their behalf by {shown.entered_by?.name}</p>}
              {!shown.entered_by && <p className="text-xs text-stone-500">Added on a Household or Guest Link</p>}
            </>
          )}
          <button type="button" onClick={() => setShown(null)} className="self-start text-sm font-medium text-rose-700">Hide</button>
        </div>
      )}
    </div>
  );
}
