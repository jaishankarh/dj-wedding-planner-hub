import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { CHANNEL_LABELS, LANGUAGE_LABELS, problemOf, SIDE_LABELS } from "./householdLabels";
import { card, input, label, Link, primary, secondary, Select } from "./householdUi";
import { NoPermission } from "./NoPermission";
import { navigate } from "./router";
import { day, StatusBadge } from "./Proposals";

// The Acceptance Queue (Spec 2.2, #127): /acceptance-queue lists, oldest first, the Proposed
// Households a person may accept for (Accept Households: their Inviters' and their own; Accept for
// Anyone: all), and /acceptance-queue/<id> shows one with its notes and history, with one-tap Accept
// and Reject. Staff screen: English only, 390 px phone first. The API decides who may; this shows its answers.

type Person = { id: string; name: string; note?: string | null; proposed_at?: string | null; may_accept_for?: boolean };
type Flags = { several_matches: boolean; shares_accepted_household: boolean };
type Item = { id: string; name: string; proposed_at: string | null; guest_count: number; proposers: Person[]; flags?: Flags };

const SHARES = "Shares a Contact with an accepted Household";

function Flag({ children }: { children: string }) {
  return <span className="w-fit rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">{children}</span>;
}

/** `/acceptance-queue`. */
export function AcceptanceQueue() {
  const [rows, setRows] = useState<Item[] | null>(null);
  const [refused, setRefused] = useState(false);
  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch("/acceptance-queue");
      if (!live) return;
      if (response.status === 403) return setRefused(true);
      if (response.ok) setRows((await response.json()).queue);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/" className="text-sm text-rose-700">← Home</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Acceptance Queue</h1>
        {rows && <p className="mt-1 text-sm text-stone-500">{rows.length === 1 ? "1 proposal waiting, oldest first" : `${rows.length} proposals waiting, oldest first`}</p>}
      </header>
      {refused ? <NoPermission /> : (
        <>
          {rows && rows.length === 0 && <p className="text-base text-stone-600">Nothing is waiting for you.</p>}
          <ul aria-label="Acceptance Queue" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm empty:hidden">
            {(rows ?? []).map((h) => (
              <li key={h.id} data-testid="queued">
                <Link to={`/acceptance-queue/${h.id}`} className="flex flex-col gap-1 px-4 py-3">
                  <span className="text-base font-medium text-stone-900">{h.name}</span>
                  <span className="text-sm text-stone-600">
                    {h.guest_count === 1 ? "1 Guest" : `${h.guest_count} Guests`} · proposed by {h.proposers.map((p) => p.name).join(", ")}
                  </span>
                  <span className="text-sm text-stone-500">Proposed {day(h.proposed_at)}</span>
                  {h.proposers.length > 1 && <Flag>Merged: several proposers</Flag>}
                  {h.flags?.shares_accepted_household && <Flag>{SHARES}</Flag>}
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}

type Detail = {
  id: string; name: string; status: string; default_side: string; preferred_language: string; preferred_channel: string | null;
  contacts: { id: string; kind: string; value: string | null; added_by: { name: string } | null; also_given_by?: { name: string }[] }[];
  guests: { id: string; name: string; side: string; added_by: { name: string } | null }[];
  proposers: Person[];
  flags: Flags;
  shares_with_accepted: { id: string; name: string }[];
  earlier_rejections: { at: string; note: string | null; by: { name: string } | null }[];
  history: { event: string; at: string; note: string | null; actor: { name: string } | null }[];
};

const EVENTS: Record<string, string> = { proposed: "Proposed", edited: "Edited", withdrawn: "Withdrawn", accepted: "Accepted", rejected: "Rejected", merged: "Merged", split: "Split", joined: "Joined", proposer_changed: "Proposer changed" };

/** `/acceptance-queue/<id>`: the proposal, with Accept and Reject. */
export function AcceptanceDetail({ id }: { id: string }) {
  const [d, setD] = useState<Detail | null>(null);
  const [missing, setMissing] = useState(false);
  const [under, setUnder] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");
  const [moving, setMoving] = useState<string[]>([]);

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/acceptance-queue/${id}`);
      if (!live) return;
      if (response.status === 404 || response.status === 403) return setMissing(true);
      if (response.ok) {
        const body: Detail = await response.json();
        setD(body);
        setUnder((body.proposers.find((p) => p.may_accept_for) ?? body.proposers[0])?.id ?? "");
      }
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id]);

  async function decide(path: string, body: unknown) {
    setProblem("");
    const response = await apiFetch(`/acceptance-queue/${id}/${path}`, { method: "POST", body: JSON.stringify(body) });
    if (response.ok) navigate("/acceptance-queue");
    else setProblem(await problemOf(response, { proposer_id: "The Proposer" }));
  }

  async function split() {
    setProblem("");
    const response = await apiFetch(`/acceptance-queue/${id}/split`, { method: "POST", body: JSON.stringify({ proposer_ids: moving }) });
    if (response.ok) navigate(`/acceptance-queue/${(await response.json()).id}`);
    else setProblem(await problemOf(response, { proposer_ids: "Who to move" }));
  }

  if (missing) return <main className="mx-auto max-w-md px-4 py-8"><p>That proposal isn't there.</p><Link to="/acceptance-queue" className="text-rose-700">← Acceptance Queue</Link></main>;
  if (!d) return <main className="mx-auto max-w-md px-4 py-8" />;
  const decided = d.status !== "proposed";
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/acceptance-queue" className="text-sm text-rose-700">← Acceptance Queue</Link>
        <h1 className="mt-1 flex items-start justify-between gap-2 text-2xl font-semibold text-stone-900">{d.name} <StatusBadge status={d.status} /></h1>
        <p className="mt-1 text-sm text-stone-500">
          {SIDE_LABELS[d.default_side]} · {LANGUAGE_LABELS[d.preferred_language]} · {d.preferred_channel ? CHANNEL_LABELS[d.preferred_channel] : "No Channel yet"}
        </p>
      </header>
      {d.earlier_rejections.length > 0 && (
        <section aria-label="Earlier Rejection" className="rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
          {d.earlier_rejections.map((r, i) => (
            <p key={i}>The same family was rejected on {day(r.at)} by {r.by?.name ?? "someone"}{r.note ? `: ${r.note}` : "."}</p>
          ))}
        </section>
      )}
      {(d.flags.several_matches || d.flags.shares_accepted_household) && (
        <section aria-label="Flags" className="flex flex-col gap-1 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
          {d.flags.several_matches && <p>This matched several Proposed Households and was merged into the oldest. Check it is one family.</p>}
          {d.flags.shares_accepted_household && <p>{SHARES}: {d.shares_with_accepted.map((h) => h.name).join(", ")}.</p>}
        </section>
      )}
      <section aria-label="Proposers" className={card}>
        <h2 className="text-lg font-semibold text-stone-900">{d.proposers.length === 1 ? "Proposer" : "Proposers"}</h2>
        {d.proposers.map((p) => (
          <div key={p.id} data-testid="proposer">
            <p className="text-base font-medium text-stone-900">{p.name} <span className="text-sm font-normal text-stone-500">{day(p.proposed_at)}</span></p>
            {p.note && <p className="text-sm text-stone-700">{p.note}</p>}
          </div>
        ))}
      </section>
      <section aria-label="Contacts" className={card}>
        <h2 className="text-lg font-semibold text-stone-900">Contacts</h2>
        {d.contacts.map((c) => (
          <p key={c.id} className="text-base text-stone-800">
            {c.value ?? "Postal address"}
            {c.added_by && d.proposers.length > 1 && <span className="block text-sm text-stone-500">Added by {c.added_by.name}{c.also_given_by?.length ? `, also given by ${c.also_given_by.map((x) => x.name).join(", ")}` : ""}</span>}
          </p>
        ))}
      </section>
      <section aria-label="Guests" className={card}>
        <h2 className="text-lg font-semibold text-stone-900">Guests</h2>
        {d.guests.length === 0 && <p className="text-sm text-stone-500">No Guests listed yet.</p>}
        {d.guests.map((g) => <p key={g.id} className="text-base text-stone-800">{g.name} <span className="text-sm text-stone-500">{SIDE_LABELS[g.side]}{g.added_by && d.proposers.length > 1 ? ` · added by ${g.added_by.name}` : ""}</span></p>)}
      </section>
      {!decided && (
        <section aria-label="Decide" className={card}>
          {d.proposers.length > 1 && (
            <Select text="Accept under" value={under} onChange={setUnder} options={Object.fromEntries(d.proposers.filter((p) => p.may_accept_for).map((p) => [p.id, p.name]))} />
          )}
          <button type="button" onClick={() => decide("accept", { proposer_id: under })} className={primary}>Accept</button>
          {rejecting ? (
            <>
              <label className={label}>
                Note for the proposer (optional)
                <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={500} className={input} />
              </label>
              <button type="button" onClick={() => decide("reject", { note })} className="rounded-xl border border-rose-700 bg-white px-4 py-3 text-base font-medium text-rose-700">Confirm Reject</button>
            </>
          ) : (
            <button type="button" onClick={() => setRejecting(true)} className={secondary}>Reject</button>
          )}
          {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
        </section>
      )}
      {!decided && d.proposers.length > 1 && (
        <section aria-label="Split" className={card}>
          <h2 className="text-lg font-semibold text-stone-900">Split this proposal</h2>
          <p className="text-sm text-stone-600">If this is really two families sharing a Contact, move a proposer, with what they added, to a new proposal.</p>
          {d.proposers.filter((p) => p.may_accept_for).map((p) => (
            <label key={p.id} className="flex items-center gap-3 text-base text-stone-800">
              <input type="checkbox" className="h-5 w-5" checked={moving.includes(p.id)} onChange={(e) => setMoving(e.target.checked ? [...moving, p.id] : moving.filter((x) => x !== p.id))} />
              Move {p.name}
            </label>
          ))}
          <button type="button" disabled={moving.length === 0} onClick={split} className={secondary}>Split</button>
        </section>
      )}
      {!decided && d.shares_with_accepted.length > 0 && (
        <section aria-label="Join" className={card}>
          <h2 className="text-lg font-semibold text-stone-900">{SHARES}</h2>
          <p className="text-sm text-stone-600">Join the proposer to that Household (they will see only "Accepted", and nothing counts against their Quota), or accept this as a separate Household above.</p>
          {d.shares_with_accepted.map((h) => (
            <button key={h.id} type="button" onClick={() => decide("join", { household_id: h.id })} className={secondary}>Join to {h.name}</button>
          ))}
        </section>
      )}
      <section aria-label="Planning history" className={card}>
        <h2 className="text-lg font-semibold text-stone-900">History</h2>
        {d.history.map((h, i) => (
          <p key={i} className="text-sm text-stone-700">{EVENTS[h.event] ?? h.event} {day(h.at)} by {h.actor?.name ?? "someone"}{h.note ? `: ${h.note}` : ""}</p>
        ))}
      </section>
    </main>
  );
}
