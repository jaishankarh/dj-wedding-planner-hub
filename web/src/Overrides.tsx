import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { navigate } from "./router";

// Overrides (Super Admin only): every value currently overridden, with Lift, and the history of
// overrides, changes and lifts. Reasons and notes are the Super Admin's alone; the API refuses anyone else.

type Live = { id: string; kind: string; kind_label: string; target: string; target_name: string | null; value_label: string | null; reason: string | null; set_at: string };
type Event = { event: "overridden" | "changed" | "lifted"; kind: string; kind_label: string; target: string; target_name: string | null; old_label: string | null; new_label: string | null; note: string | null; by: string; at: string };
type Kind = { name: string; label: string };

const EVENT_LABELS = { overridden: "Overridden", changed: "Changed", lifted: "Lifted" };
const input = "w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900";

function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
}

export function Overrides() {
  const [live, setLive] = useState<Live[] | null>(null);
  const [events, setEvents] = useState<Event[] | null>(null);
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [kind, setKind] = useState("");
  const [denied, setDenied] = useState(false);
  const [lifting, setLifting] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);
  const [version, setVersion] = useState(0);

  const apply = useCallback(async (l: Response, k: Response) => {
    if (l.status === 403 || k.status === 403) return setDenied(true);
    if (l.ok) setLive((await l.json()).overrides);
    if (k.ok) setKinds((await k.json()).kinds);
  }, []);

  useEffect(() => {
    let alive = true;
    Promise.all([apiFetch("/overrides"), apiFetch("/overrides/kinds")])
      .then(([l, k]) => (alive ? apply(l, k) : undefined))
      .catch(() => undefined);
    return () => { alive = false; };
  }, [apply, version]);

  useEffect(() => {
    let alive = true;
    apiFetch(`/overrides/history${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`)
      .then(async (r) => {
        if (!alive) return;
        if (r.status === 403) return setDenied(true);
        if (r.ok) setEvents((await r.json()).events);
      })
      .catch(() => undefined);
    return () => { alive = false; };
  }, [kind, version]);

  async function lift(o: Live) {
    const body = note.trim() ? { note: note.trim() } : {};
    const response = await apiFetch(`/overrides/${o.kind}/${o.target}/lift`, { method: "POST", body: JSON.stringify(body) });
    setLifting(null);
    setNote("");
    setMessage(response.ok
      ? { kind: "status", text: `Lifted. ${o.target_name ?? "It"} keeps the value as it is, and the people who normally may can change it again.` }
      : { kind: "alert", text: "That didn't work. Reload and try again." });
    setVersion((v) => v + 1);
  }

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }} className="text-sm text-rose-700">← Home</a>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Overrides</h1>
        <p className="mt-1 text-base text-stone-600">Your final words: values only you can change until you lift them. Only you see this screen and your reasons.</p>
      </header>

      {message && <p role={message.kind} className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-800">{message.text}</p>}

      <section aria-labelledby="live-heading" className="flex flex-col gap-3">
        <h2 id="live-heading" className="text-lg font-semibold text-stone-900">Overridden now</h2>
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {(live ?? []).map((o) => (
            <li key={o.id} data-testid="live-override" className="flex flex-col gap-1 px-4 py-3">
              <p className="text-base font-medium text-stone-900">{o.kind_label} · {o.target_name ?? o.target}</p>
              <p className="text-sm text-stone-700">{o.value_label}</p>
              {o.reason && <p className="text-sm text-stone-500">Why: {o.reason}</p>}
              <p className="text-xs text-stone-500">Since {when(o.set_at)}</p>
              {lifting === o.id ? (
                <div className="mt-1 flex flex-col gap-2">
                  <label className="flex flex-col gap-1 text-sm text-stone-600">Note (optional)
                    <input value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} className={input} />
                  </label>
                  <div className="flex gap-2">
                    <button type="button" onClick={() => lift(o)} className="flex-1 rounded-xl bg-rose-700 px-4 py-2 text-base font-medium text-white">Confirm lift</button>
                    <button type="button" onClick={() => setLifting(null)} className="flex-1 rounded-xl border border-stone-300 bg-white px-4 py-2 text-base text-stone-800">Keep</button>
                  </div>
                </div>
              ) : (
                <button type="button" aria-label={`Lift override for ${o.target_name ?? o.target}`} onClick={() => setLifting(o.id)} className="mt-1 self-start rounded-xl border border-rose-700 bg-white px-4 py-2 text-base font-medium text-rose-700">Lift</button>
              )}
            </li>
          ))}
        </ul>
        {live && live.length === 0 && <p className="text-base text-stone-600">Nothing is overridden right now.</p>}
      </section>

      <section aria-labelledby="override-history-heading" className="flex flex-col gap-3">
        <h2 id="override-history-heading" className="text-lg font-semibold text-stone-900">History</h2>
        <label className="flex flex-col gap-1 text-sm text-stone-600">Kind
          <select value={kind} onChange={(e) => setKind(e.target.value)} className={input}>
            <option value="">Every kind</option>
            {kinds.map((k) => <option key={k.name} value={k.name}>{k.label}</option>)}
          </select>
        </label>
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {(events ?? []).map((e, i) => (
            <li key={i} data-testid="override-event" className="flex flex-col gap-1 px-4 py-3">
              <p className="text-base text-stone-900"><span className="font-medium">{EVENT_LABELS[e.event]}</span> · {e.kind_label} · {e.target_name ?? e.target}</p>
              <p className="text-sm text-stone-700">{e.event === "lifted" ? `Kept: ${e.new_label}` : `${e.old_label} → ${e.new_label}`}</p>
              {e.note && <p className="text-sm text-stone-500">{e.note}</p>}
              <p className="text-xs text-stone-500">{e.by} · {when(e.at)}</p>
            </li>
          ))}
        </ul>
        {events && events.length === 0 && <p className="text-base text-stone-600">You haven't overridden anything yet.</p>}
      </section>
    </main>
  );
}
