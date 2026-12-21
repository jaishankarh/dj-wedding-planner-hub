import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { type Ceremony, FIELD_LABELS, type PlaceView, placeText, SCHEDULE_FIELDS, type Schedule, type ScheduleField, STATUS_LABELS, TBA_DATE, TBA_VENUE, fieldText, mayPropose, whenDone } from "./ceremonyText";
import { NoPermission } from "./NoPermission";
import { PlacePicker } from "./PlacePicker";
import { navigate } from "./router";
import { Go, Page, card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// Schedule Changes (Spec 3.1, #184): proposing one (any Admin or Manage Setup holder), the list, and the
// Super Admin's confirm screen with before, after and reach. The API decides every call.

export type Change = {
  id: string;
  ceremony: { id: string; name: string };
  status: string;
  before: Schedule;
  after: Schedule;
  changed: (ScheduleField | "venue_place_id")[];
  before_venue_place?: PlaceView | null;
  after_venue_place?: PlaceView | null;
  proposed_by: { id: string; name: string };
  proposed_at: string;
  reason: string | null;
  mine: boolean;
  decided_by: string | null;
  decided_at: string | null;
  decision_note: string | null;
  reach_seen: number | null;
};
type Preview = Change & { reach: number; no_invitations_sent_yet: boolean; stale: boolean };

const PROBLEMS: Record<string, string> = {
  date_in_past: "That date has already passed. Check the year.",
  invalid_date: "Choose a date.",
  invalid_time: "Choose a time.",
  time_without_date: "A start time needs a date.",
  invalid_venue: "A venue must be up to 120 characters.",
  unknown_venue_place: "That Place isn't there any more. Choose another.",
  venue_place_merged: "That Place was merged into another. Choose the Place it became.",
  venue_place_not_shared: "Only the wedding's shared Places can be a venue.",
  venue_place_wrong_kind: "Only a Place of kind venue or hotel can be a venue.",
  invalid_city: "A city must be 1 to 60 characters.",
  nothing_changes: "Nothing has changed. Change the date, time, venue or city first.",
  reason_required: "Say briefly why (for the Super Admin).",
  invalid_reason: "Keep the reason to 300 characters.",
  not_found: "That isn't there any more.",
  not_proposed: "This change has already been decided.",
  schedule_moved_since_proposal: "The schedule has changed since this was proposed, so it can't be confirmed. Ask for a new proposal, or make the change yourself.",
};
const problem = (code: string | undefined) => PROBLEMS[code ?? ""] ?? "That didn't work. Try again.";

/** "Date: Sun, 14 Feb 2027 → Mon, 15 Feb 2027", one line per changed field. */
export function ChangeLines({ change }: { change: { before: Schedule; after: Schedule; changed: Change["changed"]; before_venue_place?: PlaceView | null; after_venue_place?: PlaceView | null } }) {
  return (
    <ul className="text-sm text-stone-800">
      {change.changed.map((f) => (
        <li key={f}>
          {FIELD_LABELS[f]}: {f === "venue_place_id" ? `${placeText(change.before_venue_place)} → ${placeText(change.after_venue_place)}` : `${fieldText(f, change.before)} → ${fieldText(f, change.after)}`}
        </li>
      ))}
    </ul>
  );
}

// ---- Proposing ---------------------------------------------------------------------------------------

export function ProposeChange({ ceremonyId }: { ceremonyId: string }) {
  const access = useMyAccess();
  const [ceremony, setCeremony] = useState<Ceremony | null>(null);
  const [cities, setCities] = useState<string[]>([]);
  const [day, setDay] = useState("");
  const [dateTba, setDateTba] = useState(false);
  const [time, setTime] = useState("");
  const [venue, setVenue] = useState("");
  const [venueTba, setVenueTba] = useState(false);
  const [venuePlace, setVenuePlace] = useState<{ id: string; name: string } | null>(null);
  const [city, setCity] = useState("");
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string; waiting?: boolean } | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    let live = true;
    apiFetch(`/ceremonies/${ceremonyId}`)
      .then(async (r) => {
        if (!live || !r.ok) return;
        const c: Ceremony = await r.json();
        setCeremony(c);
        setDay(c.date ?? "");
        setDateTba(!c.date);
        setTime(c.start_time ?? "");
        setVenue(c.venue ?? "");
        setVenueTba(!c.venue);
        setVenuePlace(c.venue_place ? { id: c.venue_place.id, name: c.venue_place.name } : null);
        setCity(c.city);
      })
      .catch(() => undefined);
    apiFetch("/ceremony-kinds")
      .then(async (r) => (live && r.ok ? setCities((await r.json()).city_suggestions) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [ceremonyId]);

  if (access && !mayPropose(access.permissions)) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  const boss = access?.role === "super_admin";
  const back = { to: `/ceremonies/${ceremonyId}`, label: ceremony?.name ?? "Ceremony" };
  if (!ceremony) return <Page eyebrow="Schedule Change" title="…" back={back}>{null}</Page>;

  function body(): Record<string, string | null> {
    const wanted: Schedule = {
      date: dateTba ? null : day || null,
      start_time: dateTba ? null : time || null,
      venue: venueTba ? null : venue.trim() || null,
      city: city.trim(),
    };
    const out: Record<string, string | null> = {};
    for (const f of SCHEDULE_FIELDS) if (wanted[f] !== ceremony![f]) out[f] = wanted[f];
    if ((venuePlace?.id ?? null) !== (ceremony!.venue_place?.id ?? null)) out.venue_place_id = venuePlace?.id ?? null;
    if (reason.trim()) out.reason = reason;
    return out;
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const response = await apiFetch(`/ceremonies/${ceremonyId}/schedule-changes`, { method: "POST", body: JSON.stringify(body()) });
    const answer = await response.json().catch(() => ({}));
    if (response.status === 201) {
      if (boss) return navigate(`/schedule-changes/${answer.id}`);
      setDone(true);
      return setMessage({ kind: "status", text: "Proposed. The Super Admin will confirm it; you'll see its status under Schedule Changes." });
    }
    if (answer.error === "change_already_proposed") {
      return setMessage({ kind: "alert", text: `${ceremony!.name} already has a Schedule Change waiting for the Super Admin. Only one can wait at a time.`, waiting: true });
    }
    setMessage({ kind: "alert", text: problem(answer.error) });
  }

  return (
    <Page eyebrow={`Schedule Change · ${ceremony.name}`} title={boss ? "Change the schedule" : "Propose a Schedule Change"} back={back}>
      {!done && (
        <form onSubmit={submit} className={card}>
          <p className="text-sm text-stone-600">
            {boss ? "Change what's needed; you'll see before and after and how many Households it reaches before you confirm." : "Change what's needed and leave the rest. The Super Admin confirms it before anything changes."}
          </p>
          <label className="flex items-center gap-3 text-base text-stone-900">
            <input type="checkbox" checked={dateTba} onChange={(e) => setDateTba(e.target.checked)} />
            {TBA_DATE}
          </label>
          {!dateTba && (
            <>
              <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
                Date
                <input type="date" className={input} value={day} onChange={(e) => setDay(e.target.value)} />
              </label>
              <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
                Start time
                <input type="time" className={input} value={time} onChange={(e) => setTime(e.target.value)} />
              </label>
            </>
          )}
          <label className="flex items-center gap-3 text-base text-stone-900">
            <input type="checkbox" checked={venueTba} onChange={(e) => setVenueTba(e.target.checked)} />
            {TBA_VENUE}
          </label>
          {!venueTba && (
            <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
              Venue
              <input className={input} value={venue} maxLength={120} onChange={(e) => setVenue(e.target.value)} />
            </label>
          )}
          <div className="flex flex-col gap-2">
            <p className="text-sm font-medium text-stone-700">Venue place: <span className="font-normal text-stone-900">{venuePlace ? venuePlace.name : "None"}</span></p>
            <PlacePicker kind="venue" city={city.trim() || undefined} label="Choose the venue on the map (optional)" onPicked={(p) => setVenuePlace({ id: p.id, name: p.name })} />
            {venuePlace && <button type="button" onClick={() => setVenuePlace(null)} className={secondary}>Remove the venue place</button>}
          </div>
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            City
            <input className={input} list="proposal-cities" value={city} maxLength={60} onChange={(e) => setCity(e.target.value)} />
          </label>
          <datalist id="proposal-cities">
            {cities.map((c) => <option key={c} value={c} />)}
          </datalist>
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            {boss ? "Reason (optional)" : "Reason"}
            <textarea className={input} rows={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <button type="submit" className={primary}>{boss ? "Check and confirm" : "Propose"}</button>
        </form>
      )}
      {message && (
        <div className="flex flex-col gap-2">
          <p role={message.kind} className={message.kind === "alert" ? "text-sm text-red-700" : "rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-800"}>{message.text}</p>
          {message.waiting && <Go to="/schedule-changes" className="text-sm font-medium text-rose-700">See the waiting change</Go>}
        </div>
      )}
      {done && <Go to="/schedule-changes" className={secondary}>Schedule Changes</Go>}
    </Page>
  );
}

// ---- The list ----------------------------------------------------------------------------------------

export function ScheduleChangeList() {
  const access = useMyAccess();
  const [list, setList] = useState<Change[] | null>(null);
  const [denied, setDenied] = useState(false);

  useEffect(() => {
    let live = true;
    apiFetch("/schedule-changes")
      .then(async (r) => {
        if (!live) return;
        if (r.status === 403) return setDenied(true);
        if (r.ok) setList((await r.json()).changes);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  const boss = access?.role === "super_admin";
  const waiting = (list ?? []).filter((c) => c.status === "proposed");
  const decided = (list ?? []).filter((c) => c.status !== "proposed");
  return (
    <Page eyebrow="Setup" title="Schedule Changes" back={{ to: "/", label: "Home" }}>
      <section aria-labelledby="waiting-heading" className="flex flex-col gap-3">
        <h2 id="waiting-heading" className="text-lg font-semibold text-stone-900">{boss ? "Waiting for you" : "Waiting for the Super Admin"}</h2>
        {list && waiting.length === 0 && <p className="text-sm text-stone-500">Nothing is waiting.</p>}
        {waiting.map((c) => <ChangeCard key={c.id} change={c} confirmLink={boss} />)}
      </section>
      {decided.length > 0 && (
        <section aria-labelledby="decided-heading" className="flex flex-col gap-3">
          <h2 id="decided-heading" className="text-lg font-semibold text-stone-900">{boss ? "Decided" : "Your proposals"}</h2>
          {decided.map((c) => <ChangeCard key={c.id} change={c} confirmLink={false} />)}
        </section>
      )}
    </Page>
  );
}

function ChangeCard({ change, confirmLink }: { change: Change; confirmLink: boolean }) {
  return (
    <article data-testid="schedule-change" className={card}>
      <div className="flex items-center justify-between gap-3">
        <Go to={`/ceremonies/${change.ceremony.id}`} className="text-base font-semibold text-stone-900">{change.ceremony.name}</Go>
        <span className="rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">{STATUS_LABELS[change.status] ?? change.status}</span>
      </div>
      <ChangeLines change={change} />
      <p className="text-sm text-stone-500">Proposed by {change.proposed_by.name}{change.mine ? " (you)" : ""} · {whenDone(change.proposed_at)}</p>
      {change.reason && <p className="text-sm text-stone-700">Reason: {change.reason}</p>}
      {change.decided_by && change.decided_at && <p className="text-sm text-stone-500">{STATUS_LABELS[change.status]} by {change.decided_by} · {whenDone(change.decided_at)}</p>}
      {change.decision_note && <p className="text-sm text-stone-700">Note: {change.decision_note}</p>}
      {confirmLink && <Go to={`/schedule-changes/${change.id}`} className={primary + " text-center"}>Check and confirm</Go>}
    </article>
  );
}

// ---- The confirm screen ----------------------------------------------------------------------------

function reachText(p: Preview): string {
  if (p.no_invitations_sent_yet) return "No Invitations have been sent to this Ceremony yet, so this change reaches no Household.";
  return `This change reaches ${p.reach} ${p.reach === 1 ? "Household" : "Households"} already sent an Invitation to this Ceremony.`;
}

export function ConfirmChange({ id }: { id: string }) {
  const [shown, setShown] = useState<Preview | null>(null);
  const [denied, setDenied] = useState(false);
  const [missing, setMissing] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const apply = useCallback(async (r: Response) => {
    if (r.status === 403) return setDenied(true);
    if (r.status === 404) return setMissing(true);
    if (r.ok) setShown(await r.json());
  }, []);

  useEffect(() => {
    let live = true;
    apiFetch(`/schedule-changes/${id}/preview`)
      .then((r) => (live ? apply(r) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id, apply]);

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  const back = { to: "/schedule-changes", label: "Schedule Changes" };
  if (missing) return <Page eyebrow="Schedule Change" title="Not found" back={back}><p role="alert">{PROBLEMS.not_found}</p></Page>;
  if (!shown) return <Page eyebrow="Schedule Change" title="Confirm a Schedule Change" back={back}>{null}</Page>;

  async function confirmIt() {
    setBusy(true);
    const response = await apiFetch(`/schedule-changes/${id}/confirm`, { method: "POST", body: JSON.stringify({ reach_seen: shown!.reach }) });
    setBusy(false);
    if (response.ok) return navigate(`/ceremonies/${shown!.ceremony.id}`);
    const answer = await response.json().catch(() => ({}));
    if (answer.error === "reach_changed") {
      setMessage("The number of Households this reaches has changed since you opened this screen. Check it again before you confirm.");
      return apply(await apiFetch(`/schedule-changes/${id}/preview`));
    }
    setMessage(answer.error === "reaction_failed" ? "Something went wrong while confirming, so nothing changed. Try again." : problem(answer.error));
  }

  const proposing = shown.status === "proposed";
  return (
    <Page eyebrow={shown.ceremony.name} title="Confirm a Schedule Change" back={back}>
      <table className="w-full overflow-hidden rounded-xl border border-stone-200 bg-white text-left text-sm shadow-sm">
        <thead className="bg-stone-50 text-stone-500">
          <tr>
            <th className="px-3 py-2 font-medium" scope="col"><span className="sr-only">Field</span></th>
            <th className="px-3 py-2 font-medium" scope="col">Now</th>
            <th className="px-3 py-2 font-medium" scope="col">After</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-stone-200">
          {SCHEDULE_FIELDS.map((f) => {
            const changed = shown.before[f] !== shown.after[f];
            return (
              <tr key={f} data-testid={`field-${f}`} data-changed={String(changed)} className={changed ? "bg-amber-50" : ""}>
                <th scope="row" className="px-3 py-2 font-medium text-stone-600">{FIELD_LABELS[f]}</th>
                <td className="px-3 py-2 text-stone-700">{fieldText(f, shown.before)}</td>
                <td className={changed ? "px-3 py-2 font-semibold text-stone-900" : "px-3 py-2 text-stone-700"}>{fieldText(f, shown.after)}</td>
              </tr>
            );
          })}
          {(shown.changed.includes("venue_place_id") || shown.before_venue_place || shown.after_venue_place) && (
            <tr data-testid="field-venue_place_id" data-changed={String(shown.changed.includes("venue_place_id"))} className={shown.changed.includes("venue_place_id") ? "bg-amber-50" : ""}>
              <th scope="row" className="px-3 py-2 font-medium text-stone-600">{FIELD_LABELS.venue_place_id}</th>
              <td className="px-3 py-2 text-stone-700">{placeText(shown.before_venue_place)}</td>
              <td className={shown.changed.includes("venue_place_id") ? "px-3 py-2 font-semibold text-stone-900" : "px-3 py-2 text-stone-700"}>{placeText(shown.after_venue_place)}</td>
            </tr>
          )}
        </tbody>
      </table>
      <div className={card}>
        <p className="text-sm text-stone-600">Proposed by <span className="font-medium text-stone-900">{shown.proposed_by.name}</span> · {whenDone(shown.proposed_at)}</p>
        {shown.reason && <p className="text-sm text-stone-800">Reason: {shown.reason}</p>}
        <p data-testid="reach" className="text-base font-medium text-stone-900">{reachText(shown)}</p>
      </div>
      {shown.stale && proposing && <p role="alert" className="text-sm text-red-700">{PROBLEMS.schedule_moved_since_proposal}</p>}
      {message && <p role="alert" className="text-sm text-red-700">{message}</p>}
      {proposing ? (
        <button type="button" onClick={confirmIt} disabled={busy || shown.stale} className={primary}>Confirm Schedule Change</button>
      ) : (
        <p className="text-sm text-stone-600">This change is {STATUS_LABELS[shown.status]?.toLowerCase() ?? shown.status}.</p>
      )}
    </Page>
  );
}

/** `/schedule-changes` and `/schedule-changes/<id>`. */
export function ScheduleChanges({ path }: { path: string }) {
  const rest = path.replace(/^\/schedule-changes\/?/, "");
  return rest ? <ConfirmChange id={rest} /> : <ScheduleChangeList />;
}
