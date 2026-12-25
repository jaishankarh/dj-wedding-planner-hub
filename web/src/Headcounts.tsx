import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { HeadcountFinal, MOVED, type State } from "./HeadcountFinal";
import { PLATE_LABELS } from "./headcountSplit";
import { DIET_LABELS, FOOD_NEED_LABELS, SIDE_LABELS } from "./householdLabels";
import { NoPermission } from "./NoPermission";
import { type OverrideMark, OverrideMarker } from "./OverrideMarker";
import { navigate } from "./router";
import { card, Go, input, Page, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// A Ceremony's Vendors and Headcounts (Spec 6c.1, #300): its Headcount Items and the Vendors serving it (#325) at
// /ceremonies/<id>/headcounts and one Item's Proposed and Finalized Headcount (HeadcountFinal.tsx, #317)
// at /ceremonies/<id>/headcounts/<item>;
// the rates behind Expected at /settings/headcounts (#304).
// Counts only, no names; every number comes from the API's Headcount module. Staff screen, English only.

type Item = { id: string; ceremony_id: string; name: string; kind: string; include_infants: boolean; vendor_id: string | null };
type Vendor = { id: string; name: string; kind: string; active: boolean };
type Status = { finalized: boolean; number: number | null; moved_since_finalized: boolean; override: OverrideMark };
type Cell = { confirmed: number; expected: number; maximum: number };
type Group = { rule: string; households: number; guests: number; rate: number; blended_households: number; likely: number };
type Explanation = { added: number; unanswered: number; groups: Group[] };
type Proposal = Cell & {
  item: Item;
  by_diet: Record<string, Cell>;
  by_food_need: Record<string, Cell>;
  by_side: Record<string, Cell>;
  plates: Record<"adult" | "child" | "infant", Cell> | null;
  explanation: Explanation;
  ai: Suggestion | null;
};
// The AI's second opinion (#310): its words are shown as text, never as HTML.
type Suggestion = { number: number; explanation: string } | { unavailable: string };

const KIND_LABELS: Record<string, string> = { meals: "Meals", seats: "Seats", return_gifts: "Return gifts", other: "Other" };
const VENDOR_KIND_LABELS: Record<string, string> = {
  caterer: "Caterer", event_organizer: "Event organizer", decorator: "Decorator", hotel: "Hotel", cab_agency: "Cab agency", other: "Other",
};
// The rules baseline's groups (and their rates), in the order the API tries them.
const RULE_LABELS: Record<string, string> = {
  answered_elsewhere: "Attending another Ceremony",
  local_silent: "Local, no answer yet",
  out_of_town_silent: "Out of town, no answer yet",
};
const RATES = Object.keys(RULE_LABELS);
const UNAVAILABLE: Record<string, string> = {
  throttled: "the model is busy",
  timeout: "the model took too long",
  access: "the model isn't set up correctly",
  misconfigured: "the model isn't set up correctly",
  bad_answer: "the model's answer didn't make sense",
};
const count = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
const GONE = "That Headcount Item isn't there any more.";
const FAILED = "That didn't work. Try again.";
const REFUSED: Record<string, string> = {
  finalized: "This Item has a finalized Headcount, so it can't be changed or removed.",
  overridden: "The Super Admin set this. Only they can change it.",
};

const kindText = (item: Item) => `${KIND_LABELS[item.kind] ?? item.kind}${item.include_infants ? " · Infants included" : ""}`;

const vendorName = (vendors: Vendor[], id: string | null) => vendors.find((v) => v.id === id)?.name;

/** Only the Vendors serving the Ceremony can be linked (marked on Setup → Vendors). */
function VendorChoice({ vendors, value, onChange }: { vendors: Vendor[]; value: string; onChange: (id: string) => void }) {
  return (
    <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
      Vendor
      <select className={input} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">No Vendor</option>
        {vendors.map((v) => <option key={v.id} value={v.id}>{v.name}{v.active ? "" : " (inactive)"}</option>)}
      </select>
    </label>
  );
}

/** True once we know the caller lacks Manage Headcounts (the API decides every call). */
function useRefused(): boolean {
  const access = useMyAccess();
  return !!access && !access.permissions.includes("manage_headcounts");
}

function Refused() {
  return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
}

function InfantsChoice({ checked, onChange }: { checked: boolean; onChange: (on: boolean) => void }) {
  return (
    <label className="flex items-center gap-3 text-base text-stone-900">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      Count Infants too
    </label>
  );
}

export function HeadcountItems({ ceremonyId }: { ceremonyId: string }) {
  const refused = useRefused();
  const [items, setItems] = useState<Item[] | null>(null);
  const [states, setStates] = useState<Record<string, Status>>({});
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [kind, setKind] = useState("meals");
  const [infants, setInfants] = useState(false);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [vendor, setVendor] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    apiFetch(`/ceremonies/${ceremonyId}/headcount-items`)
      .then(async (r) => {
        if (!live) return;
        if (r.ok) {
          const body = await r.json();
          setStates(body.status ?? {});
          setVendors(body.vendors ?? []);
          return setItems(body.items);
        }
        if (r.status !== 403) setError(r.status === 404 ? "That Ceremony isn't there any more." : FAILED);
      })
      .catch(() => live && setError(FAILED));
    return () => {
      live = false;
    };
  }, [ceremonyId]);

  if (refused) return <Refused />;

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const response = await apiFetch(`/ceremonies/${ceremonyId}/headcount-items`, {
      method: "POST",
      body: JSON.stringify({ name, kind, include_infants: kind !== "meals" && infants, vendor_id: vendor || null }),
    });
    if (response.status !== 201) return setError(response.status === 422 ? "A name must be 1 to 80 characters." : FAILED);
    const made: Item = await response.json();
    setItems((list) => [...(list ?? []), made]);
    setAdding(false);
    setName("");
    setInfants(false);
    setVendor("");
    setError("");
  }

  return (
    <Page eyebrow="Ceremony" title="Vendors and Headcounts" back={{ to: `/ceremonies/${ceremonyId}`, label: "Ceremony" }}>
      <section aria-labelledby="items-heading" className="flex flex-col gap-3">
        <h2 id="items-heading" className="text-lg font-semibold text-stone-900">Headcount Items</h2>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        {items?.length === 0 && <p className="text-sm text-stone-500">No Items yet. Add one for each thing a Vendor counts per person.</p>}
        <ul className="flex flex-col gap-3">
          {(items ?? []).map((item) => (
            <li key={item.id} data-testid="headcount-item">
              <Go to={`/ceremonies/${ceremonyId}/headcounts/${item.id}`} className={`${card} gap-1`}>
                <span className="text-base font-semibold text-stone-900">{item.name}</span>
                <span className="text-sm text-stone-600">{kindText(item)}</span>
                {vendorName(vendors, item.vendor_id) && <span className="text-sm text-stone-600">{vendorName(vendors, item.vendor_id)}</span>}
                {states[item.id]?.finalized && <span className="text-sm font-medium text-stone-900">Finalized: {states[item.id].number}</span>}
                {states[item.id]?.moved_since_finalized && (
                  <span className="w-fit rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">{MOVED}</span>
                )}
                <OverrideMarker mark={states[item.id]?.override} />
              </Go>
            </li>
          ))}
        </ul>
        <Go to="/settings/headcounts" className="text-sm font-medium text-rose-700">Rates behind Expected</Go>
        {items && !adding && <button type="button" onClick={() => setAdding(true)} className={secondary}>Add an Item</button>}
        {adding && (
          <form onSubmit={add} className={card}>
            <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
              Name
              <input className={input} value={name} maxLength={80} required onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
              Kind
              <select className={input} value={kind} onChange={(e) => setKind(e.target.value)}>
                {Object.entries(KIND_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select>
            </label>
            {kind !== "meals" && <InfantsChoice checked={infants} onChange={setInfants} />}
            <VendorChoice vendors={vendors} value={vendor} onChange={setVendor} />
            <div className="flex gap-3">
              <button type="submit" className={`${primary} flex-1`}>Add</button>
              <button type="button" onClick={() => setAdding(false)} className={`${secondary} flex-1`}>Cancel</button>
            </div>
          </form>
        )}
      </section>
      {items && (
        <section aria-labelledby="vendors-heading" className="flex flex-col gap-3">
          <h2 id="vendors-heading" className="text-lg font-semibold text-stone-900">Vendors</h2>
          {vendors.length === 0 && <p className="text-sm text-stone-500">No Vendor is marked as serving this Ceremony yet. Mark them on Setup → Vendors.</p>}
          <ul className="flex flex-col gap-3">
            {vendors.map((v) => (
              <li key={v.id} data-testid="ceremony-vendor" className={`${card} gap-1`}>
                <span className="text-base font-semibold text-stone-900">{v.name}</span>
                <span className="text-sm text-stone-600">{VENDOR_KIND_LABELS[v.kind] ?? v.kind}{v.active ? "" : " · Inactive"}</span>
                <Go to={`/ceremonies/${ceremonyId}/vendor-sheet/${v.id}`} label={`Vendor sheet for ${v.name}`} className="text-sm font-medium text-rose-700">Vendor sheet</Go>
              </li>
            ))}
          </ul>
        </section>
      )}
    </Page>
  );
}

function Split({ title, rows }: { title: string; rows: [string, Cell][] }) {
  return (
    <table aria-label={title} className="w-full rounded-xl border border-stone-200 bg-white text-sm shadow-sm">
      <thead>
        <tr className="text-stone-500">
          <th scope="col" className="px-4 py-2 text-left font-medium">{title}</th>
          <th scope="col" className="px-2 py-2 text-right font-medium">Confirmed</th>
          <th scope="col" className="px-2 py-2 text-right font-medium">Expected</th>
          <th scope="col" className="px-4 py-2 text-right font-medium">Maximum</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-stone-100">
        {rows.map(([label, cell]) => (
          <tr key={label}>
            <th scope="row" className="px-4 py-2 text-left font-normal text-stone-800">{label}</th>
            <td className="px-2 py-2 text-right tabular-nums text-stone-900">{cell.confirmed}</td>
            <td className="px-2 py-2 text-right tabular-nums text-stone-900">{cell.expected}</td>
            <td className="px-4 py-2 text-right tabular-nums text-stone-900">{cell.maximum}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const rowsOf = (split: Record<string, Cell>, labels: Record<string, string>): [string, Cell][] =>
  Object.entries(split).map(([key, cell]) => [labels[key] ?? key, cell]);

function Total({ id, label, value }: { id: string; label: string; value: number }) {
  return (
    <div data-testid={id} className="flex flex-1 flex-col items-center gap-1 px-2 py-3">
      <dt className="text-xs font-medium uppercase tracking-wide text-stone-500">{label}</dt>
      <dd className="text-3xl font-semibold tabular-nums text-stone-900">{value}</dd>
    </div>
  );
}

/** Where Expected comes from, as counts only. */
function Why({ explanation }: { explanation: Explanation }) {
  const { added, unanswered, groups } = explanation;
  return (
    <section data-testid="explanation" aria-labelledby="why-heading" className={card}>
      <h2 id="why-heading" className="text-base font-semibold text-stone-900">Why this Expected number</h2>
      <p className="text-sm text-stone-800">
        {unanswered === 0 ? "Everyone counted has answered, so Expected is the Confirmed number." : `+${added} likely from ${count(unanswered, "unanswered Guest")}, rounded up:`}
      </p>
      {groups.length > 0 && (
        <ul className="flex flex-col divide-y divide-stone-100">
          {groups.map((g) => (
            <li key={g.rule} className="py-2 text-sm">
              <p className="font-medium text-stone-900">{RULE_LABELS[g.rule] ?? g.rule}</p>
              <p className="text-stone-600">{count(g.households, "Household")} · {count(g.guests, "Guest")} · {g.rate}% · about {g.likely} coming</p>
              {g.blended_households > 0 && <p className="text-stone-500">{count(g.blended_households, "Household")} averaged with how similar Households answered</p>}
            </li>
          ))}
        </ul>
      )}
      <Go to="/settings/headcounts" className="text-sm font-medium text-rose-700">Change the rates</Go>
    </section>
  );
}

/** null once we know there is nothing to show (no model set up, nothing to ask): the baseline stands alone. */
function Ai({ suggestion }: { suggestion: Suggestion | "asking" | null }) {
  if (suggestion === null) return null;
  return (
    <section data-testid="ai" aria-labelledby="ai-heading" aria-live="polite" className={card}>
      <h2 id="ai-heading" className="text-base font-semibold text-stone-900">AI suggestion</h2>
      {suggestion === "asking" ? (
        <p className="text-sm text-stone-500">Asking…</p>
      ) : "unavailable" in suggestion ? (
        <p className="text-sm text-stone-600">AI suggestion unavailable: {UNAVAILABLE[suggestion.unavailable] ?? "the model service didn't answer"}.</p>
      ) : (
        <>
          <p className="text-3xl font-semibold tabular-nums text-stone-900">{suggestion.number}</p>
          <p className="text-sm text-stone-800">{suggestion.explanation}</p>
          <p className="text-sm text-stone-500">A second opinion on Expected, worked out from counts only: no names or contacts.</p>
        </>
      )}
    </section>
  );
}

export function HeadcountRates() {
  const superAdmin = useMyAccess()?.role === "super_admin";
  const [fallback, setFallback] = useState<boolean | null>(null);
  const refused = useRefused();
  const [rates, setRates] = useState<Record<string, string> | null>(null);
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);

  const shown = (values: Record<string, number | boolean>) => {
    setRates(Object.fromEntries(RATES.map((key) => [key, String(values[key])])));
    setFallback(values.ai_fallback === true);
  };

  useEffect(() => {
    let live = true;
    apiFetch("/settings/headcounts")
      .then(async (r) => {
        if (!live) return;
        if (r.ok) return shown(await r.json());
        if (r.status !== 403) setMessage({ kind: "alert", text: FAILED });
      })
      .catch(() => live && setMessage({ kind: "alert", text: FAILED }));
    return () => {
      live = false;
    };
  }, []);

  if (refused) return <Refused />;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!rates) return;
    const body = Object.fromEntries(RATES.map((key) => [key, Number(rates[key])]));
    const response = await apiFetch("/settings/headcounts", { method: "PUT", body: JSON.stringify(body) });
    if (!response.ok) return setMessage({ kind: "alert", text: response.status === 422 ? "Each rate is a whole number from 0 to 100." : FAILED });
    shown(await response.json());
    setMessage({ kind: "status", text: "Saved." });
  }

  async function switchFallback(on: boolean) {
    const response = await apiFetch("/settings/headcounts", { method: "PUT", body: JSON.stringify({ ai_fallback: on }) });
    if (!response.ok) return setMessage({ kind: "alert", text: FAILED });
    setFallback((await response.json()).ai_fallback === true);
    setMessage({ kind: "status", text: "Saved." });
  }

  return (
    <Page eyebrow="Settings" title="Headcounts" back={{ to: "/ceremonies", label: "Ceremonies" }}>
      <p className="text-sm text-stone-600">
        Expected counts everyone attending, plus this share of the Guests who haven't answered. Once five similar Households (same Side, in the same Proposer's Circle) have answered, each rate is averaged with how they answered.
      </p>
      {message && <p role={message.kind} className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-800">{message.text}</p>}
      <form onSubmit={save} className={card}>
        {RATES.map((key) => (
          <label key={key} className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            {RULE_LABELS[key]} (%)
            <input
              type="number" inputMode="numeric" min={0} max={100} required disabled={!rates} className={input}
              value={rates?.[key] ?? ""} onChange={(e) => setRates({ ...rates, [key]: e.target.value })}
            />
          </label>
        ))}
        <button type="submit" disabled={!rates} className={primary}>Save rates</button>
      </form>
      {superAdmin && (
        <section aria-labelledby="fallback-heading" className={card}>
          <h2 id="fallback-heading" className="text-base font-semibold text-stone-900">AI suggestion</h2>
          <label className="flex items-start gap-3 text-base text-stone-900">
            <input type="checkbox" className="mt-1.5" checked={fallback === true} disabled={fallback === null} onChange={(e) => switchFallback(e.target.checked)} />
            Allow a model outside India when India's is unavailable
          </label>
          <p className="text-sm text-stone-600">
            Off: the AI runs in India only. On: the same counts (never names, contacts or Health Notes) may be sent outside India. Bills are never affected.
          </p>
        </section>
      )}
    </Page>
  );
}

export function HeadcountProposal({ ceremonyId, itemId }: { ceremonyId: string; itemId: string }) {
  const refused = useRefused();
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [ai, setAi] = useState<Suggestion | "asking" | null>(null);
  const [error, setError] = useState("");
  const [mode, setMode] = useState<"view" | "rename" | "remove">("view");
  const [name, setName] = useState("");
  const [infants, setInfants] = useState(false);
  const [version, setVersion] = useState(0); // bumped after an edit, to count again
  const [{ final, locked }, setState] = useState<State>({ final: false, locked: false }); // what its Headcount allows
  const superAdmin = useMyAccess()?.role === "super_admin";
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [vendor, setVendor] = useState("");

  useEffect(() => {
    let live = true;
    apiFetch(`/ceremonies/${ceremonyId}/headcount-items`)
      .then(async (r) => (live && r.ok ? setVendors((await r.json()).vendors ?? []) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [ceremonyId]);
  const back = { to: `/ceremonies/${ceremonyId}/headcounts`, label: "Vendors and Headcounts" };

  useEffect(() => {
    let live = true;
    // The numbers first, so they never wait on the model; then the AI suggestion.
    apiFetch(`/headcount-items/${itemId}/proposal?ai=false`)
      .then(async (r) => {
        if (!live) return;
        if (!r.ok) {
          if (r.status !== 403) setError(r.status === 404 ? GONE : FAILED);
          return;
        }
        const numbers: Proposal = await r.json();
        if (!live) return;
        setProposal(numbers);
        const unanswered = numbers.explanation.unanswered > 0;
        setAi(unanswered ? "asking" : null);
        if (!unanswered) return;
        apiFetch(`/headcount-items/${itemId}/proposal`)
          .then(async (full) => {
            const found: Suggestion | null = full.ok ? (await full.json()).ai : { unavailable: "service" };
            if (live) setAi(found);
          })
          .catch(() => live && setAi({ unavailable: "network" }));
      })
      .catch(() => live && setError(FAILED));
    return () => {
      live = false;
    };
  }, [itemId, version]);

  if (refused) return <Refused />;
  if (!proposal)
    return (
      <Page eyebrow="Headcount" title={error ? "Not found" : "…"} back={back}>
        {error ? <p role="alert">{error}</p> : null}
      </Page>
    );
  const { item, plates } = proposal;
  // The API refuses the rest: an override leaves the Item to the Super Admin; once finalized, only a
  // first Vendor may still be linked.
  const editable = (superAdmin || !locked) && !(final && item.vendor_id);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const rest = final ? {} : { name, ...(item.kind === "meals" ? {} : { include_infants: infants }) };
    const body = { vendor_id: vendor || null, ...rest };
    const response = await apiFetch(`/headcount-items/${itemId}`, { method: "PATCH", body: JSON.stringify(body) });
    if (!response.ok) {
      const { error: code } = await response.json().catch(() => ({ error: "" }));
      return setError(REFUSED[code] ?? (response.status === 422 ? "A name must be 1 to 80 characters." : FAILED));
    }
    const changed: Item = await response.json();
    setProposal((p) => (p ? { ...p, item: changed } : p));
    setVersion((v) => v + (changed.include_infants === item.include_infants ? 0 : 1));
    setMode("view");
    setError("");
  }

  async function remove() {
    const response = await apiFetch(`/headcount-items/${itemId}`, { method: "DELETE" });
    if (response.status === 409) {
      const { error: code } = await response.json().catch(() => ({ error: "" }));
      return setError(REFUSED[code] ?? FAILED);
    }
    if (!response.ok && response.status !== 404) return setError(FAILED);
    navigate(back.to);
  }

  return (
    <Page eyebrow={kindText(item)} title={item.name} back={back}>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {vendorName(vendors, item.vendor_id) && <p className="-mb-3 text-sm text-stone-700">Vendor: {vendorName(vendors, item.vendor_id)}</p>}
      <dl data-testid="totals" className="flex divide-x divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        <Total id="confirmed" label="Confirmed" value={proposal.confirmed} />
        <Total id="expected" label="Expected" value={proposal.expected} />
        <Total id="maximum" label="Maximum" value={proposal.maximum} />
      </dl>
      <p className="text-sm text-stone-600">
        Confirmed is who is attending. Expected adds those likely to come. Maximum is everyone invited, less those not attending.
        {item.kind === "meals" ? " The numbers are plates: Infants get none." : item.include_infants ? "" : " Infants are left out."}
      </p>
      <Ai suggestion={ai} />
      <HeadcountFinal itemId={itemId} proposal={proposal} onState={setState} key={`${itemId}-${version}`} />
      <Why explanation={proposal.explanation} />
      {plates && <Split title="Plates" rows={(["adult", "child", "infant"] as const).map((key) => [PLATE_LABELS[key], plates[key]])} />}
      <Split title="Diet" rows={rowsOf(proposal.by_diet, DIET_LABELS)} />
      <p className="-mt-4 text-sm text-stone-500">A Diet not answered counts as Veg.</p>
      <Split title="Food Need" rows={rowsOf(proposal.by_food_need, FOOD_NEED_LABELS)} />
      <Split title="Side" rows={rowsOf(proposal.by_side, SIDE_LABELS)} />
      {mode === "view" && editable && (
        <div className="flex gap-3">
          <button type="button" onClick={() => { setName(item.name); setInfants(item.include_infants); setVendor(item.vendor_id ?? ""); setMode("rename"); }} className={`${secondary} flex-1`}>Edit</button>
          {!final && <button type="button" onClick={() => setMode("remove")} className={`${secondary} flex-1`}>Remove</button>}
        </div>
      )}
      {mode === "rename" && (
        <form onSubmit={save} className={card}>
          {final ? (
            <p className="text-sm text-stone-600">The Headcount is finalized: only a first Vendor can still be linked.</p>
          ) : (
            <>
              <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
                Name
                <input className={input} value={name} maxLength={80} required onChange={(e) => setName(e.target.value)} />
              </label>
              {item.kind !== "meals" && <InfantsChoice checked={infants} onChange={setInfants} />}
            </>
          )}
          <VendorChoice vendors={vendors} value={vendor} onChange={setVendor} />
          <div className="flex gap-3">
            <button type="submit" className={`${primary} flex-1`}>Save</button>
            <button type="button" onClick={() => setMode("view")} className={`${secondary} flex-1`}>Cancel</button>
          </div>
        </form>
      )}
      {mode === "remove" && (
        <div className={card}>
          <p className="text-sm text-stone-800">Remove {item.name} from this Ceremony?</p>
          <div className="flex gap-3">
            <button type="button" onClick={remove} className={`${primary} flex-1`}>Yes, remove it</button>
            <button type="button" onClick={() => setMode("view")} className={`${secondary} flex-1`}>Cancel</button>
          </div>
        </div>
      )}
    </Page>
  );
}
