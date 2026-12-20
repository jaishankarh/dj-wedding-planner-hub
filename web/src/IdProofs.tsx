import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { OverrideMarker, type OverrideMark } from "./OverrideMarker";
import { ROLE_LABELS } from "./roles";
import { navigate } from "./router";

// ID Proofs access (Admin and Super Admin): the staff directory, who holds View ID Proofs, and
// grant / revoke it for all hotels or chosen hotel identifiers. The API decides everything; an
// Admin can do nothing else here (no other Permission, no cost, no other grants are ever sent).
// A person whose View ID Proofs the Super Admin overrode shows the shared marker; Admins get no Give or
// Revoke for them. The Super Admin overrides, changes and lifts from the staff directory (Spec 1.2).

type Person = { id: string; name: string; role: string; reports_to_name: string | null; override?: OverrideMark };
type Holder = { grant_id: string; person_id: string; name: string; role: string; scope: "all" | string[] | null; note: string | null; granted_by: string; override?: OverrideMark };
type Me = { id: string; role?: string };
type Editing = { person: Person; change: boolean };

const PROBLEMS: Record<string, string> = {
  already_granted: "They already hold View ID Proofs.",
  person_not_active: "That person is deactivated.",
  holds_everything: "The Super Admin holds every Permission.",
  forbidden: "You can't give View ID Proofs to yourself.",
  invalid_scope: "Give at least one hotel identifier, or choose all hotels.",
  overridden: "The Super Admin set this. Only they can change it.",
  invalid_value: "Give at least one hotel identifier, or choose another option.",
  already_overridden: "That person is already overridden. Change it instead.",
  not_overridden: "That override was already lifted.",
};
const input = "w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900";
const scopeText = (scope: Holder["scope"]) => (Array.isArray(scope) ? `Hotels: ${scope.join(", ")}` : "All hotels");

export function IdProofs() {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [holders, setHolders] = useState<Holder[] | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [denied, setDenied] = useState(false);
  const [person, setPerson] = useState("");
  const [hotels, setHotels] = useState<"all" | "chosen">("all");
  const [ids, setIds] = useState("");
  const [note, setNote] = useState("");
  const [confirming, setConfirming] = useState<string | null>(null);
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [lifting, setLifting] = useState<string | null>(null);

  const apply = useCallback(async (dir: Response, held: Response) => {
    if (dir.status === 403 || held.status === 403) return setDenied(true);
    if (dir.ok) setPeople((await dir.json()).people);
    if (held.ok) setHolders((await held.json()).holders);
  }, []);
  const load = useCallback(async () => apply(...(await Promise.all([apiFetch("/directory/staff"), apiFetch("/directory/id-proof-holders")]))), [apply]);

  useEffect(() => {
    let live = true;
    Promise.all([apiFetch("/directory/staff"), apiFetch("/directory/id-proof-holders"), apiFetch("/auth/me")])
      .then(async ([dir, held, who]) => {
        if (!live) return;
        if (who.ok) setMe(await who.json());
        await apply(dir, held);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [apply]);

  async function give(event: React.FormEvent) {
    event.preventDefault();
    const scope = hotels === "all" ? "all" : ids.split(",").map((s) => s.trim()).filter(Boolean);
    const response = await apiFetch(`/access/people/${person}/grants`, {
      method: "POST",
      body: JSON.stringify({ permission: "view_id_proofs", scope, note: note.trim() || null }),
    });
    if (response.ok) {
      const name = people?.find((p) => p.id === person)?.name ?? "them";
      setMessage({ kind: "status", text: `Gave View ID Proofs to ${name}.` });
      setPerson("");
      setIds("");
      setNote("");
      await load();
    } else {
      const code = (await response.json().catch(() => ({}))).error as string | undefined;
      setMessage({ kind: "alert", text: (code && PROBLEMS[code]) || "That didn't work. Try again." });
    }
  }

  async function revoke(holder: Holder) {
    const response = await apiFetch(`/access/grants/${holder.grant_id}/revoke`, { method: "POST", body: JSON.stringify({}) });
    setConfirming(null);
    setMessage(response.ok ? { kind: "status", text: `Took View ID Proofs away from ${holder.name}.` } : { kind: "alert", text: "That didn't work. Try again." });
    await load();
  }

  async function problem(response: Response) {
    const code = (await response.json().catch(() => ({}))).error as string | undefined;
    setMessage({ kind: "alert", text: (code && PROBLEMS[code]) || "That didn't work. Try again." });
  }

  async function saveOverride(value: object, reason: string) {
    if (!editing) return;
    const { person: who, change } = editing;
    const response = change
      ? await apiFetch(`/overrides/view_id_proofs/${who.id}`, { method: "PUT", body: JSON.stringify({ value, ...(reason ? { reason } : {}) }) })
      : await apiFetch("/overrides", { method: "POST", body: JSON.stringify({ kind: "view_id_proofs", target: who.id, value, ...(reason ? { reason } : {}) }) });
    if (!response.ok) return problem(response);
    setEditing(null);
    setMessage({ kind: "status", text: `Set View ID Proofs for ${who.name}. Only you can change it now.` });
    await load();
  }

  async function lift(who: Person) {
    const response = await apiFetch(`/overrides/view_id_proofs/${who.id}/lift`, { method: "POST", body: JSON.stringify({}) });
    setLifting(null);
    if (!response.ok) return problem(response);
    setMessage({ kind: "status", text: `Lifted your override for ${who.name}. Admins can give or take it away again.` });
    await load();
  }

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  const holderIds = new Set((holders ?? []).map((h) => h.person_id));
  const boss = me?.role === "super_admin";
  const choices = (people ?? []).filter((p) => p.role !== "super_admin" && p.id !== me?.id && !holderIds.has(p.id) && (boss || !p.override));

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }} className="text-sm text-rose-700">← Home</a>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">ID Proofs access</h1>
        <p className="mt-1 text-base text-stone-600">Who may see ID Proofs for a booking. You can give or take away this and nothing else.</p>
      </header>

      {message && <p role={message.kind} className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-800">{message.text}</p>}

      <section aria-labelledby="holders-heading" className="flex flex-col gap-3">
        <h2 id="holders-heading" className="text-lg font-semibold text-stone-900">Who can see ID Proofs</h2>
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {(holders ?? []).map((h) => (
            <li key={h.grant_id} data-testid="id-proof-holder" className="flex flex-col gap-1 px-4 py-3">
              <p className="text-base font-medium text-stone-900">{h.name} <span className="text-sm font-normal text-stone-500">{ROLE_LABELS[h.role] ?? h.role}</span></p>
              <p className="text-sm text-stone-600">{scopeText(h.scope)}</p>
              {h.note && <p className="text-sm text-stone-500">{h.note}</p>}
              <p className="text-xs text-stone-500">Given by {h.granted_by}</p>
              <OverrideMarker mark={h.override} />
              {h.override && !boss ? null : confirming === h.grant_id ? (
                <div className="mt-1 flex gap-2">
                  <button type="button" onClick={() => revoke(h)} className="flex-1 rounded-xl bg-rose-700 px-4 py-2 text-base font-medium text-white">Confirm revoke</button>
                  <button type="button" onClick={() => setConfirming(null)} className="flex-1 rounded-xl border border-stone-300 bg-white px-4 py-2 text-base text-stone-800">Keep</button>
                </div>
              ) : (
                <button type="button" aria-label={`Revoke ${h.name}`} onClick={() => setConfirming(h.grant_id)} className="mt-1 self-start rounded-xl border border-rose-700 bg-white px-4 py-2 text-base font-medium text-rose-700">Revoke</button>
              )}
            </li>
          ))}
        </ul>
        {holders && holders.length === 0 && <p className="text-base text-stone-600">Nobody has been given View ID Proofs. The Super Admin always can.</p>}
      </section>

      <section aria-labelledby="give-heading" className="flex flex-col gap-3">
        <h2 id="give-heading" className="text-lg font-semibold text-stone-900">Give View ID Proofs</h2>
        <form onSubmit={give} className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
          <label className="flex flex-col gap-1 text-sm text-stone-600">Person
            <select required value={person} onChange={(e) => setPerson(e.target.value)} className={input}>
              <option value="">Choose a person</option>
              {choices.map((p) => <option key={p.id} value={p.id}>{p.name} ({ROLE_LABELS[p.role] ?? p.role})</option>)}
            </select>
          </label>
          <fieldset className="flex flex-col gap-1 text-base text-stone-800">
            <legend className="text-sm text-stone-600">Which hotels</legend>
            <label className="flex items-center gap-2"><input type="radio" name="hotels" checked={hotels === "all"} onChange={() => setHotels("all")} /> All hotels</label>
            <label className="flex items-center gap-2"><input type="radio" name="hotels" checked={hotels === "chosen"} onChange={() => setHotels("chosen")} /> Chosen hotels</label>
          </fieldset>
          {hotels === "chosen" && (
            <label className="flex flex-col gap-1 text-sm text-stone-600">Hotel identifiers (comma separated)
              <input value={ids} onChange={(e) => setIds(e.target.value)} className={input} />
            </label>
          )}
          <label className="flex flex-col gap-1 text-sm text-stone-600">Note (optional)
            <input value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} className={input} />
          </label>
          <button type="submit" className="rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white">Give access</button>
        </form>
      </section>

      <section aria-labelledby="directory-heading" className="flex flex-col gap-3">
        <h2 id="directory-heading" className="text-lg font-semibold text-stone-900">Staff directory</h2>
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {(people ?? []).map((p) => (
            <li key={p.id} data-testid="directory-person" className="flex flex-col gap-1 px-4 py-3">
              <p className="text-base font-medium text-stone-900">{p.name}</p>
              <p className="text-sm text-stone-500">{ROLE_LABELS[p.role] ?? p.role}{p.reports_to_name ? ` · reports to ${p.reports_to_name}` : ""}</p>
              <OverrideMarker mark={p.override} />
              {boss && p.role !== "super_admin" && (
                editing?.person.id === p.id ? (
                  <OverrideForm onSave={saveOverride} onCancel={() => setEditing(null)} />
                ) : lifting === p.id ? (
                  <div className="mt-1 flex gap-2">
                    <button type="button" onClick={() => lift(p)} className="flex-1 rounded-xl bg-rose-700 px-4 py-2 text-base font-medium text-white">Confirm lift</button>
                    <button type="button" onClick={() => setLifting(null)} className="flex-1 rounded-xl border border-stone-300 bg-white px-4 py-2 text-base text-stone-800">Keep</button>
                  </div>
                ) : p.override ? (
                  <div className="mt-1 flex flex-wrap gap-2">
                    <button type="button" aria-label={`Change override for ${p.name}`} onClick={() => setEditing({ person: p, change: true })} className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-base text-stone-800">Change</button>
                    <button type="button" aria-label={`Lift override for ${p.name}`} onClick={() => setLifting(p.id)} className="rounded-xl border border-rose-700 bg-white px-4 py-2 text-base font-medium text-rose-700">Lift</button>
                  </div>
                ) : (
                  <button type="button" aria-label={`Override ${p.name}`} onClick={() => setEditing({ person: p, change: false })} className="mt-1 self-start rounded-xl border border-stone-300 bg-white px-4 py-2 text-base text-stone-800">Override</button>
                )
              )}
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}

/** The Super Admin's override form: what View ID Proofs this person should have, and an optional reason. */
function OverrideForm({ onSave, onCancel }: { onSave: (value: object, reason: string) => void; onCancel: () => void }) {
  const [choice, setChoice] = useState<"none" | "all" | "chosen">("none");
  const [ids, setIds] = useState("");
  const [reason, setReason] = useState("");
  function submit(event: React.FormEvent) {
    event.preventDefault();
    const value = choice === "none" ? { held: false } : { held: true, scope: choice === "all" ? "all" : ids.split(",").map((s) => s.trim()).filter(Boolean) };
    onSave(value, reason.trim());
  }
  return (
    <form onSubmit={submit} className="mt-2 flex flex-col gap-3 rounded-xl border border-amber-200 bg-amber-50 p-3">
      <fieldset className="flex flex-col gap-1 text-base text-stone-800">
        <legend className="text-sm text-stone-600">View ID Proofs, set by you</legend>
        <label className="flex items-center gap-2"><input type="radio" name="override-choice" checked={choice === "none"} onChange={() => setChoice("none")} /> Not held</label>
        <label className="flex items-center gap-2"><input type="radio" name="override-choice" checked={choice === "all"} onChange={() => setChoice("all")} /> Held, all hotels</label>
        <label className="flex items-center gap-2"><input type="radio" name="override-choice" checked={choice === "chosen"} onChange={() => setChoice("chosen")} /> Held, chosen hotels</label>
      </fieldset>
      {choice === "chosen" && (
        <label className="flex flex-col gap-1 text-sm text-stone-600">Hotel identifiers for the override
          <input value={ids} onChange={(e) => setIds(e.target.value)} className={input} />
        </label>
      )}
      <label className="flex flex-col gap-1 text-sm text-stone-600">Reason (optional, only you see it)
        <input value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} className={input} />
      </label>
      <p className="text-sm text-stone-600">Admins can't change it until you lift the override.</p>
      <div className="flex gap-2">
        <button type="submit" className="flex-1 rounded-xl bg-rose-700 px-4 py-2 text-base font-medium text-white">Save override</button>
        <button type="button" onClick={onCancel} className="flex-1 rounded-xl border border-stone-300 bg-white px-4 py-2 text-base text-stone-800">Cancel</button>
      </div>
    </form>
  );
}
