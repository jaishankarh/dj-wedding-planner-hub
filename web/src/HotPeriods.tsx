import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { Page, card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// Hot Periods (Spec 4.5, #185): the stretches of time the app keeps itself ready for. An Admin (Manage Hot
// Periods) adds, changes, switches off and deletes them; each shows its state and whether its schedule is
// in place, with a Retry when the scheduler didn't answer. Times are India time. The API decides every call.

export type HotPeriod = {
  id: string;
  name: string;
  starts_at: string; // "2027-01-05T18:00+05:30"
  ends_at: string;
  enabled: boolean;
  state: "upcoming" | "active" | "ended" | "off";
  schedule: "in_place" | "not_in_place" | "deleted";
  ceremony_id: string | null; // set for a Ceremony's default Hot Period (#193)
  ceremony_name: string | null;
};

const STATE_LABELS: Record<HotPeriod["state"], string> = { upcoming: "Upcoming", active: "Active now", ended: "Ended", off: "Switched off" };
const STATE_STYLES: Record<HotPeriod["state"], string> = {
  upcoming: "bg-sky-50 text-sky-800",
  active: "bg-emerald-50 text-emerald-800",
  ended: "bg-stone-100 text-stone-600",
  off: "bg-stone-100 text-stone-600",
};

const PROBLEMS: Record<string, string> = {
  invalid_name: "Give it a short name (up to 80 characters).",
  invalid_time: "Choose a start and an end.",
  ends_before_start: "It has to end after it starts.",
  ends_in_the_past: "That has already ended. Choose a time that hasn't passed.",
  too_long: "A Hot Period can last at most 14 days.",
  already_ended: "It has ended, so it can't change any more.",
  scheduler_unavailable: "The scheduler didn't answer, so it was switched off and not deleted. Press Retry, then delete it again.",
  not_found: "That isn't there any more.",
};
const problem = (code: string | undefined) => PROBLEMS[code ?? ""] ?? "That didn't work. Try again.";

const clock = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

/** "Tue, 5 Jan, 6:00 pm to Wed, 6 Jan, 12:00 am" */
const range = (p: Pick<HotPeriod, "starts_at" | "ends_at">) => `${clock(p.starts_at)} to ${clock(p.ends_at)}`;

/** The value of a datetime-local field for an API time ("2027-01-05T18:00+05:30" → "2027-01-05T18:00"). */
const field = (iso: string) => iso.slice(0, 16);

function ScheduleLine({ p, busy, onRetry }: { p: HotPeriod; busy: boolean; onRetry: () => void }) {
  if (p.schedule === "not_in_place") {
    return (
      <div className="flex flex-col gap-2 rounded-lg bg-amber-50 px-3 py-2">
        <p data-testid="schedule" className="text-sm font-medium text-amber-900">Schedule not in place. The app isn't being kept ready for this one.</p>
        <button type="button" onClick={onRetry} disabled={busy} className={secondary} aria-label={`Retry ${p.name}`}>
          Retry
        </button>
      </div>
    );
  }
  if (p.schedule === "in_place") return <p data-testid="schedule" className="text-sm text-emerald-800">Schedule in place: a ping every 5 minutes.</p>;
  return <p data-testid="schedule" className="text-sm text-stone-600">{p.state === "ended" ? "Ended: no schedule." : "No schedule while switched off."}</p>;
}

export function HotPeriods() {
  const access = useMyAccess();
  const [periods, setPeriods] = useState<HotPeriod[] | null>(null);
  const [editing, setEditing] = useState<HotPeriod | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [starts, setStarts] = useState("");
  const [ends, setEnds] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);

  const [reloads, setReloads] = useState(0);
  const load = async () => setReloads((n) => n + 1);
  useEffect(() => {
    let live = true;
    apiFetch("/hot-periods")
      .then(async (r) => (live && r.ok ? setPeriods((await r.json()).hot_periods) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [reloads]);

  if (access && !access.permissions.includes("manage_hot_periods")) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  function startEditing(p: HotPeriod | null, keepMessage = false) {
    setEditing(p);
    setName(p?.name ?? "");
    setStarts(p ? field(p.starts_at) : "");
    setEnds(p ? field(p.ends_at) : "");
    if (!keepMessage) setMessage(null);
  }

  async function call(path: string, init: { method: string; body?: string }, done: string) {
    setBusy(true);
    try {
      const response = await apiFetch(path, init);
      if (response.ok || response.status === 201 || response.status === 204) {
        const saved = response.status === 204 ? null : ((await response.json().catch(() => null)) as HotPeriod | null);
        const text = saved?.schedule === "not_in_place" ? "Saved, but its schedule is not in place. Press Retry." : done;
        setMessage({ kind: saved?.schedule === "not_in_place" ? "alert" : "status", text });
        await load();
        return true;
      }
      const answer = await response.json().catch(() => ({}));
      setMessage({ kind: "alert", text: problem(answer.error) });
      await load();
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const body = JSON.stringify(editing?.ceremony_id ? { starts_at: starts, ends_at: ends } : { name, starts_at: starts, ends_at: ends });
    const ok = editing
      ? await call(`/hot-periods/${editing.id}`, { method: "PATCH", body }, `Saved ${name.trim()}.`)
      : await call("/hot-periods", { method: "POST", body }, `Added ${name.trim()}.`);
    if (ok) startEditing(null, true);
  }

  const toggle = (p: HotPeriod) =>
    call(`/hot-periods/${p.id}`, { method: "PATCH", body: JSON.stringify({ enabled: !p.enabled }) }, p.enabled ? `Switched off ${p.name}.` : `Switched on ${p.name}.`);
  const retry = (p: HotPeriod) => call(`/hot-periods/${p.id}/retry`, { method: "POST" }, `Retried ${p.name}.`);
  async function remove(p: HotPeriod) {
    setConfirming(null);
    if (await call(`/hot-periods/${p.id}`, { method: "DELETE" }, `Deleted ${p.name}.`) && editing?.id === p.id) startEditing(null, true);
  }

  const ceremonyDays = (periods ?? []).filter((p) => p.ceremony_id);
  const handMade = (periods ?? []).filter((p) => !p.ceremony_id);
  const renderOne = (p: HotPeriod) => (

          <article key={p.id} data-testid="hot-period" className={card}>
            <div className="flex items-start justify-between gap-3">
              <h3 className="text-lg font-semibold text-stone-900">{p.ceremony_name ?? p.name}</h3>
              <span data-testid="state" className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${STATE_STYLES[p.state]}`}>{STATE_LABELS[p.state]}</span>
            </div>
            <p className="text-sm text-stone-700">{range(p)}</p>
            <ScheduleLine p={p} busy={busy} onRetry={() => retry(p)} />
            {p.state !== "ended" && (
              <div className="flex flex-wrap gap-2">
                <button type="button" className={secondary} disabled={busy} onClick={() => startEditing(p)} aria-label={`Edit ${p.name}`}>Edit</button>
                <button type="button" className={secondary} disabled={busy} onClick={() => toggle(p)} aria-label={`${p.enabled ? "Switch off" : "Switch on"} ${p.name}`}>
                  {p.enabled ? "Switch off" : "Switch on"}
                </button>
              </div>
            )}
            {p.ceremony_id ? (
              <p className="text-sm text-stone-600">Follows the Ceremony's date. Switch it off to skip this day.</p>
            ) : confirming === p.id ? (
              <div className="flex flex-col gap-2 rounded-lg border border-stone-200 p-3">
                <p className="text-sm text-stone-800">Delete {p.name}? Its schedule goes too.</p>
                <div className="flex gap-2">
                  <button type="button" className={primary} disabled={busy} onClick={() => remove(p)} aria-label={`Yes, delete ${p.name}`}>Yes, delete</button>
                  <button type="button" className={secondary} onClick={() => setConfirming(null)}>Keep it</button>
                </div>
              </div>
            ) : (
              <button type="button" className="self-start text-sm font-medium text-rose-700" onClick={() => setConfirming(p.id)} aria-label={`Delete ${p.name}`}>Delete</button>
            )}
          </article>
  );

  return (
    <Page eyebrow="Setup" title="Hot Periods" back={{ to: "/", label: "Home" }}>
      <p className="text-sm text-stone-600">
        While a Hot Period lasts, the app pings itself every 5 minutes so it answers at once. Add one for a Bulk send evening or a wedding day. Times are India time.
      </p>
      {message && <p role={message.kind} className={`rounded-xl border px-4 py-3 text-base ${message.kind === "alert" ? "border-amber-300 bg-amber-50 text-amber-900" : "border-stone-200 bg-white text-stone-800"}`}>{message.text}</p>}

      <section aria-label="Hot Periods" className="flex flex-col gap-3">
        {periods === null && <p className="text-sm text-stone-500">…</p>}
        {periods?.length === 0 && <p data-testid="none" className="text-sm text-stone-600">No Hot Periods yet.</p>}
        {ceremonyDays.length > 0 && (
          <>
            <h2 className="text-base font-semibold text-stone-900">Ceremony days</h2>
            <p className="text-sm text-stone-600">On by default for each Ceremony with a date, 6:00 am to 11:59 pm. They move when a Schedule Change is confirmed.</p>
            {ceremonyDays.map(renderOne)}
          </>
        )}
        {(ceremonyDays.length > 0 && handMade.length > 0) && <h2 className="text-base font-semibold text-stone-900">Added by hand</h2>}
        {handMade.map(renderOne)}
      </section>

      <form onSubmit={save} className={card} aria-label={editing ? `Change ${editing.name}` : "Add a Hot Period"}>
        <h2 className="text-lg font-semibold text-stone-900">{editing ? `Change ${editing.name}` : "Add a Hot Period"}</h2>
        {!editing?.ceremony_id && (
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            Name
            <input className={input} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="Bulk send evening" required />
          </label>
        )}
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
          Starts
          <input type="datetime-local" className={input} value={starts} onChange={(e) => setStarts(e.target.value)} required />
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
          Ends
          <input type="datetime-local" className={input} value={ends} onChange={(e) => setEnds(e.target.value)} required />
        </label>
        <div className="flex gap-2">
          <button type="submit" className={primary} disabled={busy}>{editing ? "Save changes" : "Add Hot Period"}</button>
          {editing && <button type="button" className={secondary} onClick={() => startEditing(null)}>Cancel</button>}
        </div>
      </form>
    </Page>
  );
}
