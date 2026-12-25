import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { DIET_LABELS, FOOD_NEED_LABELS } from "./householdLabels";
import { type OverrideMark, OverrideMarker } from "./OverrideMarker";
import { card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// One Item's Headcount (Spec 6c.1, #317): the number the Vendor gets, revised then finalized, with the
// history of changes and, for the Super Admin, the override. The API decides every rule; this only offers
// what it will take.

type Split = { by_diet: Record<string, number>; by_food_need: Record<string, number>; plates: Record<string, number> | null };
type Value = { number: number; split: Split };
type Headcount = {
  state: "proposed" | "finalized";
  number: number | null;
  split: Split | null;
  finalized_at: string | null;
  finalized_by: string | null;
  moved_since_finalized: boolean;
  override: OverrideMark;
};
type Change = { at: string; by: string; from: Value | null; to: Value; note: string | null };
type Cells = Record<string, { expected: number }>;
export type Expected = { expected: number; by_diet: Cells; by_food_need: Cells; plates: Cells | null };

export const MOVED = "Moved since finalized";
const PLATE_LABELS: Record<string, string> = { adult: "Adult plates", child: "Child plates", infant: "Infants (no plate)" };
const PARTS = [
  { key: "by_diet", title: "Diet", labels: DIET_LABELS as Record<string, string> },
  { key: "by_food_need", title: "Food Need", labels: FOOD_NEED_LABELS as Record<string, string> },
  { key: "plates", title: "Plates", labels: PLATE_LABELS },
] as const;
const FAILED = "That didn't work. Try again.";
const OVERRIDDEN = "The Super Admin set this. Only they can change it.";

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });

/** The keys of a split's part in the labels' order (stored JSON doesn't keep one). */
const ordered = <T,>(counts: Record<string, T>, labels: Record<string, string>): [string, T][] =>
  Object.keys(labels).filter((key) => key in counts).map((key) => [key, counts[key]]);

/** A split in words, leaving zeroes out: "Veg 3, Jain 2 · No sugar 1 · Adult plates 5". */
const inWords = (split: Split) =>
  PARTS.map(({ key, labels }) =>
    ordered(split[key] ?? {}, labels).filter(([, n]) => n > 0).map(([name, n]) => `${labels[name]} ${n}`).join(", "),
  ).filter(Boolean).join(" · ");

const fromExpected = (proposal: Expected): Value => {
  const counts = (cells: Cells) => Object.fromEntries(Object.entries(cells).map(([key, c]) => [key, c.expected]));
  return {
    number: proposal.expected,
    split: { by_diet: counts(proposal.by_diet), by_food_need: counts(proposal.by_food_need), plates: proposal.plates && counts(proposal.plates) },
  };
};

// The form holds text, so a box can be emptied while typing.
type Draft = { number: string; by_diet: Record<string, string>; by_food_need: Record<string, string>; plates: Record<string, string> | null };

const texts = (counts: Record<string, number>) => Object.fromEntries(Object.entries(counts).map(([k, n]) => [k, String(n)]));
const numbers = (counts: Record<string, string>) => Object.fromEntries(Object.entries(counts).map(([k, n]) => [k, Number(n)]));
const toDraft = ({ number, split }: Value): Draft => ({
  number: String(number), by_diet: texts(split.by_diet), by_food_need: texts(split.by_food_need), plates: split.plates && texts(split.plates),
});
const toValue = (d: Draft): Value => ({
  number: Number(d.number),
  split: { by_diet: numbers(d.by_diet), by_food_need: numbers(d.by_food_need), plates: d.plates && numbers(d.plates) },
});

function NumberBox({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
      {label}
      <input type="number" inputMode="numeric" min={0} max={100000} step={1} required className={input} value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

export function HeadcountFinal({ itemId, proposal, onFinalized }: { itemId: string; proposal: Expected; onFinalized: (final: boolean) => void }) {
  const superAdmin = useMyAccess()?.role === "super_admin";
  const [headcount, setHeadcount] = useState<Headcount | null>(null);
  const [events, setEvents] = useState<Change[]>([]);
  const [form, setForm] = useState<"edit" | "override" | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0); // bumped after a write, to read again

  useEffect(() => {
    let live = true;
    const get = async (path: string) => {
      const response = await apiFetch(`/headcount-items/${itemId}/${path}`);
      return response.ok ? response.json() : null;
    };
    Promise.all([get("headcount"), get("history")])
      .then(([found, changes]) => {
        if (!live || !found) return;
        setHeadcount(found);
        setEvents(changes?.events ?? []);
        onFinalized(found.state === "finalized");
      })
      .catch(() => live && setError(FAILED));
    return () => {
      live = false;
    };
  }, [itemId, version, onFinalized]);

  if (!headcount) return error ? <p role="alert" className="text-sm text-red-700">{error}</p> : null;
  const final = headcount.state === "finalized";
  const locked = !!headcount.override;
  const saved = headcount.number !== null && headcount.split ? { number: headcount.number, split: headcount.split } : null;

  function open(which: "edit" | "override") {
    setDraft(toDraft(saved ?? fromExpected(proposal)));
    setNote("");
    setError("");
    setForm(which);
  }

  async function send(method: string, path: string, body: unknown) {
    try {
      const response = await apiFetch(path, { method, body: JSON.stringify(body) });
      if (!response.ok) {
        const { error: code } = await response.json().catch(() => ({ error: "" }));
        setError(code === "overridden" ? OVERRIDDEN : response.status === 422 ? "Each number is a whole number from 0 up." : FAILED);
        if (code === "overridden") setForm(null);
      } else {
        setError("");
        setForm(null);
      }
    } catch {
      setError(FAILED);
    }
    setVersion((v) => v + 1);
  }

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!draft) return;
    const value = toValue(draft);
    const reason = note.trim() ? { reason: note.trim() } : {};
    if (form === "override")
      return locked
        ? send("PUT", `/overrides/headcount/${itemId}`, { value, ...reason })
        : send("POST", "/overrides", { kind: "headcount", target: itemId, value, ...reason });
    const finalize = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "finalize";
    return send("PUT", `/headcount-items/${itemId}/headcount`, { ...value, ...(final ? { note } : { finalize }) });
  }

  const outline = `${secondary} flex-1`;
  return (
    <>
      <section data-testid="headcount" aria-labelledby="headcount-heading" className={card}>
        <h2 id="headcount-heading" className="text-base font-semibold text-stone-900">Headcount for the Vendor</h2>
        <OverrideMarker mark={headcount.override} />
        {final ? (
          <>
            <p className="text-3xl font-semibold tabular-nums text-stone-900">{headcount.number}</p>
            {headcount.split && <p className="text-sm text-stone-700">{inWords(headcount.split)}</p>}
            <p className="text-sm text-stone-500">
              Finalized by {headcount.finalized_by}{headcount.finalized_at ? ` · ${when(headcount.finalized_at)}` : ""}
            </p>
          </>
        ) : (
          <p className="text-sm text-stone-700">{saved ? `Saved, not finalized: ${saved.number}` : "Not finalized yet. The Vendor gets only a finalized number."}</p>
        )}
        {headcount.moved_since_finalized && (
          <p className="rounded-lg bg-amber-100 px-3 py-2 text-sm text-amber-900">
            <span className="font-medium">{MOVED}.</span> Expected is now {proposal.expected}.
          </p>
        )}
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        {form === null && (
          <div className="flex gap-3">
            {!locked && <button type="button" onClick={() => open("edit")} className={outline}>{final ? "Change" : "Set the number"}</button>}
            {superAdmin && <button type="button" onClick={() => open("override")} className={outline}>{locked ? "Change override" : "Override"}</button>}
            {superAdmin && locked && (
              <button type="button" onClick={() => send("POST", `/overrides/headcount/${itemId}/lift`, {})} className={outline}>Lift override</button>
            )}
          </div>
        )}
        {form && draft && (
          <form onSubmit={submit} className="flex flex-col gap-3">
            <NumberBox label="Headcount" value={draft.number} onChange={(number) => setDraft({ ...draft, number })} />
            {PARTS.map(({ key, title, labels }) => {
              const counts = draft[key];
              return counts && (
                <fieldset key={key} className="grid grid-cols-2 gap-3 rounded-xl border border-stone-200 p-3">
                  <legend className="px-1 text-sm font-semibold text-stone-800">{title}</legend>
                  {ordered(counts, labels).map(([name, value]) => (
                    <NumberBox key={name} label={labels[name]} value={value} onChange={(v) => setDraft({ ...draft, [key]: { ...counts, [name]: v } })} />
                  ))}
                </fieldset>
              );
            })}
            <button type="button" onClick={() => setDraft(toDraft(fromExpected(proposal)))} className="self-start text-sm font-medium text-rose-700">
              Fill in from Expected
            </button>
            {(form === "override" || final) && (
              <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
                {form === "override" ? "Reason (optional, only you see it)" : "Why it changed"}
                <input className={input} value={note} maxLength={200} required={form === "edit"} onChange={(e) => setNote(e.target.value)} />
              </label>
            )}
            <div className="flex flex-wrap gap-3">
              {form === "override" ? (
                <button type="submit" className={`${primary} flex-1`}>Save override</button>
              ) : final ? (
                <button type="submit" className={`${primary} flex-1`}>Save change</button>
              ) : (
                <>
                  <button type="submit" value="draft" className={outline}>Save draft</button>
                  <button type="submit" value="finalize" className={`${primary} flex-1`}>Finalize</button>
                </>
              )}
              <button type="button" onClick={() => setForm(null)} className={outline}>Cancel</button>
            </div>
          </form>
        )}
      </section>
      {events.length > 0 && (
        <section aria-labelledby="history-heading" className={card}>
          <h2 id="history-heading" className="text-base font-semibold text-stone-900">History</h2>
          <ul className="flex flex-col divide-y divide-stone-100">
            {events.map((event) => (
              <li key={`${event.at}-${event.to.number}`} data-testid="headcount-change" className="flex flex-col gap-1 py-2 text-sm">
                <p className="font-medium text-stone-900">{event.from ? `${event.from.number} → ${event.to.number}` : `Finalized at ${event.to.number}`}</p>
                <p className="text-stone-600">{inWords(event.to.split)}</p>
                {event.from && inWords(event.from.split) !== inWords(event.to.split) && <p className="text-stone-500">Was: {inWords(event.from.split)}</p>}
                {event.note && <p className="text-stone-800">{event.note}</p>}
                <p className="text-xs text-stone-500">{event.by} · {when(event.at)}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
