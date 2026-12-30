import { RsvpPanel } from "./RsvpPanel";
import { useCallback, useEffect, useId, useState } from "react";
import { apiFetch } from "./api";
import { ChangeProposer } from "./CirclesAdmin";
import { ContactCorrections } from "./ContactCorrections";
import { HealthNoteActions } from "./HealthNoteActions";
import { HouseholdInvitations } from "./HouseholdInvitations";
import { HouseholdContacts } from "./HouseholdContacts";
import { HouseholdLinks } from "./HouseholdLinks";
import { InvitationSending } from "./dispatch/InvitationSending";
import { BounceBadge, INVITATION_STATUS_LABELS, StatusBadge, type BounceState, type InvitationStatus } from "./dispatch/status";
import {
  ACCESS_NEED_LABELS, AGE_GROUP_LABELS, CHANNEL_LABELS, CHANNEL_NEEDS, DIET_LABELS, FOOD_NEED_LABELS, formatLocation, HOW_LABELS, LANGUAGE_LABELS, mapsUrl,
  problemOf, SIDE_LABELS,
} from "./householdLabels";
import { input, label, Link, primary, secondary, Select } from "./householdUi";
import { NoPermission } from "./NoPermission";
import { navigate } from "./router";
import { useMyAccess } from "./useMyAccess";

// Households (Spec 2.1, #134): the list with search and filters at /households, one Household at
// /households/<id> with its Guests, and the add and edit forms. Staff screen: English only, laid
// out for a 390 px phone. Needs Manage Households; the API decides, this screen shows its answers.
// Contacts, the Preferred Channel warning and Household removal (#136) are on the detail screen
// (Contacts in HouseholdContacts.tsx); the history screen is HouseholdHistory.tsx. Guest details
// (#138): Diet, Food and Access Needs, the Staff Note and who last entered them, on each Guest row
// and in the add and edit forms (GuestDetailFields), and removing a Guest. The Home location (builder,
// 2026-12-20): a pasted Google Maps long link or typed "lat, lng" in the add and edit forms (the API
// parses it; nothing here calls Google), shown on the detail screen as a link that opens Maps.

export type Guest = {
  id: string;
  name: string;
  side: Side;
  diet: string | null;
  food_needs: string[];
  access_needs: string[];
  staff_note: string | null;
  birth_date?: string | null;
  stated_age?: number | null;
  age_group?: string;
  origin: "staff" | "household";
  details_entered?: { by: { id: string; name: string } | null; how: string | null; at: string | null };
};
export type Household = {
  id: string;
  name: string;
  default_side: Side;
  preferred_language: string;
  preferred_channel: string | null;
  home_city: string | null;
  home_location?: { lat: number; lng: number } | null;
  guests: Guest[];
  contacts: Contact[];
  warnings: string[];
  removed?: boolean;
  proposer?: { id: string; name: string } | null;
};
export type Contact = {
  bounce_state?: BounceState;
  id: string;
  kind: "phone" | "email" | "postal";
  value: string | null;
  apps: string[];
  address_lines: string | null;
  city: string | null;
  postal_code: string | null;
  country: string | null;
  owner_guest_id: string | null;
  shared_with: { id: string; name: string }[];
};
type Row = Omit<Household, "guests" | "contacts" | "home_location"> & { guest_count: number; sides: Record<Side, number>; invitation_status?: InvitationStatus; bouncing_email?: boolean };
type Side = "bride" | "groom";

const HOUSEHOLD_LABELS = { name: "Household name", default_side: "Default Side", preferred_language: "Preferred Language", preferred_channel: "Preferred Channel", home_city: "Home city", home_location: "Home location" };

/** The Household fields, shared by the add and edit forms. */
type Fields = { name: string; default_side: string; preferred_language: string; preferred_channel: string; home_city: string; home_location: string };
function HouseholdFields({ fields, set }: { fields: Fields; set: (f: Fields) => void }) {
  const hint = useId();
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
      <div className="flex flex-col gap-1">
        <label className={label}>
          Home location
          <input value={fields.home_location} onChange={(e) => set({ ...fields, home_location: e.target.value })} maxLength={2000} inputMode="url" aria-describedby={hint} placeholder="Maps link or 12.9716, 77.5946" className={input} />
        </label>
        <p id={hint} className="text-xs text-stone-500">
          Optional. In Google Maps, drop a pin on the home and paste the long link from the address bar, or its coordinates. Short maps.app.goo.gl links can't be read. Empty it to clear.
        </p>
      </div>
    </>
  );
}

const bodyOf = (f: Fields) => ({
  ...f, preferred_channel: f.preferred_channel || null, home_city: f.home_city.trim() || null, home_location: f.home_location.trim() || null,
});

function AddHousehold({ onCancel }: { onCancel: () => void }) {
  const [fields, setFields] = useState<Fields>({ name: "", default_side: "groom", preferred_language: "en", preferred_channel: "", home_city: "", home_location: "" });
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
  const [overCap, setOverCap] = useState(false);
  const [notInvited, setNotInvited] = useState(false);
  const [invitationStatus, setInvitationStatus] = useState("");
  const [adding, setAdding] = useState(false);
  const permissions = useMyAccess()?.permissions ?? [];
  const mayImport = permissions.includes("import_households");
  const maySend = permissions.includes("send_to_circle");

  const load = useCallback(async (offset: number, live: () => boolean = () => true) => {
    const params = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
    if (q.trim()) params.set("q", q.trim());
    if (side) params.set("side", side);
    if (language) params.set("language", language);
    if (unreachable) params.set("unreachable", "true");
    if (overCap) params.set("over_cap", "true");
    if (notInvited) params.set("not_invited", "true");
    if (invitationStatus) params.set("invitation_status", invitationStatus);
    const response = await apiFetch(`/households?${params}`);
    if (!live()) return;
    if (response.status === 403) return setRefused(true);
    if (!response.ok) return;
    const body = await response.json();
    setTotal(body.total);
    setRows((before) => (offset === 0 ? body.households : [...(before ?? []), ...body.households]));
  }, [q, side, language, unreachable, overCap, notInvited, invitationStatus]);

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
          {mayImport && !adding && <Link to="/imports" className={`${secondary} text-center`}>Import a guest list</Link>}
          {maySend && !adding && <Link to="/send-run" className={`${secondary} text-center`}>Start a Send Run</Link>}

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
            <label className="flex items-center gap-2 text-sm text-stone-700">
              <input type="checkbox" checked={overCap} onChange={(e) => setOverCap(e.target.checked)} className="h-5 w-5 accent-rose-700" />
              Only those over the Size Cap
            </label>
            <label className="flex items-center gap-2 text-sm text-stone-700">
              <input type="checkbox" checked={notInvited} onChange={(e) => setNotInvited(e.target.checked)} className="h-5 w-5 accent-rose-700" />
              Only those not invited to any Ceremony
            </label>
            {maySend && (
              <Select text="Invitation status" value={invitationStatus} onChange={setInvitationStatus} options={INVITATION_STATUS_LABELS} blank="Any" />
            )}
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
                    {h.warnings.includes("over_size_cap") && (
                      <span className="shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">Over the Size Cap</span>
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
                  {h.proposer && <span className="text-sm text-stone-500" data-testid="household-proposer">Proposer: {h.proposer.name}</span>}
                  {h.invitation_status && <StatusBadge status={h.invitation_status} />}
                  {h.bouncing_email && <BounceBadge>Email skipped</BounceBadge>}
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
    home_location: household.home_location ? formatLocation(household.home_location) : "",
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

function AddGuest({ household, onAdded, canEnter }: { household: Household; onAdded: (h: Household) => void; canEnter: boolean }) {
  const [ages, setAges] = useState<Ages>(NO_AGES);
  const [name, setName] = useState("");
  const [side, setSide] = useState<string>(household.default_side);
  const [details, setDetails] = useState<Details>(NO_DETAILS);
  const [how, setHow] = useState("app");
  const [problem, setProblem] = useState("");

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setProblem("");
    const response = await apiFetch(`/households/${household.id}/guests`, { method: "POST", body: JSON.stringify({ name, side, ...detailsBody(details), ...(canEnter ? agesBody(ages) : {}), how }) });
    if (response.ok) {
      setName("");
      setAges(NO_AGES);
      setDetails(NO_DETAILS);
      onAdded(await response.json());
    } else setProblem(await problemOf(response, GUEST_LABELS));
  }

  return (
    <form onSubmit={add} aria-label="Add a Guest" className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <h3 className="text-base font-semibold text-stone-900">Add a Guest</h3>
      <label className={label}>
        Guest name
        <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} className={input} />
      </label>
      <Select text="Guest's Side" value={side} onChange={setSide} options={SIDE_LABELS} />
      <AgeFields ages={ages} set={setAges} canEnter={canEnter} />
      <GuestDetailFields details={details} set={setDetails} />
      <Select text="How was this given?" value={how} onChange={setHow} options={HOW_LABELS} />
      <button type="submit" className={primary}>Add Guest</button>
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </form>
  );
}

type Details = { diet: string; food_needs: string[]; access_needs: string[]; staff_note: string };
const NO_DETAILS: Details = { diet: "", food_needs: [], access_needs: [], staff_note: "" };
type Ages = { birth_date: string; stated_age: string };
const NO_AGES: Ages = { birth_date: "", stated_age: "" };
const agesOf = (g: Guest): Ages => ({ birth_date: g.birth_date ?? "", stated_age: g.stated_age == null ? "" : String(g.stated_age) });

/** The ages as the API takes them (only with Enter RSVPs): one of the two, the other cleared. */
function agesBody(a: Ages) {
  return a.birth_date ? { birth_date: a.birth_date, stated_age: null } : { birth_date: null, stated_age: a.stated_age === "" ? null : Number(a.stated_age) };
}

function AgeFields({ ages, set, canEnter }: { ages: Ages; set: (a: Ages) => void; canEnter: boolean }) {
  const hint = useId();
  return (
    <div className="flex flex-col gap-2">
      <label className={label}>
        Birth date
        <input type="date" value={ages.birth_date} disabled={!canEnter} aria-describedby={hint} className={input}
          onChange={(e) => set({ birth_date: e.target.value, stated_age: "" })} />
      </label>
      <label className={label}>
        or Age in years
        <input type="number" inputMode="numeric" min={0} max={120} value={ages.stated_age} disabled={!canEnter} aria-describedby={hint} className={input}
          onChange={(e) => set({ birth_date: "", stated_age: e.target.value })} />
      </label>
      <p id={hint} className="text-xs text-stone-500">
        {canEnter
          ? "Give a birth date or an age, not both. The age is worked out as of the first Ceremony (today until Ceremonies exist)."
          : "Only people who hold Enter RSVPs can enter or change ages. Ask the Super Admin if you need it."}
      </p>
    </div>
  );
}
const GUEST_LABELS = {
  name: "Guest name", side: "Guest's Side", diet: "Diet", food_needs: "Food Needs", access_needs: "Access Needs",
  staff_note: "Staff Note", body: "This edit", birth_date: "Birth date", stated_age: "Age",
  owner_guest_id: "Contact owner",
};

/** What the API takes: a blank Diet is "not answered" (null), never Veg. */
function detailsBody(d: Details) {
  return { diet: d.diet || null, food_needs: d.food_needs, access_needs: d.access_needs, staff_note: d.staff_note };
}

function Ticks({ legend, options, value, onChange }: { legend: string; options: Record<string, string>; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <fieldset className="flex flex-col gap-1">
      <legend className="text-sm text-stone-600">{legend}</legend>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {Object.entries(options).map(([code, text]) => (
          <label key={code} className="flex items-center gap-2 text-base text-stone-800">
            <input
              type="checkbox"
              checked={value.includes(code)}
              onChange={(e) => onChange(e.target.checked ? [...value, code] : value.filter((v) => v !== code))}
              className="h-5 w-5"
            />
            {text}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Diet, Food Needs, Access Needs and the Staff Note, shared by the add and edit forms. */
function GuestDetailFields({ details, set, locked = false }: { details: Details; set: (d: Details) => void; locked?: boolean }) {
  const hint = useId();
  return (
    <>
      {locked && <p role="status" className="text-sm text-amber-900">A minor's Diet, Food Needs and Access Needs can only be changed by people who hold Enter RSVPs.</p>}
      <fieldset disabled={locked} className="flex flex-col gap-3">
      <Select text="Diet" value={details.diet} onChange={(diet) => set({ ...details, diet })} options={DIET_LABELS} blank="Not answered" />
      <Ticks legend="Food Needs" options={FOOD_NEED_LABELS} value={details.food_needs} onChange={(food_needs) => set({ ...details, food_needs })} />
      <Ticks legend="Access Needs" options={ACCESS_NEED_LABELS} value={details.access_needs} onChange={(access_needs) => set({ ...details, access_needs })} />
      </fieldset>
      <div className="flex flex-col gap-1">
        <label className={label}>
          Staff Note
          <textarea value={details.staff_note} onChange={(e) => set({ ...details, staff_note: e.target.value })} maxLength={200} rows={2} aria-describedby={hint} className={input} />
        </label>
        <p id={hint} className="text-xs text-stone-500">
          For practical arrangements, e.g. travels with a helper. Not for diagnoses or medical details: those belong in a Health Note.
          Only people who manage Households see it. {details.staff_note.length}/200
        </p>
      </div>
    </>
  );
}

function ageText(guest: Guest): string {
  if (guest.birth_date) return `Born ${new Date(`${guest.birth_date}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}`;
  if (guest.stated_age != null) return `Age ${guest.stated_age}`;
  return "Age not given";
}

function summary(guest: Guest): string {
  return [
    guest.diet ? DIET_LABELS[guest.diet] : "Diet not answered",
    ...guest.food_needs.map((n) => FOOD_NEED_LABELS[n] ?? n),
    ...guest.access_needs.map((n) => ACCESS_NEED_LABELS[n] ?? n),
  ].join(" · ");
}

function provenance(guest: Guest): string | null {
  const e = guest.details_entered;
  if (!e || !e.at) return null;
  const when = new Date(e.at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  return `Last entered by ${e.by?.name ?? "seed data"} · ${e.how ? HOW_LABELS[e.how] : "—"} · ${when}`;
}

function GuestRow({ household, guest, onChanged, canEnter, canView }: { household: Household; guest: Guest; onChanged: (h: Household) => void; canEnter: boolean; canView: boolean }) {
  const [open, setOpen] = useState(false);
  const [ages, setAges] = useState<Ages>(agesOf(guest));
  const minorLocked = !canEnter && guest.age_group !== undefined && guest.age_group !== "adult";
  const [name, setName] = useState(guest.name);
  const [side, setSide] = useState<string>(guest.side);
  const [details, setDetails] = useState<Details>({
    diet: guest.diet ?? "", food_needs: guest.food_needs, access_needs: guest.access_needs, staff_note: guest.staff_note ?? "",
  });
  const [how, setHow] = useState("app");
  const [removing, setRemoving] = useState(false);
  const [problem, setProblem] = useState("");

  async function save(event: React.FormEvent) {
    event.preventDefault();
    const response = await apiFetch(`/households/${household.id}/guests/${guest.id}`, {
      method: "PATCH",
      body: JSON.stringify({ name, side, ...(minorLocked ? { staff_note: details.staff_note } : detailsBody(details)), ...(canEnter ? agesBody(ages) : {}), how }),
    });
    if (response.ok) {
      setOpen(false);
      onChanged(await response.json());
    } else setProblem(await problemOf(response, GUEST_LABELS));
  }

  async function remove() {
    setProblem("");
    const response = await apiFetch(`/households/${household.id}/guests/${guest.id}/remove`, { method: "POST", body: JSON.stringify({ how }) });
    if (response.ok) onChanged(await response.json());
    else setProblem(await problemOf(response));
  }

  const entered = provenance(guest);
  return (
    <li data-testid="guest" className="flex flex-col gap-2 px-4 py-3">
      <p className="flex items-center justify-between gap-3">
        <span className="text-base font-medium text-stone-900">{guest.name}</span>
        <span data-testid="age-group" className="ml-auto shrink-0 rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">{AGE_GROUP_LABELS[guest.age_group ?? "adult"]}</span>
        <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${guest.side === "bride" ? "bg-rose-50 text-rose-700" : "bg-amber-50 text-amber-800"}`}>{SIDE_LABELS[guest.side]}</span>
      </p>
      <p className="text-sm text-stone-700">{ageText(guest)}</p>
      <p className="text-sm text-stone-700">{summary(guest)}</p>
      {guest.staff_note && <p className="break-words text-sm text-stone-700">Staff Note: {guest.staff_note}</p>}
      {entered && <p className="text-xs text-stone-500">{entered}</p>}
      <HealthNoteActions guest={guest} guests={household.guests} canEnter={canEnter} canView={canView} />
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
          <AgeFields ages={ages} set={setAges} canEnter={canEnter} />
          <GuestDetailFields details={details} set={setDetails} locked={minorLocked} />
          <Select text="How was this given?" value={how} onChange={setHow} options={HOW_LABELS} />
          <button type="submit" className={primary}>Save</button>
          {removing ? (
            <div className="flex flex-col gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3">
              <p className="text-sm text-stone-800">Remove {guest.name}? They disappear from this Household and its counts. The history is kept.</p>
              <button type="button" onClick={remove} className={primary}>Yes, remove {guest.name}</button>
              <button type="button" onClick={() => setRemoving(false)} className={secondary}>Keep them</button>
            </div>
          ) : (
            <button type="button" onClick={() => setRemoving(true)} className="self-start text-sm font-medium text-rose-700">Remove Guest</button>
          )}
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
  const [canEnter, setCanEnter] = useState(false);
  const [canView, setCanView] = useState(false);
  const [maySend, setMaySend] = useState(false);
  const [links, setLinks] = useState(0);
  const linkMade = useCallback(() => setLinks((n) => n + 1), []);

  async function remove() {
    setProblem("");
    const response = await apiFetch(`/households/${id}/remove`, { method: "POST", body: JSON.stringify({ how: "app" }) });
    if (response.ok) navigate("/households");
    else setProblem(await problemOf(response));
  }

  useEffect(() => {
    let live = true;
    (async () => {
      const access = await apiFetch("/my-access").catch(() => null);
      const mine = access && access.ok ? await access.json().catch(() => ({})) : {};
      if (live) setCanEnter(Array.isArray(mine.permissions) && mine.permissions.includes("enter_rsvps"));
      if (live) setCanView(Array.isArray(mine.permissions) && mine.permissions.includes("view_health_notes"));
      if (live) setMaySend(Array.isArray(mine.permissions) && mine.permissions.includes("send_to_circle"));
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
          {household.warnings.includes("over_size_cap") && (
            <p role="status" className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
              This Household has {household.guests.length} Guests, more than the Size Cap now allows. Nobody is removed, but no more can be added unless a Guest is removed or the Super Admin raises the cap.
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
                <Detail term="Proposer" testId="household-proposer">{household.proposer?.name ?? "Not recorded"}</Detail>
                <Detail term="Home city" testId="household-city">{household.home_city ?? "Not given"}</Detail>
                <Detail term="Home location" testId="household-location">
                  {household.home_location ? (
                    <span className="flex flex-col items-end">
                      <a href={mapsUrl(household.home_location)} target="_blank" rel="noopener noreferrer" className="text-rose-700 underline">
                        Open in Maps ↗
                      </a>
                      <span className="text-xs font-normal text-stone-500">{formatLocation(household.home_location)}</span>
                    </span>
                  ) : "Not given"}
                </Detail>
              </dl>
              <button type="button" onClick={() => setEditing(true)} className={secondary}>Edit Household</button>
              <ChangeProposer
                householdId={household.id}
                currentId={household.proposer?.id}
                onChanged={(name, id) => setHousehold({ ...household, proposer: { id, name } })}
              />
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
                  <GuestRow key={JSON.stringify(g)} household={household} guest={g} onChanged={setHousehold} canEnter={canEnter} canView={canView} />
                ))}
              </ul>
            )}
            <AddGuest key={household.default_side} household={household} onAdded={setHousehold} canEnter={canEnter} />
          </section>

          <HouseholdContacts household={household} onChanged={setHousehold} />

          <HouseholdInvitations key={household.guests.length} householdId={household.id} />

          <RsvpPanel key={JSON.stringify(household.guests)} householdId={household.id} />

          {maySend && <InvitationSending householdId={household.id} onLinkMade={linkMade} refreshOn={JSON.stringify([household.guests, household.contacts])} />}
          <HouseholdLinks key={`${links}:${JSON.stringify(household.guests)}`} householdId={household.id} />

          <ContactCorrections key={JSON.stringify(household.contacts)} householdId={household.id} />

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
