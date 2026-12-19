import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";

// Access (Super Admin, on the People screen): who holds which Permission and why, grant and revoke
// with a short note, and the history. Everything is decided by the API; this only shows it.

type Held = {
  permission: string;
  source: "super_admin" | "role_default" | "granted" | "via_request";
  grant_id?: string;
  note?: string | null;
  granted_by?: string;
  granted_at?: string;
};
type Person = { id: string; name: string; email: string; role: string; active: boolean; permissions?: string[]; held?: Held[] };
type Catalogue = { name: string; group: string; description: string };
type Holder = { id: string; name: string; role: string; source: Held["source"] };
type HolderGroup = { permission: string; group: string; description: string; grantable: boolean; holders: Holder[] };
type Event = { at: string; event: "granted" | "revoked"; permission: string; person: { id: string; name: string }; by: string; note: string | null; source: string };

const ROLES: Record<string, string> = { super_admin: "Super Admin", admin: "Admin", inviter: "Inviter", coordinator: "Coordinator" };
const SOURCES: Record<Held["source"], string> = {
  super_admin: "Super Admin holds every Permission",
  role_default: "Role default",
  granted: "Granted",
  via_request: "Via request",
};
const PROBLEMS: Record<string, string> = {
  already_granted: "They already hold that Permission by a grant.",
  already_held_by_role: "Their Role already has it.",
  person_not_active: "That person is deactivated.",
  holds_everything: "The Super Admin holds every Permission.",
  not_grantable: "That Permission can't be granted.",
  forbidden: "You don't have permission to do this.",
};
const input = "rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900";
const label = (p: string, catalogue: Catalogue[]) => catalogue.find((c) => c.name === p)?.description ?? p.replaceAll("_", " ");
const pretty = (p: string) => p.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

async function getJson<T>(path: string): Promise<T | null> {
  const response = await apiFetch(path);
  return response.ok ? ((await response.json()) as T) : null;
}

export function AccessPanel() {
  const [tab, setTab] = useState<"people" | "holders" | "history">("people");
  const [catalogue, setCatalogue] = useState<Catalogue[]>([]);

  useEffect(() => {
    let live = true;
    getJson<{ permissions: Catalogue[] }>("/access/permissions").then((body) => live && body && setCatalogue(body.permissions)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  return (
    <section aria-label="Access" className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold text-stone-900">Access</h2>
      <div role="tablist" className="grid grid-cols-3 gap-1 rounded-xl bg-stone-100 p-1 text-sm">
        {(["people", "holders", "history"] as const).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
            className={`rounded-lg px-2 py-2 font-medium ${tab === t ? "bg-white text-rose-700 shadow-sm" : "text-stone-600"}`}>
            {t === "people" ? "People" : t === "holders" ? "Who holds what" : "History"}
          </button>
        ))}
      </div>
      {tab === "people" && <PeopleAccess catalogue={catalogue} />}
      {tab === "holders" && <Holders />}
      {tab === "history" && <History />}
    </section>
  );
}

function PeopleAccess({ catalogue }: { catalogue: Catalogue[] }) {
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [permission, setPermission] = useState("");
  const [people, setPeople] = useState<Person[]>([]);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    if (role) params.set("role", role);
    if (permission) params.set("permission", permission);
    getJson<{ people: Person[] }>(`/access/people?${params}`).then((body) => live && body && setPeople(body.people)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [q, role, permission, open]);

  return (
    <div className="flex flex-col gap-3">
      <input aria-label="Search people" type="search" placeholder="Search by name or email" value={q} onChange={(e) => setQ(e.target.value)} className={input} />
      <div className="grid grid-cols-2 gap-2">
        <select aria-label="Show only" value={role} onChange={(e) => setRole(e.target.value)} className={input}>
          <option value="">Any Role</option>
          {Object.entries(ROLES).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select>
        <select aria-label="Holding" value={permission} onChange={(e) => setPermission(e.target.value)} className={input}>
          <option value="">Any Permission</option>
          {catalogue.map((c) => <option key={c.name} value={c.name}>{pretty(c.name)}</option>)}
        </select>
      </div>
      <ul aria-label="People and their access" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        {people.map((p) => (
          <li key={p.id} data-testid="access-person" className="px-4 py-3">
            <button className="flex w-full items-center justify-between gap-3 text-left" aria-expanded={open === p.id} onClick={() => setOpen(open === p.id ? null : p.id)}>
              <span className="text-base font-medium text-stone-900">{p.name}</span>
              <span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">{ROLES[p.role] ?? p.role}</span>
            </button>
            {open === p.id && <PersonAccess id={p.id} catalogue={catalogue} />}
          </li>
        ))}
        {people.length === 0 && <li className="px-4 py-3 text-sm text-stone-500">Nobody matches.</li>}
      </ul>
    </div>
  );
}

function PersonAccess({ id, catalogue }: { id: string; catalogue: Catalogue[] }) {
  const [person, setPerson] = useState<Person | null>(null);
  const [choice, setChoice] = useState("");
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(
    async (live: () => boolean = () => true) => {
      const body = await getJson<Person>(`/access/people/${id}`);
      if (body && live()) setPerson(body);
    },
    [id],
  );
  useEffect(() => {
    let live = true;
    (async () => load(() => live))().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [load]);

  async function act(path: string, body: object, done: string) {
    setProblem("");
    setNotice("");
    const response = await apiFetch(path, { method: "POST", body: JSON.stringify(body) });
    if (response.ok) {
      setNotice(done);
      setNote("");
      setChoice("");
      await load();
    } else {
      const { error } = await response.json().catch(() => ({ error: "" }));
      setProblem(PROBLEMS[error] ?? "That didn't work. Try again.");
    }
  }

  if (!person) return <p className="mt-2 text-sm text-stone-500">Loading…</p>;
  const held = person.held ?? [];
  const canGrant = person.active && person.role !== "super_admin";
  const heldNames = new Set(held.map((h) => h.permission));
  const grantable = catalogue.filter((c) => !heldNames.has(c.name));

  return (
    <div className="mt-3 flex flex-col gap-3">
      <p className="break-all text-sm text-stone-500">{person.email}{!person.active && " · Deactivated"}</p>
      {person.role === "super_admin" ? (
        <p className="text-sm text-stone-700">The Super Admin holds every Permission. It can't be granted or revoked.</p>
      ) : held.length === 0 ? (
        <p className="text-sm text-stone-700">Holds nothing right now.</p>
      ) : (
        <ul aria-label={`What ${person.name} holds`} className="flex flex-col gap-2">
          {held.map((h) => (
            <li key={`${h.permission}-${h.grant_id ?? h.source}`} className="rounded-lg bg-stone-50 px-3 py-2 text-sm">
              <p className="font-medium text-stone-900">{pretty(h.permission)}</p>
              <p className="text-stone-600">{SOURCES[h.source]}{h.granted_by ? ` by ${h.granted_by}` : ""}</p>
              {h.note && <p className="text-stone-600">“{h.note}”</p>}
              {h.grant_id && (
                <RevokeButton onRevoke={(n) => act(`/access/grants/${h.grant_id}/revoke`, { note: n }, `Revoked ${pretty(h.permission)}.`)} name={pretty(h.permission)} />
              )}
            </li>
          ))}
        </ul>
      )}
      {canGrant && (
        <form aria-label={`Give ${person.name} a Permission`} className="flex flex-col gap-2 rounded-lg border border-stone-200 p-3"
          onSubmit={(e) => { e.preventDefault(); if (choice) void act(`/access/people/${id}/grants`, { permission: choice, note }, `Granted ${pretty(choice)}. It applies on their next request.`); }}>
          <label className="flex flex-col gap-1 text-sm text-stone-600">
            Give a Permission
            <select value={choice} onChange={(e) => setChoice(e.target.value)} className={input}>
              <option value="">Choose…</option>
              {grantable.map((c) => <option key={c.name} value={c.name}>{pretty(c.name)}</option>)}
            </select>
          </label>
          {choice && <p className="text-sm text-stone-600">{label(choice, catalogue)}</p>}
          <label className="flex flex-col gap-1 text-sm text-stone-600">
            Note (optional)
            <input value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} placeholder="Why, e.g. Bride's Side approver" className={input} />
          </label>
          <button type="submit" disabled={!choice} className="rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60">Grant</button>
        </form>
      )}
      {notice && <p role="status" className="text-sm text-stone-700">{notice}</p>}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </div>
  );
}

function RevokeButton({ onRevoke, name }: { onRevoke: (note: string) => void; name: string }) {
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState("");
  if (!asking) {
    return <button onClick={() => setAsking(true)} aria-label={`Revoke ${name}`} className="mt-1 rounded-lg border border-rose-300 px-3 py-1.5 text-sm font-medium text-rose-700">Revoke</button>;
  }
  return (
    <div className="mt-2 flex flex-col gap-2">
      <input aria-label="Note (optional)" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" className={input} />
      <button onClick={() => onRevoke(note)} className="rounded-xl bg-rose-700 px-4 py-2 text-base font-medium text-white">Confirm revoke</button>
    </div>
  );
}

function Holders() {
  const [groups, setGroups] = useState<HolderGroup[]>([]);
  useEffect(() => {
    let live = true;
    getJson<{ permissions: HolderGroup[] }>("/access/holders").then((b) => live && b && setGroups(b.permissions.filter((g) => g.grantable && !g.holders.some((h) => h.source === "role_default")))).catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  return (
    <ul aria-label="Who holds what" className="flex flex-col gap-2">
      {groups.map((g) => (
        <li key={g.permission} data-testid="holder-group" className="rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
          <p className="text-base font-medium text-stone-900">{pretty(g.permission)}</p>
          <p className="text-sm text-stone-500">{g.description}</p>
          <ul className="mt-1 text-sm text-stone-700">
            {g.holders.map((h) => <li key={`${h.id}-${h.source}`}>{h.name} <span className="text-stone-500">· {h.source === "super_admin" ? "Super Admin" : SOURCES[h.source]}</span></li>)}
          </ul>
        </li>
      ))}
    </ul>
  );
}

function History() {
  const [events, setEvents] = useState<Event[]>([]);
  useEffect(() => {
    let live = true;
    getJson<{ events: Event[] }>("/access/history").then((b) => live && b && setEvents(b.events)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  return (
    <ul aria-label="Grant history" className="flex flex-col gap-2">
      {events.map((e, i) => (
        <li key={i} data-testid="history-event" className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-sm shadow-sm">
          <p className="font-medium text-stone-900">{e.event === "granted" ? "Granted" : "Revoked"} {pretty(e.permission)} · {e.person.name}</p>
          <p className="text-stone-600">{new Date(e.at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · by {e.by}{e.source === "request" ? " · via request" : ""}</p>
          {e.note && <p className="text-stone-600">“{e.note}”</p>}
        </li>
      ))}
      {events.length === 0 && <li className="text-sm text-stone-500">No grants yet.</li>}
    </ul>
  );
}
