import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { PlacePicker } from "./PlacePicker";
import { KINDS, type Chosen, type PlaceRow, problem } from "./placeTypes";
import { Page, card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// Places (Spec 6.1, #303): the wedding's shared Places by city with where each pin came from, and the Unpinned
// queue. Manage Setup or Manage Bookings holders search, add, edit and pin; only Manage Setup merges.

const KIND_TEXT = Object.fromEntries(KINDS);
const PIN_TEXT = { google: "Google pin", hand: "Hand pin" } as const;
const REASON_TEXT: Record<string, string> = { never_pinned: "never pinned", refresh_failed: "Google no longer has this place" };

function pinBadge(p: PlaceRow): { text: string; tone: string } {
  if (p.pin_source) return { text: PIN_TEXT[p.pin_source], tone: p.pin_source === "google" ? "bg-sky-50 text-sky-800" : "bg-stone-100 text-stone-700" };
  return { text: "Unpinned", tone: "bg-amber-50 text-amber-800" };
}

function usePlaces(unpinned: boolean) {
  const [places, setPlaces] = useState<PlaceRow[] | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true;
    apiFetch(unpinned ? "/places?unpinned=true" : "/places")
      .then(async (r) => (live && r.ok ? setPlaces((await r.json()).places) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [unpinned, version]);
  return {
    places,
    reload: () => setVersion((v) => v + 1),
    replace: (p: PlaceRow) => setPlaces((all) => (all ? all.map((x) => (x.id === p.id ? p : x)) : all)),
  };
}

function mayUse(access: { permissions: string[] } | null): boolean | null {
  if (!access) return null;
  return access.permissions.includes("manage_setup") || access.permissions.includes("manage_bookings");
}

/** `/places` and `/places/unpinned`. */
export function Places({ path }: { path: string }) {
  const queue = path.replace(/\/$/, "") === "/places/unpinned";
  const access = useMyAccess();
  const { places, reload, replace } = usePlaces(queue);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const allowed = mayUse(access);
  if (allowed === false) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  const maySetUp = !!access?.permissions.includes("manage_setup");

  const groups: [string, PlaceRow[]][] = [];
  for (const p of places ?? []) {
    const group = groups.find(([city]) => city.toLowerCase() === p.city.toLowerCase());
    if (group) group[1].push(p);
    else groups.push([p.city, [p]]);
  }
  return (
    <Page eyebrow={queue ? "Setup · Places" : "Setup"} title={queue ? "Unpinned queue" : "Places"} back={{ to: "/setup", label: "Setup" }}>
      {queue && <p className="text-sm text-stone-600">Places with no pin yet. Cab Pooling skips them until someone pins them.</p>}
      {!queue && (
        <section className={card} aria-label="Add a place">
          {adding ? (
            <>
              <PlacePicker onPicked={() => { setAdding(false); reload(); }} />
              <button type="button" onClick={() => setAdding(false)} className={secondary}>Cancel</button>
            </>
          ) : (
            <button type="button" onClick={() => setAdding(true)} className={secondary}>Add a place</button>
          )}
        </section>
      )}
      {places && places.length === 0 && <p className="text-sm text-stone-500">{queue ? "Every Place has a pin." : "No Places yet."}</p>}
      {groups.map(([city, rows]) => (
        <section key={city} className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold text-stone-900">{city}</h2>
          <ul className="flex flex-col gap-3">
            {rows.map((p) => (
              <li key={p.id}>
                <PlaceCard place={p} others={(places ?? []).filter((x) => x.id !== p.id)} showCity={queue} open={open === p.id} maySetUp={maySetUp}
                  onToggle={() => setOpen(open === p.id ? null : p.id)} onChanged={replace} onMerged={() => { setOpen(null); reload(); }} />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </Page>
  );
}

function PlaceCard({ place, others, showCity, open, maySetUp, onToggle, onChanged, onMerged }: {
  place: PlaceRow; others: PlaceRow[]; showCity: boolean; open: boolean; maySetUp: boolean;
  onToggle: () => void; onChanged: (p: PlaceRow) => void; onMerged: () => void;
}) {
  const badge = pinBadge(place);
  return (
    <div data-testid="place" className={card}>
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <span className="text-base font-semibold text-stone-900">{place.name}</span>
          <span className="text-sm text-stone-600">{KIND_TEXT[place.kind]}{showCity ? ` · ${place.city}` : ""}</span>
          {place.address && <span className="text-sm text-stone-500">{place.address}</span>}
          {place.unpinned && place.unpinned_reason && <span className="text-xs text-amber-800">{REASON_TEXT[place.unpinned_reason]}</span>}
        </div>
        <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${badge.tone}`}>{badge.text}</span>
      </div>
      <button type="button" aria-expanded={open} aria-label={`Edit ${place.name}`} onClick={onToggle} className={secondary}>{open ? "Close" : "Edit or pin"}</button>
      {open && <PlaceEditor place={place} others={others} maySetUp={maySetUp} onChanged={onChanged} onMerged={onMerged} />}
    </div>
  );
}

function PlaceEditor({ place, others, maySetUp, onChanged, onMerged }: { place: PlaceRow; others: PlaceRow[]; maySetUp: boolean; onChanged: (p: PlaceRow) => void; onMerged: () => void }) {
  const [name, setName] = useState(place.name);
  const [address, setAddress] = useState(place.address ?? "");
  const [city, setCity] = useState(place.city);
  const [kind, setKind] = useState(place.kind);
  const [pin, setPin] = useState("");
  const [into, setInto] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");

  async function call(path: string, method: string, body: unknown) {
    setError("");
    setSaved("");
    const response = await apiFetch(`/places/${place.id}${path}`, { method, body: JSON.stringify(body) });
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) {
      setError(problem(answer.error));
      return null;
    }
    return answer as PlaceRow;
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const changes: Record<string, string> = {};
    if (name !== place.name) changes.name = name;
    if (address !== (place.address ?? "")) changes.address = address;
    if (city !== place.city) changes.city = city;
    if (kind !== place.kind) changes.kind = kind;
    if (Object.keys(changes).length === 0) return setSaved("Nothing has changed.");
    const done = await call("", "PATCH", changes);
    if (done) {
      onChanged(done);
      setSaved("Saved.");
    }
  }

  async function pinFromLink(e: React.FormEvent) {
    e.preventDefault();
    const done = await call("/pin", "POST", { pin });
    if (done) {
      onChanged(done);
      setPin("");
      setSaved("Pinned by hand.");
    }
  }

  async function pinFromSearch(chosen: Chosen) {
    const done = await call("/pin", "POST", chosen);
    if (done) {
      onChanged(done);
      setSaved("Pinned from Google.");
    }
  }

  async function merge() {
    const done = await call("/merge", "POST", { into });
    if (done) onMerged();
    setConfirming(false);
  }

  return (
    <div className="flex flex-col gap-4 border-t border-stone-200 pt-3">
      <form onSubmit={save} className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Name
          <input className={input} value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Address
          <input className={input} value={address} maxLength={500} onChange={(e) => setAddress(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">City
          <input className={input} value={city} maxLength={100} onChange={(e) => setCity(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Kind
          <select className={input} value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
          </select>
        </label>
        <button type="submit" className={primary}>Save</button>
      </form>

      <form onSubmit={pinFromLink} className="flex flex-col gap-2">
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Pin from a map link or latitude, longitude
          <input className={input} value={pin} onChange={(e) => setPin(e.target.value)} />
        </label>
        <p className="text-xs text-stone-500">A pin set by hand is ours: Google never overwrites it.</p>
        <button type="submit" className={secondary}>Pin from link</button>
      </form>

      <PlacePicker mode="choose" label="Or pin by searching" city={place.city} onChosen={pinFromSearch} />

      {maySetUp && others.length > 0 && (
        <div className="flex flex-col gap-2">
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Merge into
            <select className={input} value={into} onChange={(e) => { setInto(e.target.value); setConfirming(false); }}>
              <option value="">Choose the Place to keep</option>
              {others.map((o) => <option key={o.id} value={o.id}>{o.name} ({o.city})</option>)}
            </select>
          </label>
          {!confirming ? (
            <button type="button" disabled={!into} onClick={() => setConfirming(true)} className={secondary}>Merge</button>
          ) : (
            <>
              <p className="text-sm text-stone-700">Everything that uses “{place.name}” will use the other Place instead. This can't be undone.</p>
              <button type="button" onClick={merge} className={primary}>Yes, merge</button>
            </>
          )}
        </div>
      )}
      {saved && <p role="status" className="text-sm text-stone-700">{saved}</p>}
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    </div>
  );
}
