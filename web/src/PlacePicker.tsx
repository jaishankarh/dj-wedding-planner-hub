import { useEffect, useRef, useState } from "react";
import { apiFetch, type ApiInit } from "./api";
import { KINDS, type PlaceRow, type Chosen, problem } from "./placeTypes";
import { card, input, primary, secondary } from "./ui";

export type { PlaceRow, Chosen };

// The place picker (Spec 6.1, #303): search as you type, pick, or "Can't find it" and type the name, address and
// city (and, optionally, a pasted Google Maps link or "latitude, longitude" for the pin). Every screen that needs a
// Place uses it: staff screens here, link pages later (they pass `apiBase="/link/places"` and their own `fetcher`).
// Search text and typed addresses go to the API only, never to a log, a URL path or the browser console.

type Suggestion = { place_ref: string; name: string; secondary: string; city: string | null };

const DEBOUNCE_MS = 250;

function newSession(): string {
  // 8 to 36 URL-safe characters, one per search; a pick ends it.
  return typeof crypto.randomUUID === "function" ? crypto.randomUUID() : `s${Math.random().toString(36).slice(2)}${Date.now().toString(36)}`;
}

export type PlacePickerProps = {
  /** "create" (default): picking or typing makes the Place and calls `onPicked`. "choose": picking calls `onChosen`
   *  with the suggestion, for a Place that already exists (its pin route takes it); no typing then. */
  mode?: "create" | "choose";
  onPicked?: (place: PlaceRow) => void;
  onChosen?: (chosen: Chosen) => void;
  /** The routes' base under /api: `/places` for staff (default), `/link/places` on a link page. */
  apiBase?: string;
  /** The call to use; link pages pass their own that carries the link. */
  fetcher?: (path: string, init?: ApiInit) => Promise<Response>;
  /** Suggestions in this city come first, and it fills in a Place the search gives no city for. */
  city?: string;
  /** The kind a new Place gets from a pick; typing lets the person choose. */
  kind?: string;
  label?: string;
};

export function PlacePicker({ mode = "create", onPicked, onChosen, apiBase = "/places", fetcher = apiFetch, city, kind = "other", label = "Search for a place" }: PlacePickerProps) {
  const [text, setText] = useState("");
  const [found, setFound] = useState<Suggestion[]>([]);
  const [message, setMessage] = useState("");
  const [typing, setTyping] = useState(false);
  const session = useRef(newSession());
  const latest = useRef(0);

  useEffect(() => {
    const wanted = text.trim();
    if (!wanted) return;
    const mine = ++latest.current;
    const timer = setTimeout(async () => {
      try {
        const query = `q=${encodeURIComponent(wanted)}&session=${session.current}${city ? `&city=${encodeURIComponent(city)}` : ""}`;
        const response = await fetcher(`${apiBase}/search?${query}`);
        if (mine !== latest.current) return;
        if (response.ok) {
          setFound((await response.json()).suggestions ?? []);
          setMessage("");
        } else setMessage(problem((await response.json().catch(() => ({}))).error));
      } catch {
        if (mine === latest.current) setMessage(problem(undefined));
      }
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [text, city, apiBase, fetcher]);

  async function pick(s: Suggestion) {
    const used = session.current;
    if (mode === "choose") {
      session.current = newSession();
      setText("");
      setFound([]);
      return onChosen?.({ place_ref: s.place_ref, session: used });
    }
    const response = await fetcher(apiBase, { method: "POST", body: JSON.stringify({ place_ref: s.place_ref, session: used, kind, ...(s.city || city ? { city: s.city ?? city } : {}) }) });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) return setMessage(problem(body.error));
    session.current = newSession();
    setText("");
    setFound([]);
    setMessage("");
    onPicked?.(body);
  }

  if (typing && mode === "create") {
    return <TypedPlace apiBase={apiBase} fetcher={fetcher} city={city} onPicked={(p) => { setTyping(false); onPicked?.(p); }} onBack={() => setTyping(false)} />;
  }
  return (
    <div className="flex flex-col gap-2">
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
        {label}
        <input className={input} value={text} maxLength={100} autoComplete="off" onChange={(e) => setText(e.target.value)} />
      </label>
      {message && <p role="alert" className="text-sm text-red-700">{message}</p>}
      <ul className="flex flex-col gap-2">
        {(text.trim() ? found : []).map((s) => (
          <li key={s.place_ref}>
            <button type="button" onClick={() => pick(s)} className="flex w-full flex-col rounded-lg border border-stone-200 bg-white px-3 py-2 text-left">
              <span className="text-base font-medium text-stone-900">{s.name}</span>
              <span className="text-sm text-stone-600">{s.secondary}</span>
            </button>
          </li>
        ))}
      </ul>
      {mode === "create" && (
        <button type="button" onClick={() => setTyping(true)} className={secondary}>Can't find it</button>
      )}
    </div>
  );
}

function TypedPlace({ apiBase, fetcher, city, onPicked, onBack }: { apiBase: string; fetcher: NonNullable<PlacePickerProps["fetcher"]>; city?: string; onPicked: (p: PlaceRow) => void; onBack: () => void }) {
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [town, setTown] = useState(city ?? "");
  const [kind, setKind] = useState("other");
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const body: Record<string, string> = { name, city: town, kind };
    if (address.trim()) body.address = address;
    if (pin.trim()) body.pin = pin;
    const response = await fetcher(apiBase, { method: "POST", body: JSON.stringify(body) });
    setBusy(false);
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) return setError(problem(answer.error));
    onPicked(answer);
  }

  return (
    <form onSubmit={submit} className={card}>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Name
        <input className={input} value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Address (optional)
        <input className={input} value={address} maxLength={500} onChange={(e) => setAddress(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">City
        <input className={input} value={town} maxLength={100} onChange={(e) => setTown(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Kind
        <select className={input} value={kind} onChange={(e) => setKind(e.target.value)}>
          {KINDS.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">Map link or latitude, longitude (optional)
        <input className={input} value={pin} onChange={(e) => setPin(e.target.value)} />
      </label>
      <p className="text-sm text-stone-600">Without a pin the place waits in the Unpinned queue until someone pins it.</p>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <button type="submit" disabled={busy} className={primary}>Add this place</button>
      <button type="button" onClick={onBack} className={secondary}>Back to search</button>
    </form>
  );
}
