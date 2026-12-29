import { useCallback, useEffect, useState } from "react";
import { apiFetch, type ApiInit } from "./api";
import { NoPermission } from "./NoPermission";
import { ASSIGNABLE_ROLES, ROLE_LABELS } from "./roles";
import { navigate } from "./router";

// Enter RSVPs: asking for it (any allowed person, on My access) and the Super Admin's rules, queue and
// revoking (`/rsvp-access`). Who may ask, and every decision, is the API's; this only shows it.

type Request = { id: string; status: "requested" | "approved" | "declined"; status_label: string; reason: string; requested_at: string; decision_note: string | null };
type Standing = { may_ask: boolean; in_rules: boolean; holds: boolean; request: Request | null };
type Rules = { default_roles: string[]; requester_roles: string[]; requester_people: { id: string; name: string; role: string }[] };
type QueueItem = Request & { person: { id: string; name: string; role: string }; decided_by: string | null };
type Holder = { id: string; name: string; role: string; source: string; grant_id?: string };
type Person = { id: string; name: string; role: string; active: boolean };

const ROLE_KEYS = ASSIGNABLE_ROLES;
const WHERE: Record<string, string> = { super_admin: "Super Admin", role_default: "Role default", granted: "Granted", via_request: "Via request" };
const PROBLEMS: Record<string, string> = {
  request_pending: "You already have a request waiting.",
  already_holds: "You can already enter RSVPs.",
  forbidden: "You don't have permission to do this.",
  reason_required: "Say briefly why you need it.",
  already_decided: "That request was already decided.",
  already_held_by_role: "Their Role already has it.",
  person_not_active: "That person is deactivated.",
};
const input = "rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900";
const primary = "rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60";
const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

async function problemOf(response: Response): Promise<string> {
  const { error } = await response.json().catch(() => ({ error: "" }));
  return PROBLEMS[error] ?? "That didn't work. Try again.";
}

/** On My access: ask for Enter RSVPs and see Requested, Approved or Declined. Shows nothing to people outside the rules. */
export function RsvpRequestCard() {
  const [standing, setStanding] = useState<Standing | null>(null);
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState("");

  const load = useCallback(async () => {
    const response = await apiFetch("/rsvp-access/mine");
    if (response.ok) setStanding(await response.json());
  }, []);
  useEffect(() => {
    (async () => load())().catch(() => undefined);
  }, [load]);

  if (!standing || (!standing.in_rules && !standing.request) || (standing.holds && standing.request?.status !== "approved")) return null;
  const { request } = standing;

  async function ask(e: React.FormEvent) {
    e.preventDefault();
    setProblem("");
    const response = await apiFetch("/rsvp-access/requests", { method: "POST", body: JSON.stringify({ reason }) });
    if (response.ok) {
      setReason("");
      await load();
    } else setProblem(await problemOf(response));
  }

  return (
    <section aria-labelledby="rsvp-heading" data-testid="rsvp-request" className="flex flex-col gap-3">
      <h2 id="rsvp-heading" className="text-lg font-semibold text-stone-900">Enter RSVPs</h2>
      <div className="flex flex-col gap-2 rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
        <p className="text-sm text-stone-600">Record attendance, ages and Health Notes on a Household's behalf, and see its travel, stay and transfer answers. The Super Admin decides each request.</p>
        {request && (
          <p className="text-base text-stone-900">
            <span data-testid="rsvp-status" className="rounded-full bg-rose-50 px-2 py-0.5 text-sm font-medium text-rose-700">{request.status_label}</span>{" "}
            <span className="text-sm text-stone-500">asked {when(request.requested_at)}</span>
          </p>
        )}
        {request?.status === "declined" && request.decision_note && <p className="text-sm text-stone-700">Note from the Super Admin: “{request.decision_note}”</p>}
        {request?.status === "requested" && <p className="text-sm text-stone-600">You'll be able to enter RSVPs as soon as it's approved.</p>}
        {standing.may_ask && (
          <form onSubmit={ask} aria-label="Ask for Enter RSVPs" className="flex flex-col gap-2">
            <label className="flex flex-col gap-1 text-sm text-stone-600">
              Why do you need it?
              <input value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} placeholder="e.g. I phone the Bride's Side elders" className={input} />
            </label>
            <button type="submit" disabled={!reason.trim()} className={primary}>{request?.status === "declined" ? "Ask again" : "Ask for Enter RSVPs"}</button>
          </form>
        )}
        {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
      </div>
    </section>
  );
}

/** `/rsvp-access` (Super Admin): the rules, the queue, and who holds it with a way to take it away. */
export function RsvpAccessAdmin() {
  const [rules, setRules] = useState<Rules | null>(null);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [holders, setHolders] = useState<Holder[]>([]);
  const [people, setPeople] = useState<Person[]>([]);
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");
  const [denied, setDenied] = useState(false);

  const load = useCallback(async () => {
    const [r, q, h, p] = await Promise.all([
      apiFetch("/rsvp-access/rules"), apiFetch("/rsvp-access/requests"),
      apiFetch("/access/holders?permission=enter_rsvps"), apiFetch("/access/people"),
    ]);
    if (r.status === 403 || q.status === 403) return setDenied(true);
    if (r.ok) setRules(await r.json());
    if (q.ok) setQueue((await q.json()).requests);
    if (h.ok) setHolders((await h.json()).permissions[0]?.holders ?? []);
    if (p.ok) setPeople((await p.json()).people);
  }, []);
  useEffect(() => {
    (async () => load())().catch(() => undefined);
  }, [load]);

  async function send(path: string, init: ApiInit, done: string) {
    setNotice("");
    setProblem("");
    const response = await apiFetch(path, init);
    if (response.ok) {
      setNotice(done);
      await load();
    } else setProblem(await problemOf(response));
  }
  const save = (change: { default_roles?: string[]; requester_roles?: string[]; requester_people?: string[] }, done: string) =>
    send("/rsvp-access/rules", { method: "PUT", body: JSON.stringify(change) }, done);
  const toggle = (list: string[], role: string) => (list.includes(role) ? list.filter((r) => r !== role) : [...list, role]);

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  const waiting = queue.filter((i) => i.status === "requested");
  const decided = queue.filter((i) => i.status !== "requested");
  const named = new Set(rules?.requester_people.map((p) => p.id));
  const nameable = people.filter((p) => p.active && p.role !== "super_admin" && !named.has(p.id));

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }} className="text-sm text-rose-700">← Home</a>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Enter RSVPs</h1>
        <p className="mt-1 text-base text-stone-600">Who holds it by default, who may ask, and the requests waiting for you.</p>
      </header>
      {notice && <p role="status" className="text-sm text-stone-700">{notice}</p>}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}

      <section aria-labelledby="queue-heading" className="flex flex-col gap-3">
        <h2 id="queue-heading" className="text-lg font-semibold text-stone-900">Requests ({waiting.length})</h2>
        <ul aria-label="Requests waiting" className="flex flex-col gap-2">
          {waiting.map((i) => <Waiting key={i.id} item={i} decide={(verb, note) => send(`/rsvp-access/requests/${i.id}/${verb}`, { method: "POST", body: JSON.stringify({ note }) }, verb === "approve" ? `Approved ${i.person.name}. They can enter RSVPs now.` : `Declined ${i.person.name}.`)} />)}
          {waiting.length === 0 && <li className="text-sm text-stone-500">Nothing waiting.</li>}
        </ul>
        {decided.length > 0 && (
          <details className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-sm shadow-sm">
            <summary className="font-medium text-stone-900">Decided ({decided.length})</summary>
            <ul className="mt-2 flex flex-col gap-2">
              {decided.map((i) => (
                <li key={i.id} data-testid="decided">
                  <p className="text-stone-900">{i.person.name} · {i.status_label}{i.decided_by ? ` by ${i.decided_by}` : ""}</p>
                  <p className="text-stone-600">“{i.reason}”{i.decision_note ? ` — ${i.decision_note}` : ""}</p>
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>

      <section aria-labelledby="rules-heading" className="flex flex-col gap-3">
        <h2 id="rules-heading" className="text-lg font-semibold text-stone-900">Rules</h2>
        {rules && (
          <>
            <fieldset className="flex flex-col gap-1 rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
              <legend className="px-1 text-base font-medium text-stone-900">Holds it by default</legend>
              {ROLE_KEYS.map((r) => (
                <label key={r} className="flex items-center gap-3 py-1 text-base text-stone-800">
                  <input type="checkbox" checked={rules.default_roles.includes(r)} onChange={() => save({ default_roles: toggle(rules.default_roles, r) }, `${ROLE_LABELS[r]}s ${rules.default_roles.includes(r) ? "no longer hold" : "now hold"} Enter RSVPs.`)} className="size-5" />
                  {ROLE_LABELS[r]}
                </label>
              ))}
              <p className="text-sm text-stone-500">Taking a Role out removes it from everyone with that Role. A Role default can't be taken from one person.</p>
            </fieldset>
            <fieldset className="flex flex-col gap-1 rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
              <legend className="px-1 text-base font-medium text-stone-900">May ask for it</legend>
              {ROLE_KEYS.map((r) => (
                <label key={r} className="flex items-center gap-3 py-1 text-base text-stone-800">
                  <input type="checkbox" checked={rules.requester_roles.includes(r)} onChange={() => save({ requester_roles: toggle(rules.requester_roles, r) }, "Saved who may ask.")} className="size-5" />
                  {ROLE_LABELS[r]}
                </label>
              ))}
              <p className="mt-1 text-sm text-stone-600">Named people</p>
              <ul className="flex flex-col gap-1">
                {rules.requester_people.map((p) => (
                  <li key={p.id} className="flex items-center justify-between gap-2 text-base text-stone-800">
                    {p.name}
                    <button type="button" aria-label={`Stop ${p.name} asking`} onClick={() => save({ requester_people: rules.requester_people.filter((x) => x.id !== p.id).map((x) => x.id) }, "Saved who may ask.")} className="rounded-lg border border-stone-300 px-3 py-1 text-sm">Remove</button>
                  </li>
                ))}
              </ul>
              <select aria-label="Add a named person" value="" onChange={(e) => e.target.value && save({ requester_people: [...(rules.requester_people.map((x) => x.id)), e.target.value] }, "Saved who may ask.")} className={input}>
                <option value="">Add a person…</option>
                {nameable.map((p) => <option key={p.id} value={p.id}>{p.name} ({ROLE_LABELS[p.role] ?? p.role})</option>)}
              </select>
            </fieldset>
          </>
        )}
      </section>

      <section aria-labelledby="holders-heading" className="flex flex-col gap-3">
        <h2 id="holders-heading" className="text-lg font-semibold text-stone-900">Who holds it</h2>
        <ul aria-label="Who holds Enter RSVPs" className="flex flex-col gap-2">
          {holders.filter((h) => h.source !== "super_admin").map((h) => (
            <li key={`${h.id}-${h.source}`} data-testid="rsvp-holder" className="rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
              <p className="text-base font-medium text-stone-900">{h.name}</p>
              <p className="text-sm text-stone-600">{WHERE[h.source] ?? h.source}</p>
              {h.grant_id && <RevokeButton name={h.name} onRevoke={(note) => send(`/access/grants/${h.grant_id}/revoke`, { method: "POST", body: JSON.stringify({ note }) }, `Took Enter RSVPs from ${h.name}.`)} />}
            </li>
          ))}
          {holders.filter((h) => h.source !== "super_admin").length === 0 && <li className="text-sm text-stone-500">Nobody besides you.</li>}
        </ul>
      </section>
    </main>
  );
}

function Waiting({ item, decide }: { item: QueueItem; decide: (verb: "approve" | "decline", note: string) => void }) {
  const [note, setNote] = useState("");
  return (
    <li data-testid="waiting" className="flex flex-col gap-2 rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
      <p className="text-base font-medium text-stone-900">{item.person.name} <span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">{ROLE_LABELS[item.person.role] ?? item.person.role}</span></p>
      <p className="text-base text-stone-800">“{item.reason}”</p>
      <p className="text-xs text-stone-500">Asked {when(item.requested_at)}</p>
      <input aria-label={`Note for ${item.person.name} (optional)`} value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} placeholder="Note if declining (optional)" className={input} />
      <div className="grid grid-cols-2 gap-2">
        <button onClick={() => decide("approve", note)} aria-label={`Approve ${item.person.name}`} className={primary}>Approve</button>
        <button onClick={() => decide("decline", note)} aria-label={`Decline ${item.person.name}`} className="rounded-xl border border-rose-700 bg-white px-4 py-3 text-base font-medium text-rose-700">Decline</button>
      </div>
    </li>
  );
}

function RevokeButton({ name, onRevoke }: { name: string; onRevoke: (note: string) => void }) {
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState("");
  if (!asking) return <button onClick={() => setAsking(true)} aria-label={`Revoke from ${name}`} className="mt-1 rounded-lg border border-rose-300 px-3 py-1.5 text-sm font-medium text-rose-700">Revoke</button>;
  return (
    <div className="mt-2 flex flex-col gap-2">
      <input aria-label="Note (optional)" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" className={input} />
      <button onClick={() => onRevoke(note)} className="rounded-xl bg-rose-700 px-4 py-2 text-base font-medium text-white">Confirm revoke</button>
    </div>
  );
}
