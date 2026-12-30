import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { dateOf } from "./HealthNoteActions";
import { HEARD_LABELS, STAY_NEED_LABELS } from "./householdLabels";
import { card, input, label, primary, secondary, Select } from "./householdUi";
import { type OverrideMark, OverrideMarker } from "./OverrideMarker";
import { useMyAccess } from "./useMyAccess";

// A Household's RSVP for staff (Spec 4.3, #199), on the Household screen and the Circle Household view:
// who is coming to which Ceremony, who hasn't answered and who recorded each answer (not sent to a
// holder of only Request Assistance, who sees the needs alone). Holders of Record
// Attendance or Enter RSVPs record attendance on the Household's behalf, saying how they heard it; only
// what changed is sent. An answer the Super Admin overrode is read only to everyone else; the Super
// Admin overrides and lifts here; an override made while someone is recording drops their choice for that
// answer, saves their others and says which weren't saved. Stay Window, Stay Need and request states (#200) show, read only,
// where the API sends `stays` (Request Assistance or Enter RSVPs); so do Travel Legs (#201), with stale
// answers flagged, and Transfer Needs (#202) with the typed place and time. Nothing about bookings or costs.
// English only.

type Answer = "attending" | "not_attending";
type Given = {
  guest_id: string;
  ceremony_id: string;
  answer: Answer;
  by: { kind: "household_link" | "guest_link" | "staff"; name?: string };
  how: string;
  at: string;
  overridden: boolean;
  override: OverrideMark;
};
type Heard = Pick<Given, "by" | "how" | "at">;
type StayShown = {
  guest_id: string;
  window: (Heard & { arrival: string; departure: string }) | null;
  need: (Heard & { value: string }) | null;
  request: "requested" | "withdrawn" | null;
  misses_ceremony?: boolean;
};
type LegShown = {
  from: string;
  to: string;
  direction: string;
  need: (Heard & { value: string }) | null;
  request: "requested" | "withdrawn" | null;
  split_from?: { from: string; to: string } | null;
};
type TravelShown = { guest_id: string; home_known: boolean; legs: LegShown[]; stale: LegShown[] };
type RideShown = {
  ceremony_id: string;
  ceremony: string;
  kind: string;
  need: (Heard & { value: "needed" | "not_needed"; place: string | null; city: string | null; time: string | null }) | null;
  request: "requested" | "withdrawn" | null;
};
type RidesShown = { guest_id: string; rides: RideShown[]; stale: RideShown[] };
type Rsvp = {
  transfers?: RidesShown[];
  stays?: StayShown[];
  travel?: TravelShown[];
  guests: { id: string; name: string; ceremonies: string[] }[];
  ceremonies: { id: string; name: string; date: string | null }[];
  answers?: Given[]; // not sent to a holder of only Request Assistance
};

const ANSWER_LABELS: Record<Answer, string> = { attending: "Attending", not_attending: "Not attending" };
const ANSWER_STYLES: Record<Answer, string> = { attending: "bg-emerald-50 text-emerald-800", not_attending: "bg-stone-100 text-stone-700" };
const pairKey = (guest: string, ceremony: string) => `${guest}:${ceremony}`;

function who(given: Heard): string {
  if (given.by.kind === "household_link") return `Household Link · ${dateOf(given.at)}`;
  if (given.by.kind === "guest_link") return `${given.by.name ?? "A Guest"}'s Guest Link · ${dateOf(given.at)}`;
  return `${given.by.name ?? "Staff"} · ${HEARD_LABELS[given.how] ?? "Entered"} · ${dateOf(given.at)}`;
}

export function RsvpPanel({ householdId }: { householdId: string }) {
  const access = useMyAccess();
  const records = !!access?.permissions.some((p) => p === "record_attendance" || p === "enter_rsvps");
  const may = records || !!access?.permissions.includes("request_assistance");
  const boss = access?.role === "super_admin";
  const [rsvp, setRsvp] = useState<Rsvp | null>(null);
  const [recording, setRecording] = useState(false);
  const [how, setHow] = useState("");
  const [draft, setDraft] = useState<Map<string, Answer>>(new Map());
  const [overriding, setOverriding] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [reloads, setReloads] = useState(0);

  useEffect(() => {
    if (!may) return;
    let live = true;
    (async () => {
      const response = await apiFetch(`/households/${householdId}/rsvp`);
      if (live && response.ok) setRsvp(await response.json());
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [householdId, may, reloads]);

  if (!may || !rsvp) return null;
  const answers = new Map((rsvp.answers ?? []).map((a) => [pairKey(a.guest_id, a.ceremony_id), a]));
  const pairs = rsvp.guests.flatMap((g) => g.ceremonies.map((c) => pairKey(g.id, c)));
  const open = (key: string) => boss || !answers.get(key)?.overridden;
  const changed = [...draft].filter(([key, answer]) => pairs.includes(key) && answers.get(key)?.answer !== answer);

  function stop() {
    setRecording(false);
    setDraft(new Map());
    setHow("");
    setProblem("");
  }

  // For an override or its lifting.
  async function send(path: string, init: { method: string; body: string }): Promise<Response | null> {
    setProblem("");
    setBusy(true);
    try {
      const response = await apiFetch(path, init);
      if (response.ok) return response;
      setProblem(
        response.status === 409 ? "The Super Admin set one of these, so it can't be changed."
          : response.status === 404 ? "Who is invited has changed. Check the answers and try again."
            : "That didn't work. Try again.",
      );
      if (response.status === 409 || response.status === 404) setReloads((n) => n + 1);
    } catch {
      setProblem("That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
    return null;
  }

  // The API refuses the whole batch over one answer the Super Admin set meanwhile: drop those, send the
  // rest. Each further try has fewer choices, so it ends.
  async function save() {
    if (!how) return setProblem("Choose how you heard it.");
    setProblem("");
    setBusy(true);
    let wanted = changed;
    const refused: string[] = [];
    const notSaved = () => `Not saved, because the Super Admin set it: ${refused.join("; ")}.`;
    const failed = (status?: number) => {
      const why = status === 404 ? "Who is invited has changed. Check the answers and try again." : "That didn't work. Try again.";
      setProblem(refused.length ? `${why} ${notSaved()}` : why);
      if (status === 409 || status === 404) setReloads((n) => n + 1);
    };
    try {
      while (wanted.length > 0) {
        const answersSent = wanted.map(([key, answer]) => {
          const [guest_id, ceremony_id] = key.split(":");
          return { guest_id, ceremony_id, answer };
        });
        const response = await apiFetch(`/households/${householdId}/rsvp/attendance`, {
          method: "PUT", body: JSON.stringify({ how, answers: answersSent }),
        });
        if (response.ok) {
          setRsvp(await response.json());
          break;
        }
        if (response.status !== 409 || (await response.json()).error !== "overridden") return failed(response.status);
        const reload = await apiFetch(`/households/${householdId}/rsvp`);
        if (!reload.ok) return failed();
        const fresh: Rsvp = await reload.json();
        setRsvp(fresh);
        const locked = new Map((fresh.answers ?? []).filter((a) => a.overridden).map((a) => [pairKey(a.guest_id, a.ceremony_id), a.answer]));
        if (!wanted.some(([key]) => locked.has(key))) return failed();
        for (const [key, answer] of wanted) {
          if (!locked.has(key) || locked.get(key) === answer) continue;
          const [guestId, ceremonyId] = key.split(":");
          refused.push(`${fresh.guests.find((g) => g.id === guestId)?.name}, ${fresh.ceremonies.find((c) => c.id === ceremonyId)?.name}`);
        }
        wanted = wanted.filter(([key]) => !locked.has(key));
        setDraft(new Map(wanted));
      }
      stop();
      if (refused.length) setProblem(wanted.length ? `${notSaved()} Your other choices were saved.` : notSaved());
    } catch {
      failed();
    } finally {
      setBusy(false);
    }
  }

  async function override(path: string, body: unknown) {
    if (!(await send(path, { method: "POST", body: JSON.stringify(body) }))) return;
    setOverriding(null);
    setReloads((n) => n + 1);
  }

  return (
    <section aria-label="RSVP" className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold text-stone-900">
        RSVP
        {rsvp.answers && pairs.length > 0 && <span className="ml-2 text-sm font-normal text-stone-500">{pairs.filter((k) => answers.has(k)).length} of {pairs.length} answered</span>}
      </h2>
      {pairs.length === 0 ? (
        <p className="text-base text-stone-600">Nobody here is invited to a Ceremony yet.</p>
      ) : recording ? (
        <div className={card}>
          <Select text="How did you hear?" value={how} onChange={setHow} options={HEARD_LABELS} blank="Choose…" />
          <button type="button" onClick={() => setDraft(new Map(pairs.filter(open).map((k) => [k, "attending" as const])))} className={secondary}>
            Everyone is coming to everything
          </button>
        </div>
      ) : records && (
        <button type="button" onClick={() => { setProblem(""); setRecording(true); }} className={secondary}>Record attendance</button>
      )}
      {rsvp.answers && rsvp.ceremonies.map((ceremony) => (
        <div key={ceremony.id} data-testid={`rsvp-${ceremony.id}`} className="rounded-xl border border-stone-200 bg-white shadow-sm">
          <h3 className="border-b border-stone-200 px-4 py-3 text-base font-semibold text-stone-900">
            {ceremony.name}
            <span className="block text-sm font-normal text-stone-500">{ceremony.date ? dateOf(ceremony.date) : "Date to be announced"}</span>
          </h3>
          <ul className="divide-y divide-stone-200">
            {rsvp.guests.filter((g) => g.ceremonies.includes(ceremony.id)).map((guest) => {
              const key = pairKey(guest.id, ceremony.id);
              const given = answers.get(key);
              const name = `${guest.name}, ${ceremony.name}`;
              const chosen = draft.get(key) ?? given?.answer;
              return (
                <li key={guest.id} role="group" aria-label={name} className="flex flex-col gap-2 px-4 py-3">
                  <p className="flex items-center justify-between gap-3">
                    <span className="break-words text-base font-medium text-stone-900">{guest.name}</span>
                    {!recording && (
                      <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${given ? ANSWER_STYLES[given.answer] : "bg-amber-50 text-amber-800"}`}>
                        {given ? ANSWER_LABELS[given.answer] : "Not answered yet"}
                      </span>
                    )}
                  </p>
                  {recording && (
                    <div className="grid grid-cols-2 gap-2">
                      {(Object.keys(ANSWER_LABELS) as Answer[]).map((answer) => (
                        <button
                          key={answer}
                          type="button"
                          aria-pressed={chosen === answer}
                          disabled={!open(key)}
                          onClick={() => setDraft((before) => new Map(before).set(key, answer))}
                          className="min-h-11 rounded-lg border border-stone-300 bg-white px-2 text-base text-stone-800 aria-pressed:border-rose-700 aria-pressed:bg-rose-700 aria-pressed:font-semibold aria-pressed:text-white disabled:opacity-60"
                        >
                          {ANSWER_LABELS[answer]}
                        </button>
                      ))}
                    </div>
                  )}
                  {given && <p className="text-xs text-stone-500">{who(given)}</p>}
                  <OverrideMarker mark={given?.override} />
                  {boss && !recording && (overriding === key ? (
                    <Override
                      busy={busy}
                      overridden={!!given?.overridden}
                      onSet={(answer, reason) => {
                        const value = { value: { answer }, ...(reason ? { reason } : {}) };
                        override("/overrides", { kind: "attendance", target: key, ...value });
                      }}
                      onLift={() => override(`/overrides/attendance/${key}/lift`, {})}
                      onCancel={() => setOverriding(null)}
                    />
                  ) : (
                    <button type="button" aria-label={`Override ${name}`} onClick={() => setOverriding(key)} className="self-start text-sm font-medium text-amber-800">
                      Override
                    </button>
                  ))}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      {!rsvp.answers && ![rsvp.stays, rsvp.travel, rsvp.transfers].some((shown) => shown?.length) && (
        <p className="text-base text-stone-600">Nothing to arrange yet.</p>
      )}
      {rsvp.stays && rsvp.stays.length > 0 && !recording && <Stays stays={rsvp.stays} guests={rsvp.guests} />}
      {rsvp.travel && rsvp.travel.length > 0 && !recording && <Travel travel={rsvp.travel} guests={rsvp.guests} />}
      {rsvp.transfers && rsvp.transfers.length > 0 && !recording && <Rides transfers={rsvp.transfers} guests={rsvp.guests} />}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
      {recording && (
        <div className="flex flex-col gap-2">
          <button type="button" onClick={save} disabled={busy || changed.length === 0} className={primary}>Save attendance</button>
          <button type="button" onClick={stop} className={secondary}>Cancel</button>
        </div>
      )}
    </section>
  );
}

function Stays({ stays, guests }: { stays: StayShown[]; guests: Rsvp["guests"] }) {
  return (
    <div data-testid="rsvp-stays" className="rounded-xl border border-stone-200 bg-white shadow-sm">
      <h3 className="border-b border-stone-200 px-4 py-3 text-base font-semibold text-stone-900">Travel and stay</h3>
      <ul className="divide-y divide-stone-200">
        {stays.map((stay) => {
          const latest = [stay.window, stay.need].filter((g): g is NonNullable<typeof g> => !!g).sort((a, b) => b.at.localeCompare(a.at))[0];
          return (
            <li key={stay.guest_id} className="flex flex-col gap-1 px-4 py-3 text-sm text-stone-700">
              <p className="flex items-center justify-between gap-3">
                <span className="break-words text-base font-medium text-stone-900">{guests.find((g) => g.id === stay.guest_id)?.name}</span>
                <RequestBadge request={stay.request} />
              </p>
              <p>Stay Window: {!stay.window ? "not answered yet" : stay.window.arrival === stay.window.departure ? `${dateOf(stay.window.arrival)}, same day` : `${dateOf(stay.window.arrival)} to ${dateOf(stay.window.departure)}`}</p>
              {stay.misses_ceremony && <p className="text-xs font-medium text-amber-900">Doesn't cover every day they are attending</p>}
              <p>Stay Need: {stay.need ? STAY_NEED_LABELS[stay.need.value] : "not answered yet"}</p>
              {latest && <p className="text-xs text-stone-500">{who(latest)}</p>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function RequestBadge({ request }: { request: "requested" | "withdrawn" | null }) {
  if (!request) return null;
  return (
    <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${request === "requested" ? "bg-amber-50 text-amber-800" : "bg-stone-100 text-stone-700"}`}>
      {request === "requested" ? "Requested" : "Withdrawn"}
    </span>
  );
}

function Travel({ travel, guests }: { travel: TravelShown[]; guests: Rsvp["guests"] }) {
  const leg = (shown: LegShown, stale: boolean) => (
    <li key={`${shown.direction}|${shown.from}|${shown.to}`} className={stale ? "rounded-lg bg-amber-50 p-2" : ""}>
      <p className="flex items-start justify-between gap-3">
        <span className="break-words">{shown.from} to {shown.to}: {shown.need ? STAY_NEED_LABELS[shown.need.value] : "not answered yet"}</span>
        <RequestBadge request={shown.request} />
      </p>
      {stale && <p className="text-xs font-medium text-amber-900">No longer part of their journey</p>}
      {shown.split_from && <p className="text-xs text-stone-500">Answered as {shown.split_from.from} to {shown.split_from.to}, before it was split</p>}
      {shown.need && <p className="text-xs text-stone-500">{who(shown.need)}</p>}
    </li>
  );
  return (
    <div data-testid="rsvp-travel" className="rounded-xl border border-stone-200 bg-white shadow-sm">
      <h3 className="border-b border-stone-200 px-4 py-3 text-base font-semibold text-stone-900">Travel Legs</h3>
      <ul className="divide-y divide-stone-200">
        {travel.map((journey) => (
          <li key={journey.guest_id} className="flex flex-col gap-2 px-4 py-3 text-sm text-stone-700">
            <p className="break-words text-base font-medium text-stone-900">{guests.find((g) => g.id === journey.guest_id)?.name}</p>
            <ul className="flex flex-col gap-2">
              {journey.legs.map((shown) => leg(shown, false))}
              {journey.stale.map((shown) => leg(shown, true))}
            </ul>
            {!journey.home_known && <p className="text-xs text-stone-500">No home city, so journeys from and to home aren't listed.</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}

const RIDE_LABELS: Record<string, string> = {
  arrival: "arrival", to_ceremony: "to the Ceremony", from_ceremony: "from the Ceremony", departure: "departure",
};

function Rides({ transfers, guests }: { transfers: RidesShown[]; guests: Rsvp["guests"] }) {
  const said = (need: RideShown["need"]) =>
    !need ? "not answered yet" : need.value === "not_needed" ? "Not needed" : `Needed · ${need.place}, ${need.city} · ${need.time}`;
  const ride = (shown: RideShown, stale: boolean) => (
    <li key={`${shown.ceremony_id}|${shown.kind}`} className={stale ? "rounded-lg bg-amber-50 p-2" : ""}>
      <p className="flex items-start justify-between gap-3">
        <span className="min-w-0 break-words">{shown.ceremony}, {RIDE_LABELS[shown.kind]}: {said(shown.need)}</span>
        <RequestBadge request={shown.request} />
      </p>
      {stale && <p className="text-xs font-medium text-amber-900">No longer attending</p>}
      {shown.need && <p className="text-xs text-stone-500">{who(shown.need)}</p>}
    </li>
  );
  return (
    <div data-testid="rsvp-transfers" className="rounded-xl border border-stone-200 bg-white shadow-sm">
      <h3 className="border-b border-stone-200 px-4 py-3 text-base font-semibold text-stone-900">Transfer Needs</h3>
      <ul className="divide-y divide-stone-200">
        {transfers.map((mine) => (
          <li key={mine.guest_id} className="flex flex-col gap-2 px-4 py-3 text-sm text-stone-700">
            <p className="break-words text-base font-medium text-stone-900">{guests.find((g) => g.id === mine.guest_id)?.name}</p>
            <ul className="flex flex-col gap-2">
              {mine.rides.map((shown) => ride(shown, false))}
              {mine.stale.map((shown) => ride(shown, true))}
            </ul>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Override({ busy, overridden, onSet, onLift, onCancel }: {
  busy: boolean; overridden: boolean; onSet: (answer: Answer, reason: string) => void; onLift: () => void; onCancel: () => void;
}) {
  const [reason, setReason] = useState("");
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3">
      {overridden ? (
        <button type="button" disabled={busy} onClick={onLift} className={secondary}>Lift override</button>
      ) : (
        <>
          <label className={label}>
            Reason (only you see it)
            <input className={input} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          {(Object.keys(ANSWER_LABELS) as Answer[]).map((answer) => (
            <button key={answer} type="button" disabled={busy} onClick={() => onSet(answer, reason.trim())} className={secondary}>
              Set as {ANSWER_LABELS[answer]}
            </button>
          ))}
        </>
      )}
      <button type="button" onClick={onCancel} className="text-sm font-medium text-stone-600">Cancel</button>
    </div>
  );
}
