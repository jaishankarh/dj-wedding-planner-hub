import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { Page, card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// Ceremony Kinds (Spec 3.1, #182): both Kinds and their default cities for everyone; only the Super
// Admin (set_ceremony_kind_city) changes a default city, which pre-fills new Ceremonies only.

type Kind = { key: string; label: string; default_city: string };
type Change = { kind: string; kind_label: string; old: string; new: string; by: string; at: string };

const PROBLEMS: Record<string, string> = {
  invalid_city: "A city must be 1 to 60 characters.",
  not_found: "That Kind isn't there.",
};

function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
}

export function CeremonyKinds() {
  const access = useMyAccess();
  const [kinds, setKinds] = useState<Kind[] | null>(null);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [changes, setChanges] = useState<Change[] | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [city, setCity] = useState("");
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);
  const mayChange = !!access?.permissions.includes("set_ceremony_kind_city");

  useEffect(() => {
    let live = true;
    apiFetch("/ceremony-kinds")
      .then(async (r) => {
        if (!live || !r.ok) return;
        const body = await r.json();
        setKinds(body.kinds);
        setSuggestions(body.city_suggestions);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    if (!mayChange) return;
    let live = true;
    apiFetch("/ceremony-kinds/history")
      .then(async (r) => (live && r.ok ? setChanges((await r.json()).changes) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [mayChange]);

  async function save(e: React.FormEvent, kind: Kind) {
    e.preventDefault();
    const response = await apiFetch(`/ceremony-kinds/${kind.key}`, { method: "PATCH", body: JSON.stringify({ default_city: city }) });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) return setMessage({ kind: "alert", text: PROBLEMS[body.error] ?? "That didn't work. Try again." });
    setKinds((ks) => ks?.map((k) => (k.key === kind.key ? body : k)) ?? ks);
    setEditing(null);
    const history = await apiFetch("/ceremony-kinds/history");
    if (history.ok) setChanges((await history.json()).changes);
    setMessage({ kind: "status", text: `New ${kind.label} Ceremonies will start in ${body.default_city}. Existing Ceremonies have not moved.` });
  }

  return (
    <Page eyebrow="Setup" title="Ceremony Kinds" back={{ to: "/setup", label: "Setup" }}>
      <p className="text-sm text-stone-600">
        A new Ceremony's city comes from its Kind. Changing a default city never moves a Ceremony that already exists; that takes a Schedule Change.
      </p>
      <ul className="flex flex-col gap-3">
        {(kinds ?? []).map((k) => (
          <li key={k.key} data-testid="kind" className={card}>
            <div className="flex items-center justify-between gap-3">
              <span className="text-base font-semibold text-stone-900">{k.label}</span>
              <span className="text-base text-stone-800">{k.default_city}</span>
            </div>
            {mayChange && editing !== k.key && (
              <button type="button" aria-label={`Change the default city for ${k.label}`} onClick={() => { setEditing(k.key); setCity(k.default_city); setMessage(null); }} className={secondary}>
                Change default city
              </button>
            )}
            {editing === k.key && (
              <form onSubmit={(e) => save(e, k)} className="flex flex-col gap-3">
                <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
                  Default city for {k.label}
                  <input className={input} list="city-suggestions" value={city} maxLength={60} onChange={(e) => setCity(e.target.value)} />
                </label>
                <div className="flex gap-3">
                  <button type="submit" className={`${primary} flex-1`}>Save</button>
                  <button type="button" onClick={() => setEditing(null)} className={`${secondary} flex-1`}>Cancel</button>
                </div>
              </form>
            )}
          </li>
        ))}
      </ul>
      <datalist id="city-suggestions">
        {suggestions.map((c) => <option key={c} value={c} />)}
      </datalist>
      {message && <p role={message.kind} className={message.kind === "alert" ? "text-sm text-red-700" : "rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-800"}>{message.text}</p>}
      {access && !mayChange && <p className="text-sm text-stone-600">Only the Super Admin changes a Kind's default city. Ask them if one should change.</p>}
      {mayChange && changes && (
        <section aria-labelledby="kind-history" className="flex flex-col gap-2">
          <h2 id="kind-history" className="text-lg font-semibold text-stone-900">History</h2>
          {changes.length === 0 && <p className="text-sm text-stone-500">No default city has changed yet.</p>}
          <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
            {changes.map((c, i) => (
              <li key={i} data-testid="kind-change" className="px-4 py-3">
                <p className="text-base text-stone-900">{c.kind_label}: {c.old} → {c.new}</p>
                <p className="text-sm text-stone-500">{c.by} · {when(c.at)}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </Page>
  );
}
