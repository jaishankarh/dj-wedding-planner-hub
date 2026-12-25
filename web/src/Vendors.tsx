import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { Page, card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// Vendors and Vehicle Types (Spec 6.1, #306): two Setup sections for Manage Setup holders. Rows are
// deactivated, never deleted. The usual price per trip shows and is typed only for holders of View Costs.

const VENDOR_KINDS: [string, string][] = [
  ["caterer", "Caterer"], ["event_organizer", "Event organizer"], ["decorator", "Decorator"],
  ["hotel", "Hotel"], ["cab_agency", "Cab agency"], ["other", "Other"],
];
const KIND_TEXT = Object.fromEntries(VENDOR_KINDS);
const PROBLEMS: Record<string, string> = {
  seats_below_one: "A vehicle needs at least 1 seat.",
  wheelchair_needs_step_free: "A wheelchair-ready vehicle must also be step-free.",
  price_needs_view_costs: "Only people who can see costs may set a price.",
  invalid_request: "Check the fields, then try again.",
  not_found: "That one isn't there any more.",
  linked_items: "A Headcount Item of that Ceremony is still linked to this Vendor. Change the Item's Vendor first.",
};
const problem = (code?: string) => PROBLEMS[code ?? ""] ?? "That didn't work. Try again.";

type Cities = { cities: string[]; all_cities: boolean };
type Vendor = Cities & { id: string; name: string; kind: string; contact_phone: string | null; contact_email: string | null; note: string | null; active: boolean; ceremony_ids: string[] };
type VehicleType = Cities & { id: string; name: string; seats: number; usual_price_per_trip?: number | null; step_free: boolean; wheelchair_ready: boolean; active: boolean };

const citiesText = (c: Cities) => (c.all_cities ? "All cities" : c.cities.length ? c.cities.join(", ") : "No city yet");
const splitCities = (text: string) => text.split(",").map((s) => s.trim()).filter(Boolean);

function useRows<T>(path: string, key: string) {
  const [rows, setRows] = useState<T[] | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true;
    apiFetch(path)
      .then(async (r) => (live && r.ok ? setRows((await r.json())[key]) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [path, key, version]);
  return { rows, reload: () => setVersion((v) => v + 1) };
}

function Gate({ children }: { children: (costs: boolean) => React.ReactNode }) {
  const access = useMyAccess();
  if (!access) return null;
  if (!access.permissions.includes("manage_setup")) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  return <>{children(access.permissions.includes("view_costs"))}</>;
}

function CitiesFields({ text, all, onText, onAll }: { text: string; all: boolean; onText: (v: string) => void; onAll: (v: boolean) => void }) {
  return (
    <>
      <label className="flex items-center gap-2 text-sm font-medium text-stone-700">
        <input type="checkbox" checked={all} onChange={(e) => onAll(e.target.checked)} /> All cities
      </label>
      {!all && (
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Cities (separate with commas)
          <input className={input} value={text} onChange={(e) => onText(e.target.value)} />
        </label>
      )}
    </>
  );
}

async function send(path: string, method: string, body: unknown): Promise<{ ok: true } | { ok: false; error: string }> {
  const response = await apiFetch(path, { method, body: JSON.stringify(body) });
  if (response.ok) return { ok: true };
  const answer = await response.json().catch(() => ({}));
  return { ok: false, error: problem(answer.error) };
}

// ---- Vendors -------------------------------------------------------------------------------------

export function Vendors() {
  return <Gate>{() => <VendorsList />}</Gate>;
}

function VendorsList() {
  const { rows, reload } = useRows<Vendor>("/vendors", "vendors");
  const [open, setOpen] = useState<string | null>(null);
  const programme = useRows<{ id: string; name: string }>("/ceremonies", "ceremonies").rows ?? [];
  const [serving, setServing] = useState<string | null>(null);
  return (
    <Page eyebrow="Setup" title="Vendors" back={{ to: "/setup", label: "Setup" }}>
      <section className={card} aria-label="Add a vendor">
        {open === "new" ? <VendorForm onDone={() => { setOpen(null); reload(); }} onCancel={() => setOpen(null)} /> : (
          <button type="button" onClick={() => setOpen("new")} className={secondary}>Add a vendor</button>
        )}
      </section>
      {rows && rows.length === 0 && <p className="text-sm text-stone-500">No Vendors yet.</p>}
      <ul className="flex flex-col gap-3">
        {(rows ?? []).map((v) => (
          <li key={v.id} data-testid="vendor" className={`${card} ${v.active ? "" : "opacity-70"}`}>
            <div className="flex items-start justify-between gap-3">
              <div className="flex flex-col gap-1">
                <span className="text-base font-semibold text-stone-900">{v.name}</span>
                <span className="text-sm text-stone-600">{KIND_TEXT[v.kind]} · {citiesText(v)}</span>
                {v.contact_phone && <span className="text-sm text-stone-500">{v.contact_phone}</span>}
                {v.contact_email && <span className="text-sm text-stone-500">{v.contact_email}</span>}
                {v.note && <span className="text-sm text-stone-500">{v.note}</span>}
                {(v.ceremony_ids?.length ?? 0) > 0 && (
                  <span className="text-sm text-stone-600">Serves: {programme.filter((c) => v.ceremony_ids.includes(c.id)).map((c) => c.name).join(", ")}</span>
                )}
              </div>
              {!v.active && <span className="shrink-0 rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">Inactive</span>}
            </div>
            {open === v.id ? (
              <VendorForm vendor={v} onDone={() => { setOpen(null); reload(); }} onCancel={() => setOpen(null)} />
            ) : (
              <button type="button" aria-label={`Edit ${v.name}`} onClick={() => setOpen(v.id)} className={secondary}>Edit</button>
            )}
            {serving === v.id ? (
              <ServesForm vendor={v} programme={programme} onDone={() => { setServing(null); reload(); }} onCancel={() => setServing(null)} />
            ) : (
              <button type="button" aria-label={`Ceremonies for ${v.name}`} onClick={() => setServing(v.id)} className={secondary}>Ceremonies served</button>
            )}
          </li>
        ))}
      </ul>
    </Page>
  );
}

function VendorForm({ vendor, onDone, onCancel }: { vendor?: Vendor; onDone: () => void; onCancel: () => void }) {
  const [name, setName] = useState(vendor?.name ?? "");
  const [kind, setKind] = useState(vendor?.kind ?? "caterer");
  const [cities, setCities] = useState(vendor?.cities.join(", ") ?? "");
  const [all, setAll] = useState(vendor?.all_cities ?? false);
  const [phone, setPhone] = useState(vendor?.contact_phone ?? "");
  const [email, setEmail] = useState(vendor?.contact_email ?? "");
  const [note, setNote] = useState(vendor?.note ?? "");
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const body = { name, kind, all_cities: all, cities: all ? [] : splitCities(cities), contact_phone: phone.trim() || null, contact_email: email.trim() || null, note: note.trim() || null };
    const done = await send(vendor ? `/vendors/${vendor.id}` : "/vendors", vendor ? "PATCH" : "POST", body);
    if (done.ok) onDone();
    else setError(done.error);
  }
  async function toggle() {
    const done = await send(`/vendors/${vendor!.id}`, "PATCH", { active: !vendor!.active });
    if (done.ok) onDone();
    else setError(done.error);
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Name
        <input className={input} value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Kind
        <select className={input} value={kind} onChange={(e) => setKind(e.target.value)}>
          {VENDOR_KINDS.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
        </select>
      </label>
      <CitiesFields text={cities} all={all} onText={setCities} onAll={setAll} />
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Contact phone
        <input className={input} type="tel" value={phone} maxLength={40} onChange={(e) => setPhone(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Contact email
        <input className={input} type="email" value={email} maxLength={200} onChange={(e) => setEmail(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Note
        <textarea className={input} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} />
      </label>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <button type="submit" className={primary}>{vendor ? "Save" : "Add vendor"}</button>
      {vendor && <button type="button" onClick={toggle} className={secondary}>{vendor.active ? "Deactivate" : "Reactivate"}</button>}
      <button type="button" onClick={onCancel} className={secondary}>Cancel</button>
    </form>
  );
}

/** Which Ceremonies this Vendor serves (Spec 6c.1, #325); Headcount Items link only to these. */
function ServesForm({ vendor, programme, onDone, onCancel }: { vendor: Vendor; programme: { id: string; name: string }[]; onDone: () => void; onCancel: () => void }) {
  const [chosen, setChosen] = useState<string[]>(vendor.ceremony_ids ?? []);
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const ceremony_ids = programme.filter((c) => chosen.includes(c.id)).map((c) => c.id);
    const done = await send(`/vendors/${vendor.id}/ceremonies`, "PUT", { ceremony_ids });
    if (done.ok) onDone();
    else setError(done.error);
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-sm font-semibold text-stone-800">Ceremonies served</legend>
        {programme.map((c) => (
          <label key={c.id} className="flex items-center gap-3 text-base text-stone-900">
            <input type="checkbox" checked={chosen.includes(c.id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, c.id] : chosen.filter((i) => i !== c.id))} />
            {c.name}
          </label>
        ))}
      </fieldset>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <button type="submit" className={primary}>Save Ceremonies</button>
      <button type="button" onClick={onCancel} className={secondary}>Cancel</button>
    </form>
  );
}

// ---- Vehicle Types -------------------------------------------------------------------------------

export function VehicleTypes() {
  return <Gate>{(costs) => <VehicleTypesList costs={costs} />}</Gate>;
}

function VehicleTypesList({ costs }: { costs: boolean }) {
  const { rows, reload } = useRows<VehicleType>("/vehicle-types", "vehicle_types");
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Page eyebrow="Setup" title="Vehicle Types" back={{ to: "/setup", label: "Setup" }}>
      <section className={card} aria-label="Add a vehicle type">
        {open === "new" ? <VehicleForm costs={costs} onDone={() => { setOpen(null); reload(); }} onCancel={() => setOpen(null)} /> : (
          <button type="button" onClick={() => setOpen("new")} className={secondary}>Add a vehicle type</button>
        )}
      </section>
      {rows && rows.length === 0 && <p className="text-sm text-stone-500">No Vehicle Types yet.</p>}
      <ul className="flex flex-col gap-3">
        {(rows ?? []).map((v) => (
          <li key={v.id} data-testid="vehicle-type" className={`${card} ${v.active ? "" : "opacity-70"}`}>
            <div className="flex items-start justify-between gap-3">
              <div className="flex flex-col gap-1">
                <span className="text-base font-semibold text-stone-900">{v.name}</span>
                <span className="text-sm text-stone-600">{v.seats} seats · {citiesText(v)}</span>
                <span className="text-sm text-stone-500">{[v.step_free && "Step-free", v.wheelchair_ready && "Wheelchair-ready"].filter(Boolean).join(" · ") || "No step-free access"}</span>
                {costs && v.usual_price_per_trip != null && <span className="text-sm text-stone-500">Usual price ₹{v.usual_price_per_trip.toLocaleString("en-IN")} per trip</span>}
              </div>
              {!v.active && <span className="shrink-0 rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">Inactive</span>}
            </div>
            {open === v.id ? (
              <VehicleForm vehicle={v} costs={costs} onDone={() => { setOpen(null); reload(); }} onCancel={() => setOpen(null)} />
            ) : (
              <button type="button" aria-label={`Edit ${v.name}`} onClick={() => setOpen(v.id)} className={secondary}>Edit</button>
            )}
          </li>
        ))}
      </ul>
    </Page>
  );
}

function VehicleForm({ vehicle, costs, onDone, onCancel }: { vehicle?: VehicleType; costs: boolean; onDone: () => void; onCancel: () => void }) {
  const [name, setName] = useState(vehicle?.name ?? "");
  const [seats, setSeats] = useState(String(vehicle?.seats ?? ""));
  const [price, setPrice] = useState(vehicle?.usual_price_per_trip != null ? String(vehicle.usual_price_per_trip) : "");
  const [stepFree, setStepFree] = useState(vehicle?.step_free ?? false);
  const [wheelchair, setWheelchair] = useState(vehicle?.wheelchair_ready ?? false);
  const [cities, setCities] = useState(vehicle?.cities.join(", ") ?? "");
  const [all, setAll] = useState(vehicle?.all_cities ?? false);
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const body: Record<string, unknown> = {
      name, seats: /^\d+$/.test(seats.trim()) ? Number(seats) : seats, step_free: stepFree, wheelchair_ready: wheelchair, all_cities: all, cities: all ? [] : splitCities(cities),
    };
    if (costs) body.usual_price_per_trip = price.trim() === "" ? null : /^\d+$/.test(price.trim()) ? Number(price) : price;
    const done = await send(vehicle ? `/vehicle-types/${vehicle.id}` : "/vehicle-types", vehicle ? "PATCH" : "POST", body);
    if (done.ok) onDone();
    else setError(done.error);
  }
  async function toggle() {
    const done = await send(`/vehicle-types/${vehicle!.id}`, "PATCH", { active: !vehicle!.active });
    if (done.ok) onDone();
    else setError(done.error);
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Name
        <input className={input} value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Seats
        <input className={input} inputMode="numeric" value={seats} onChange={(e) => setSeats(e.target.value)} />
      </label>
      {costs && (
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Usual price per trip (₹)
          <input className={input} inputMode="numeric" value={price} onChange={(e) => setPrice(e.target.value)} />
        </label>
      )}
      <label className="flex items-center gap-2 text-sm font-medium text-stone-700">
        <input type="checkbox" checked={stepFree} onChange={(e) => { setStepFree(e.target.checked); if (!e.target.checked) setWheelchair(false); }} /> Step-free
      </label>
      <label className="flex items-center gap-2 text-sm font-medium text-stone-700">
        <input type="checkbox" checked={wheelchair} onChange={(e) => { setWheelchair(e.target.checked); if (e.target.checked) setStepFree(true); }} /> Wheelchair-ready
      </label>
      <CitiesFields text={cities} all={all} onText={setCities} onAll={setAll} />
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <button type="submit" className={primary}>{vehicle ? "Save" : "Add vehicle type"}</button>
      {vehicle && <button type="button" onClick={toggle} className={secondary}>{vehicle.active ? "Deactivate" : "Reactivate"}</button>}
      <button type="button" onClick={onCancel} className={secondary}>Cancel</button>
    </form>
  );
}
