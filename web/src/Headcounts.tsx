import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { DIET_LABELS, FOOD_NEED_LABELS, SIDE_LABELS } from "./householdLabels";
import { NoPermission } from "./NoPermission";
import { navigate } from "./router";
import { card, Go, input, Page, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// A Ceremony's Vendors and Headcounts (Spec 6c.1, #300): its Headcount Items at
// /ceremonies/<id>/headcounts and one Item's Proposed Headcount at /ceremonies/<id>/headcounts/<item>.
// Counts only, no names; every number comes from the API's Headcount module. Staff screen, English only.

type Item = { id: string; ceremony_id: string; name: string; kind: string; include_infants: boolean };
type Cell = { confirmed: number; expected: number | null; maximum: number };
type Proposal = Cell & {
  item: Item;
  by_diet: Record<string, Cell>;
  by_food_need: Record<string, Cell>;
  by_side: Record<string, Cell>;
  plates: Record<"adult" | "child" | "infant", Cell> | null;
};

const KIND_LABELS: Record<string, string> = { meals: "Meals", seats: "Seats", return_gifts: "Return gifts", other: "Other" };
const PLATE_LABELS = { adult: "Adult plates", child: "Child plates", infant: "Infants (no plate)" };
const GONE = "That Headcount Item isn't there any more.";
const FAILED = "That didn't work. Try again.";

const kindText = (item: Item) => `${KIND_LABELS[item.kind] ?? item.kind}${item.include_infants ? " · Infants included" : ""}`;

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
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [kind, setKind] = useState("meals");
  const [infants, setInfants] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    apiFetch(`/ceremonies/${ceremonyId}/headcount-items`)
      .then(async (r) => {
        if (!live) return;
        if (r.ok) return setItems((await r.json()).items);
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
      body: JSON.stringify({ name, kind, include_infants: kind !== "meals" && infants }),
    });
    if (response.status !== 201) return setError(response.status === 422 ? "A name must be 1 to 80 characters." : FAILED);
    const made: Item = await response.json();
    setItems((list) => [...(list ?? []), made]);
    setAdding(false);
    setName("");
    setInfants(false);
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
              </Go>
            </li>
          ))}
        </ul>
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
            <div className="flex gap-3">
              <button type="submit" className={`${primary} flex-1`}>Add</button>
              <button type="button" onClick={() => setAdding(false)} className={`${secondary} flex-1`}>Cancel</button>
            </div>
          </form>
        )}
      </section>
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
          <th scope="col" className="px-4 py-2 text-right font-medium">Maximum</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-stone-100">
        {rows.map(([label, cell]) => (
          <tr key={label}>
            <th scope="row" className="px-4 py-2 text-left font-normal text-stone-800">{label}</th>
            <td className="px-2 py-2 text-right tabular-nums text-stone-900">{cell.confirmed}</td>
            <td className="px-4 py-2 text-right tabular-nums text-stone-900">{cell.maximum}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const rowsOf = (split: Record<string, Cell>, labels: Record<string, string>): [string, Cell][] =>
  Object.entries(split).map(([key, cell]) => [labels[key] ?? key, cell]);

function Total({ id, label, value }: { id: string; label: string; value: number | null }) {
  return (
    <div data-testid={id} className="flex flex-1 flex-col items-center gap-1 px-2 py-3">
      <dt className="text-xs font-medium uppercase tracking-wide text-stone-500">{label}</dt>
      <dd className={value === null ? "text-center text-sm italic text-stone-500" : "text-3xl font-semibold tabular-nums text-stone-900"}>
        {value ?? "baseline coming"}
      </dd>
    </div>
  );
}

export function HeadcountProposal({ ceremonyId, itemId }: { ceremonyId: string; itemId: string }) {
  const refused = useRefused();
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [error, setError] = useState("");
  const [mode, setMode] = useState<"view" | "rename" | "remove">("view");
  const [name, setName] = useState("");
  const [infants, setInfants] = useState(false);
  const [version, setVersion] = useState(0); // bumped after an edit, to count again
  const back = { to: `/ceremonies/${ceremonyId}/headcounts`, label: "Vendors and Headcounts" };

  useEffect(() => {
    let live = true;
    apiFetch(`/headcount-items/${itemId}/proposal`)
      .then(async (r) => {
        if (!live) return;
        if (r.ok) return setProposal(await r.json());
        if (r.status !== 403) setError(r.status === 404 ? GONE : FAILED);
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

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const body = item.kind === "meals" ? { name } : { name, include_infants: infants };
    const response = await apiFetch(`/headcount-items/${itemId}`, { method: "PATCH", body: JSON.stringify(body) });
    if (!response.ok) return setError(response.status === 422 ? "A name must be 1 to 80 characters." : FAILED);
    const changed: Item = await response.json();
    setProposal((p) => (p ? { ...p, item: changed } : p));
    setVersion((v) => v + (changed.include_infants === item.include_infants ? 0 : 1));
    setMode("view");
    setError("");
  }

  async function remove() {
    const response = await apiFetch(`/headcount-items/${itemId}`, { method: "DELETE" });
    if (!response.ok && response.status !== 404) return setError(FAILED);
    navigate(back.to);
  }

  return (
    <Page eyebrow={kindText(item)} title={item.name} back={back}>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <dl data-testid="totals" className="flex divide-x divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        <Total id="confirmed" label="Confirmed" value={proposal.confirmed} />
        <Total id="expected" label="Expected" value={proposal.expected} />
        <Total id="maximum" label="Maximum" value={proposal.maximum} />
      </dl>
      <p className="text-sm text-stone-600">
        Confirmed is who is attending. Maximum is everyone invited, less those not attending.
        {item.kind === "meals" ? " The numbers are plates: Infants get none." : item.include_infants ? "" : " Infants are left out."}
      </p>
      {plates && <Split title="Plates" rows={(["adult", "child", "infant"] as const).map((key) => [PLATE_LABELS[key], plates[key]])} />}
      <Split title="Diet" rows={rowsOf(proposal.by_diet, DIET_LABELS)} />
      <p className="-mt-4 text-sm text-stone-500">A Diet not answered counts as Veg.</p>
      <Split title="Food Need" rows={rowsOf(proposal.by_food_need, FOOD_NEED_LABELS)} />
      <Split title="Side" rows={rowsOf(proposal.by_side, SIDE_LABELS)} />
      {mode === "view" && (
        <div className="flex gap-3">
          <button type="button" onClick={() => { setName(item.name); setInfants(item.include_infants); setMode("rename"); }} className={`${secondary} flex-1`}>Rename</button>
          <button type="button" onClick={() => setMode("remove")} className={`${secondary} flex-1`}>Remove</button>
        </div>
      )}
      {mode === "rename" && (
        <form onSubmit={save} className={card}>
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            Name
            <input className={input} value={name} maxLength={80} required onChange={(e) => setName(e.target.value)} />
          </label>
          {item.kind !== "meals" && <InfantsChoice checked={infants} onChange={setInfants} />}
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
