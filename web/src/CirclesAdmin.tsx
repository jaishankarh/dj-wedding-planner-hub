import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { SIDE_LABELS } from "./householdLabels";
import { primary, secondary } from "./householdUi";
import { useMyAccess } from "./useMyAccess";

// Circles and Proposers for Admins and the Super Admin (Spec 2.2, #131): the Inviter's Circle panel on
// People (each Household with why it is there; add, remove, mark Own Household) and Change Proposer on
// the Admin Household screen. Needs Manage Circles; the API decides, and answers every refusal in codes.

type Person = { id: string; name: string; role: string; active: boolean; quota: number | null; used: number; circle_size: number };
type Entry = {
  id: string; name: string; default_side: string; guest_count: number; reasons: string[]; entry: "own" | "added" | null;
  proposer: { id: string; name: string } | null;
};
type Panel = { person: { id: string; name: string; role: string; active: boolean }; households: Entry[] };
type Found = { id: string; name: string; default_side: string };

const REASONS: Record<string, string> = {
  accepted_under_you: "Accepted under them",
  own_household: "Their own Household",
  added_by_admin: "Added by an Admin",
  every_household: "Every Household",
};
const PROBLEMS: Record<string, string> = {
  already_in_circle: "That Household is already in this Circle.",
  already_own: "That is already their Own Household.",
  not_an_entry: "That Household is here because it is accepted under them. Change its Proposer to move it.",
  person_inactive: "They are deactivated. Entries can be removed, but nothing can be added.",
  already_proposer: "They are already the Proposer.",
  not_found: "That Household or person isn't there any more.",
};
const ROLES: Record<string, string> = { super_admin: "Super Admin", admin: "Admin", inviter: "Inviter" };
const field = "w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900";

async function problem(response: Response): Promise<string> {
  const body = await response.json().catch(() => ({}));
  if (body.error === "over_quota" && body.message) return body.message as string;
  if (body.error === "invalid_request") return "Choose someone from the list.";
  return PROBLEMS[body.error as string] ?? "That didn't work. Try again.";
}

function Reasons({ reasons }: { reasons: string[] }) {
  return (
    <span className="flex flex-wrap gap-1">
      {reasons.map((r) => (
        <span key={r} data-testid="reason" className="rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">{REASONS[r] ?? r}</span>
      ))}
    </span>
  );
}

function AddHousehold({ personId, onChanged, say }: { personId: string; onChanged: (p: Panel) => void; say: (text: string) => void }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Found[]>([]);
  useEffect(() => {
    let live = true;
    if (q.trim().length < 2) return;
    apiFetch(`/households?q=${encodeURIComponent(q.trim())}&limit=8`)
      .then(async (r) => { if (live && r.ok) setFound((await r.json()).households); })
      .catch(() => undefined);
    return () => { live = false; };
  }, [q]);

  async function add(id: string) {
    const response = await apiFetch(`/circles/${personId}/households`, { method: "POST", body: JSON.stringify({ household_id: id }) });
    if (response.ok) {
      onChanged(await response.json());
      setQ("");
      say("Added to the Circle. They see it on their next request.");
    } else say(await problem(response));
  }

  return (
    <div className="flex flex-col gap-2">
      <label className="flex flex-col gap-1 text-sm text-stone-600">
        Add a Household
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name, phone or email" className={field} />
      </label>
      {q.trim().length >= 2 && found.length > 0 && (
        <ul aria-label="Households found" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white">
          {found.map((h) => (
            <li key={h.id} className="flex items-center justify-between gap-3 px-3 py-2">
              <span className="text-base text-stone-900">{h.name}</span>
              <button type="button" onClick={() => add(h.id)} aria-label={`Add ${h.name}`} className="rounded-lg border border-stone-300 px-3 py-1.5 text-sm font-medium text-stone-800">Add</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function PersonCircle({ person }: { person: Person }) {
  const [panel, setPanel] = useState<Panel | null>(null);
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);
  useEffect(() => {
    let live = true;
    apiFetch(`/circles/${person.id}`)
      .then(async (r) => { if (live && r.ok) setPanel(await r.json()); })
      .catch(() => undefined);
    return () => { live = false; };
  }, [person.id]);

  async function act(path: string, body: object | undefined, done: string) {
    const response = await apiFetch(`/circles/${person.id}/${path}`, { method: "POST", body: JSON.stringify(body ?? {}) });
    if (response.ok) {
      setPanel(await response.json());
      setMessage({ kind: "status", text: done });
    } else setMessage({ kind: "alert", text: await problem(response) });
  }

  return (
    <section aria-label={`${person.name}'s Circle`} className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-stone-50 p-3">
      <h3 className="text-base font-semibold text-stone-900">{person.name}'s Circle</h3>
      {message && <p role={message.kind === "alert" ? "alert" : "status"} className="rounded-lg bg-white px-3 py-2 text-sm text-stone-800">{message.text}</p>}
      {panel && panel.households.length === 0 && <p className="text-base text-stone-600">Nothing in this Circle yet.</p>}
      <ul aria-label="Circle" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white empty:hidden">
        {(panel?.households ?? []).map((h) => (
          <li key={h.id} data-testid="circle-entry" className="flex flex-col gap-1 px-3 py-3">
            <span className="text-base font-medium text-stone-900">{h.name}</span>
            <span className="text-sm text-stone-600">
              {SIDE_LABELS[h.default_side]} · {h.guest_count === 1 ? "1 Guest" : `${h.guest_count} Guests`}
              {h.proposer && ` · Proposer: ${h.proposer.name}`}
            </span>
            <Reasons reasons={h.reasons} />
            <span className="flex flex-wrap gap-2 pt-1">
              {h.entry !== "own" && (
                <button type="button" aria-label={`Make ${h.name} their Own Household`} onClick={() => act("own", { household_id: h.id }, "Marked as their Own Household.")} className="rounded-lg border border-stone-300 px-3 py-1.5 text-sm font-medium text-stone-800">
                  Make Own Household
                </button>
              )}
              {h.entry && (
                <button type="button" aria-label={`Remove ${h.name} from the Circle`} onClick={() => act(`households/${h.id}/remove`, undefined, "Removed. They lose access on their next request.")} className="rounded-lg border border-rose-300 px-3 py-1.5 text-sm font-medium text-rose-800">
                  Remove
                </button>
              )}
            </span>
          </li>
        ))}
      </ul>
      {person.active ? (
        <AddHousehold personId={person.id} onChanged={setPanel} say={(text) => setMessage({ kind: text.startsWith("Added") ? "status" : "alert", text })} />
      ) : (
        <p className="text-sm text-stone-600">Deactivated. Change the Proposer of their Households to hand them over.</p>
      )}
    </section>
  );
}

/** `/circles`: who has a Circle (null: not loaded; false: refused, no Manage Circles). */
export function useCirclePeople(): Person[] | null | false {
  const [people, setPeople] = useState<Person[] | null | false>(null);
  useEffect(() => {
    let live = true;
    apiFetch("/circles")
      .then(async (r) => { if (live) setPeople(r.ok ? (await r.json()).people : false); })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);
  return people;
}

/** The Inviter's Circle panel on People (given the people from `useCirclePeople`). */
export function CirclesPanel({ people }: { people: Person[] }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <section aria-labelledby="circles-heading" className="flex flex-col gap-3">
      <h2 id="circles-heading" className="text-lg font-semibold text-stone-900">Inviters' Circles</h2>
      <p className="text-sm text-stone-500">Each person's Circle: the Households they can help and send to. Open one to add or remove a Household.</p>
      <ul aria-label="Circles" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        {people.map((p) => (
          <li key={p.id} data-testid="circle-person" className="flex flex-col gap-2 px-4 py-3">
            <button type="button" aria-expanded={open === p.id} onClick={() => setOpen(open === p.id ? null : p.id)} className="flex flex-col items-start gap-0.5 text-left">
              <span className="text-base font-medium text-stone-900">{p.name}{!p.active && " (deactivated)"}</span>
              <span className="text-sm text-stone-600">
                {p.circle_size === 1 ? "1 Household" : `${p.circle_size} Households`}
                {p.quota !== null && ` · Quota ${p.used} of ${p.quota}`}
                {` · ${ROLES[p.role] ?? p.role}`}
              </span>
            </button>
            {open === p.id && <PersonCircle key={p.id} person={p} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Change Proposer on the Admin Household screen: the new Proposer's Quota is checked by the API. */
export function ChangeProposer({ householdId, currentId, onChanged }: { householdId: string; currentId?: string; onChanged: (name: string, id: string) => void }) {
  const access = useMyAccess();
  const [open, setOpen] = useState(false);
  const [people, setPeople] = useState<Person[]>([]);
  const [chosen, setChosen] = useState("");
  const [problemText, setProblemText] = useState("");
  const [busy, setBusy] = useState(false);
  const allowed = access?.permissions.includes("manage_circles") ?? false;

  useEffect(() => {
    if (!open) return;
    let live = true;
    apiFetch("/circles")
      .then(async (r) => { if (live && r.ok) setPeople(((await r.json()).people as Person[]).filter((p) => p.active && p.quota !== null && p.id !== currentId)); })
      .catch(() => undefined);
    return () => { live = false; };
  }, [open, currentId]);

  if (!allowed) return null;
  if (!open) return <button type="button" onClick={() => setOpen(true)} className={secondary}>Change Proposer</button>;

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblemText("");
    try {
      const response = await apiFetch(`/circles/households/${householdId}/proposer`, { method: "POST", body: JSON.stringify({ proposer_id: chosen }) });
      if (response.ok) {
        const body = await response.json();
        onChanged(body.proposer.name, body.proposer.id);
        setOpen(false);
        setChosen("");
      } else setProblemText(await problem(response));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} aria-label="Change Proposer" className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <label className="flex flex-col gap-1 text-sm text-stone-600">
        New Proposer
        <select value={chosen} onChange={(e) => setChosen(e.target.value)} className={field}>
          <option value="">Choose a person</option>
          {people.map((p) => (
            <option key={p.id} value={p.id}>{p.name} ({p.used} of {p.quota})</option>
          ))}
        </select>
      </label>
      <p className="text-sm text-stone-500">The Household counts against their Quota from now on, and joins their Circle on their next request.</p>
      {problemText && <p role="alert" className="text-sm text-rose-800">{problemText}</p>}
      <div className="flex gap-2">
        <button type="submit" disabled={busy || !chosen} className={primary}>Change Proposer</button>
        <button type="button" onClick={() => setOpen(false)} className={secondary}>Cancel</button>
      </div>
    </form>
  );
}
