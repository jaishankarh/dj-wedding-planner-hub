import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { HouseholdContacts } from "./HouseholdContacts";
import { CHANNEL_LABELS, CHANNEL_NEEDS, HOW_LABELS, LANGUAGE_LABELS, problemOf, SIDE_LABELS } from "./householdLabels";
import { input, label, Link, primary, secondary, Select } from "./householdUi";
import { NoPermission } from "./NoPermission";
import { navigate } from "./router";

// Households (Spec 2.1, #134): the list with search and filters at /households, one Household at
// /households/<id> with its Guests, and the add and edit forms. Staff screen: English only, laid
// out for a 390 px phone. Needs Manage Households; the API decides, this screen shows its answers.
// Contacts, the Preferred Channel warning and Household removal (#136) are on the detail screen
// (Contacts in HouseholdContacts.tsx); the history screen is HouseholdHistory.tsx. Guest details
// (#138) are added by its ticket.

export type Guest = {
  id: string;
  name: string;
  side: Side;
  diet: string | null;
  food_needs: string[];
  access_needs: string[];
  staff_note: string | null;
  origin: "staff" | "household";
};
export type Household = {
  id: string;
  name: string;
  default_side: Side;
  preferred_language: string;
  preferred_channel: string | null;
  home_city: string | null;
  guests: Guest[];
  contacts: Contact[];
  warnings: string[];
  removed?: boolean;
};
export type Contact = {
  id: string;
  kind: "phone" | "email" | "postal";
  value: string | null;
  apps: string[];
  address_lines: string | null;
  city: string | null;
  pin: string | null;
  owner_guest_id: string | null;
  shared_with: { id: string; name: string }[];
};
type Row = Omit<Household, "guests" | "contacts"> & { guest_count: number; sides: Record<Side, number> };
type Side = "bride" | "groom";

const HOUSEHOLD_LABELS = { name: "Household name", default_side: "Default Side", preferred_language: "Preferred Language", preferred_channel: "Preferred Channel", home_city: "Home city" };

/** The Household fields, shared by the add and edit forms. */
type Fields = { name: string; default_side: string; preferred_language: string; preferred_channel: string; home_city: string };
function HouseholdFields({ fields, set }: { fields: Fields; set: (f: Fields) => void }) {
  return (
    <>
      <label className={label}>
        Household name
        <input value={fields.name} onChange={(e) => set({ ...fields, name: e.target.value })} required maxLength={200} placeholder="e.g. Rao family, Mysuru" className={input} />
      </label>
      <Select text="Default Side" value={fields.default_side} onChange={(v) => set({ ...fields, default_side: v })} options={SIDE_LABELS} />
      <Select text="Preferred Language" value={fields.preferred_language} onChange={(v) => set({ ...fields, preferred_language: v })} options={LANGUAGE_LABELS} />
      <Select text="Preferred Channel" value={fields.preferred_channel} onChange={(v) => set({ ...fields, preferred_channel: v })} options={CHANNEL_LABELS} blank="Not chosen yet" />
      <label className={label}>
        Home city
        <input value={fields.home_city} onChange={(e) => set({ ...fields, home_city: e.target.value })} maxLength={100} className={input} />
      </label>
    </>
  );
}

const bodyOf = (f: Fields) => ({ ...f, preferred_channel: f.preferred_channel || null, home_city: f.home_city.trim() || null });

function AddHousehold({ onCancel }: { onCancel: () => void }) {
  const [fields, setFields] = useState<Fields>({ name: "", default_side: "groom", preferred_language: "en", preferred_channel: "", home_city: "" });
  const [guests, setGuests] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      const names = guests.split("\n").map((n) => n.trim()).filter(Boolean);
      const response = await apiFetch("/households", { method: "POST", body: JSON.stringify({ ...bodyOf(fields), guests: names.map((name) => ({ name })) }) });
      if (response.ok) navigate(`/households/${(await response.json()).id}`);
      else setProblem(await problemOf(response, HOUSEHOLD_LABELS));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} aria-label="Add a Household" className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <h2 className="text-lg font-semibold text-stone-900">Add a Household</h2>
      <HouseholdFields fields={fields} set={setFields} />
      <label className={label}>
        Guests (one name per line)
        <textarea value={guests} onChange={(e) => setGuests(e.target.value)} rows={4} className={input} />
      </label>
      <p className="text-sm text-stone-500">Guests start on the Household's default Side. You can change a Guest's Side afterwards.</p>
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className={`${primary} flex-1`}>Save Household</button>
        <button type="button" onClick={onCancel} className={secondary}>Cancel</button>
      </div>
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </form>
  );
}

const PAGE = 50;

/** The list at /households. */
export function Households() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [total, setTotal] = useState(0);
  const [refused, setRefused] = useState(false);
  const [q, setQ] = useState("");
  const [side, setSide] = useState("");
  const [language, setLanguage] = useState("");
  const [unreachable, setUnreachable] = useState(false);
  const [adding, setAdding] = useState(false);

  const load = useCallback(async (offset: number, live: () => boolean = () => true) => {
    const params = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
    if (q.trim()) params.set("q", q.trim());
    if (side) params.set("side", side);
    if (language) params.set("language", language);
    if (unreachable) params.set("unreachable", "true");
    const response = await apiFetch(`/households?${params}`);
    if (!live()) return;
    if (response.status === 403) return setRefused(true);
    if (!response.ok) return;
    const body = await response.json();
    setTotal(body.total);
    setRows((before) => (offset === 0 ? body.households : [...(before ?? []), ...body.households]));
  }, [q, side, language, unreachable]);

  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => load(0, () => live).catch(() => undefined), 250);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [load]);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/" className="text-sm text-rose-700">← Home</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Households</h1>
        {rows && <p className="mt-1 text-sm text-stone-500">{total === 1 ? "1 Household" : `${total} Households`}</p>}
      </header>

      {refused ? (
        <NoPermission />
      ) : (
        <>
          {adding ? <AddHousehold onCancel={() => setAdding(false)} /> : (
            <button type="button" onClick={() => setAdding(true)} className={primary}>Add a Household</button>
          )}

          <section aria-label="Find a Household" className="flex flex-col gap-3">
            <label className={label}>
              Search Households
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, phone or email" className={input} />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <Select text="Side" value={side} onChange={setSide} options={SIDE_LABELS} blank="Any" />
              <Select text="Language" value={language} onChange={setLanguage} options={LANGUAGE_LABELS} blank="Any" />
            </div>
            <label className="flex items-center gap-2 text-sm text-stone-700">
              <input type="checkbox" checked={unreachable} onChange={(e) => setUnreachable(e.target.checked)} className="h-5 w-5 accent-rose-700" />
              Only those that can't be reached
            </label>
          </section>

          {rows && rows.length === 0 && <p className="text-base text-stone-600">No Households match.</p>}
          <ul aria-label="Households" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm empty:hidden">
            {(rows ?? []).map((h) => (
              <li key={h.id} data-testid="household">
                <Link to={`/households/${h.id}`} className="flex flex-col gap-1 px-4 py-3">
                  <span className="flex items-start justify-between gap-2">
                    <span className="text-base font-medium text-stone-900">{h.name}</span>
                    {h.warnings.includes("unreachable_on_preferred_channel") && (
                      <span className="shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">Can't be reached</span>
                    )}
                  </span>
                  <span className="text-sm text-stone-600">
                    {h.guest_count === 1 ? "1 Guest" : `${h.guest_count} Guests`}
                    {h.sides.bride > 0 && ` · Bride's ${h.sides.bride}`}
                    {h.sides.groom > 0 && ` · Groom's ${h.sides.groom}`}
                  </span>
                  <span className="text-sm text-stone-500">
                    {[h.home_city, h.preferred_channel ? CHANNEL_LABELS[h.preferred_channel] : "No Channel yet", LANGUAGE_LABELS[h.preferred_language]].filter(Boolean).join(" · ")}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          {rows && rows.length < total && (
            <button type="button" onClick={() => load(rows.length)} className={secondary}>Show more</button>
          )}
        </>
      )}
    </main>
  );
}

function EditHousehold({ household, onSaved, onCancel }: { household: Household; onSaved: (h: Household) => void; onCancel: () => void }) {
  const [fields, setFields] = useState<Fields>({
    name: household.name,
    default_side: household.default_side,
    preferred_language: household.preferred_language,
    preferred_channel: household.preferred_channel ?? "",
    home_city: household.home_city ?? "",
  });
  const [how, setHow] = useState("app");
  const [problem, setProblem] = useState("");

  async function save(event: React.FormEvent) {
    event.preventDefault();
    const response = await apiFetch(`/households/${household.id}`, { method: "PATCH", body: JSON.stringify({ ...bodyOf(fields), how }) });
    if (response.ok) onSaved(await response.json());
    else setProblem(await problemOf(response, HOUSEHOLD_LABELS));
  }

  return (
    <form onSubmit={save} aria-label="Edit Household" className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <HouseholdFields fields={fields} set={setFields} />
      <p className="text-sm text-stone-500">Changing the default Side changes only Guests added from now on.</p>
      <Select text="How were these details given?" value={how} onChange={setHow} options={HOW_LABELS} />
      <div className="flex gap-2">
        <button type="submit" className={`${primary} flex-1`}>Save changes</button>
        <button type="button" onClick={onCancel} className={secondary}>Cancel</button>
      </div>
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </form>
  );
}

function AddGuest({ household, onAdded }: { household: Household; onAdded: (h: Household) => void }) {
  const [name, setName] = useState("");
  const [side, setSide] = useState<string>(household.default_side);
  const [how, setHow] = useState("app");
  const [problem, setProblem] = useState("");

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setProblem("");
    const response = await apiFetch(`/households/${household.id}/guests`, { method: "POST", body: JSON.stringify({ name, side, how }) });
    if (response.ok) {
      setName("");
      onAdded(await response.json());
    } else setProblem(await problemOf(response, { name: "Guest name", side: "Guest's Side" }));
  }

  return (
    <form onSubmit={add} aria-label="Add a Guest" className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <h3 className="text-base font-semibold text-stone-900">Add a Guest</h3>
      <label className={label}>
        Guest name
        <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} className={input} />
      </label>
      <Select text="Guest's Side" value={side} onChange={setSide} options={SIDE_LABELS} />
      <Select text="How was this given?" value={how} onChange={setHow} options={HOW_LABELS} />
      <button type="submit" className={primary}>Add Guest</button>
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </form>
  );
}

function GuestRow({ household, guest, onChanged }: { household: Household; guest: Guest; onChanged: (h: Household) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(guest.name);
  const [side, setSide] = useState<string>(guest.side);
  const [how, setHow] = useState("app");
  const [problem, setProblem] = useState("");

  async function save(event: React.FormEvent) {
    event.preventDefault();
    const response = await apiFetch(`/households/${household.id}/guests/${guest.id}`, { method: "PATCH", body: JSON.stringify({ name, side, how }) });
    if (response.ok) {
      setOpen(false);
      onChanged(await response.json());
    } else setProblem(await problemOf(response, { name: "Guest name", side: "Guest's Side", body: "This edit" }));
  }

  return (
    <li data-testid="guest" className="flex flex-col gap-2 px-4 py-3">
      <p className="flex items-center justify-between gap-3">
        <span className="text-base font-medium text-stone-900">{guest.name}</span>
        <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${guest.side === "bride" ? "bg-rose-50 text-rose-700" : "bg-amber-50 text-amber-800"}`}>{SIDE_LABELS[guest.side]}</span>
      </p>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-label={`Edit ${guest.name}`} className="self-start text-sm font-medium text-rose-700">
        Edit
      </button>
      {open && (
        <form onSubmit={save} aria-label={`Edit ${guest.name}`} className="flex flex-col gap-3 rounded-lg bg-stone-50 p-3">
          <label className={label}>
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} className={input} />
          </label>
          <Select text="Side" value={side} onChange={setSide} options={SIDE_LABELS} />
          <Select text="How was this given?" value={how} onChange={setHow} options={HOW_LABELS} />
          <button type="submit" className={primary}>Save</button>
          {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
        </form>
      )}
    </li>
  );
}

/** One Household at /households/<id>. */
export function HouseholdDetail({ id }: { id: string }) {
  const [household, setHousehold] = useState<Household | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "refused" | "missing">("loading");
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [problem, setProblem] = useState("");

  async function remove() {
    setProblem("");
    const response = await apiFetch(`/households/${id}/remove`, { method: "POST", body: JSON.stringify({ how: "app" }) });
    if (response.ok) navigate("/households");
    else setProblem(await problemOf(response));
  }

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/households/${id}`);
      if (!live) return;
      if (response.status === 403) return setState("refused");
      if (!response.ok) return setState("missing");
      setHousehold(await response.json());
      setState("ready");
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id]);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/households" className="text-sm text-rose-700">← Households</Link>
        <h1 className="mt-1 break-words text-2xl font-semibold text-stone-900">{household?.name ?? (state === "missing" ? "Not found" : "…")}</h1>
      </header>

      {state === "refused" && <NoPermission />}
      {state === "missing" && <p role="alert" className="text-base text-stone-700">That Household isn't there. It may have been removed.</p>}
      {household && (
        <>
          {household.warnings.includes("unreachable_on_preferred_channel") && household.preferred_channel && (
            <p role="status" className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
              Can't be reached by {CHANNEL_LABELS[household.preferred_channel]}: {CHANNEL_NEEDS[household.preferred_channel]}, or change the Preferred Channel.
            </p>
          )}
          {editing ? (
            <EditHousehold household={household} onSaved={(h) => { setHousehold(h); setEditing(false); }} onCancel={() => setEditing(false)} />
          ) : (
            <section aria-label="Household" className="flex flex-col gap-3">
              <dl className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
                <Detail term="Default Side">{SIDE_LABELS[household.default_side]}</Detail>
                <Detail term="Preferred Language">{LANGUAGE_LABELS[household.preferred_language]}</Detail>
                <Detail term="Preferred Channel">{household.preferred_channel ? CHANNEL_LABELS[household.preferred_channel] : "Not chosen yet"}</Detail>
                <Detail term="Home city" testId="household-city">{household.home_city ?? "Not given"}</Detail>
              </dl>
              <button type="button" onClick={() => setEditing(true)} className={secondary}>Edit Household</button>
            </section>
          )}

          <section aria-labelledby="guests-heading" className="flex flex-col gap-3">
            <h2 id="guests-heading" className="text-lg font-semibold text-stone-900">
              Guests <span className="text-sm font-normal text-stone-500">{household.guests.length}</span>
            </h2>
            {household.guests.length === 0 ? (
              <p className="text-base text-stone-600">No Guests listed yet.</p>
            ) : (
              <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
                {household.guests.map((g) => (
                  <GuestRow key={`${g.id}-${g.name}-${g.side}`} household={household} guest={g} onChanged={setHousehold} />
                ))}
              </ul>
            )}
            <AddGuest key={household.default_side} household={household} onAdded={setHousehold} />
          </section>

          <HouseholdContacts household={household} onChanged={setHousehold} />

          <section aria-label="History and removal" className="flex flex-col gap-3">
            <Link to={`/households/${household.id}/history`} className={`${secondary} text-center`}>Household history</Link>
            {removing ? (
              <div className="flex flex-col gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4">
                <p className="text-sm text-stone-800">Remove this Household? It disappears from lists and can't be changed. Its history is kept.</p>
                <button type="button" onClick={remove} className={primary}>Yes, remove {household.name}</button>
                <button type="button" onClick={() => setRemoving(false)} className={secondary}>Keep it</button>
              </div>
            ) : (
              <button type="button" onClick={() => setRemoving(true)} className="self-start text-sm font-medium text-rose-700">Remove Household</button>
            )}
            {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
          </section>
        </>
      )}
    </main>
  );
}

function Detail({ term, testId, children }: { term: string; testId?: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-3">
      <dt className="text-sm text-stone-500">{term}</dt>
      <dd data-testid={testId} className="break-words text-right text-base font-medium text-stone-900">{children}</dd>
    </div>
  );
}
