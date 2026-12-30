import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { linkFetch, linkToken } from "../api";
import type { CatalogueKey } from "./catalogue";
import type { LinkCeremony, LinkGuest, LinkHomeData } from "./linkTypes";
import { useLanguage, useT } from "./useT";

// Answering who is coming, on the link pages (Spec 4.3, #196). <Attendance> holds the answers for the
// whole page (<EveryoneComing> sits above the cards): choices stay on the page until the one Save button sends them, and a failed save keeps
// them. <CeremonyAttendance> is a Ceremony card's rows, one per invited Guest; until the answers have
// loaded it shows `fallback`. An answer the Super Admin has overridden is read only. The same responses
// carry the stay questions (#200), the Travel Legs (#201) and the local rides (#202), which <Stay.tsx>,
// <Travel.tsx> and <Transfers.tsx> show.

type Answer = "attending" | "not_attending";
type Saved = {
  guest_id: string;
  ceremony_id: string;
  answer: Answer;
  by: { kind: "household_link" | "guest_link" | "staff"; name?: string };
  at: string;
  overridden: boolean;
};
export type Given = { by: Saved["by"]; at: string };
export type Stay = {
  guest_id: string;
  open: boolean; // false while every Ceremony they attend is Date to be announced
  first_date: string | null;
  last_date: string | null;
  window: (Given & { arrival: string; departure: string }) | null;
  need: (Given & { value: "host_arranged" | "self_arranged" | "not_needed" }) | null;
  request: "requested" | "withdrawn" | null;
  misses_ceremony?: boolean; // the saved window no longer includes a day they attend
};
export type TravelLeg = {
  direction: "outbound" | "between" | "return";
  from: string;
  to: string;
  need: (Given & { value: "host_arranged" | "self_arranged" | "not_needed" }) | null;
  request: "requested" | "withdrawn" | null;
  split_from: { from: string; to: string } | null; // answered before a Gateway split it: to be checked (#204)
};
export type Journey = { guest_id: string; open: boolean; home_known: boolean; legs: TravelLeg[] };
export type Ride = {
  ceremony_id: string;
  kind: "arrival" | "to_ceremony" | "from_ceremony" | "departure";
  city: string; // the Ceremony's, to start the typed city with
  need: (Given & { value: "needed" | "not_needed"; place: string | null; city: string | null; time: string | null }) | null;
  request: "requested" | "withdrawn" | null;
};
export type GuestRides = { guest_id: string; open: boolean; rides: Ride[] };
type Body = { answers: Saved[]; stays?: Stay[]; travel?: Journey[]; transfers?: GuestRides[] };
type Status = "clean" | "saving" | "saved" | "failed" | "changed" | "refreshed";

const ANSWER_KEYS: Record<Answer, CatalogueKey> = { attending: "rsvp.attending", not_attending: "rsvp.not_attending" };
const BY_KEYS: Record<Saved["by"]["kind"], CatalogueKey> = {
  household_link: "rsvp.by.household_link", guest_link: "rsvp.by.guest_link", staff: "rsvp.by.staff",
};

/** "Who answered, and when", under a saved answer. */
export function GivenBy({ given }: { given: Given }) {
  const t = useT();
  const language = useLanguage();
  const when = new Intl.DateTimeFormat(`${language}-IN`, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(given.at));
  return <p className="text-sm text-stone-600">{t(BY_KEYS[given.by.kind], { name: given.by.name ?? "", when })}</p>;
}

const pairKey = (guest: string, ceremony: string) => `${guest}:${ceremony}`;
const byPair = (answers: Saved[]) => new Map(answers.map((a) => [pairKey(a.guest_id, a.ceremony_id), a]));

type Page = {
  saved: Map<string, Saved> | null;
  draft: Map<string, Answer>;
  choose: (keys: string[], answer: Answer) => void;
  pairs: string[]; // every "<guest>:<ceremony>" on the page
  loadFailed: boolean;
  retry: () => void;
  stays: Stay[] | null;
  saveStay: (guest: string, body: object) => Promise<string | null>; // null once saved, else the refusal's code
  travel: Journey[] | null;
  saveTravel: (guest: string, body: object) => Promise<string | null>; // as saveStay
  transfers: GuestRides[] | null;
  saveTransfers: (guest: string, body: object) => Promise<string | null>; // as saveStay
};
const Answers = createContext<Page>({
  saved: null, draft: new Map(), choose: () => {}, pairs: [], loadFailed: false, retry: () => {}, stays: null, saveStay: async () => null,
  travel: null, saveTravel: async () => null, transfers: null, saveTransfers: async () => null,
});
export const useAnswers = () => useContext(Answers);

export function Attendance({ home, onStale, children }: { home: LinkHomeData; onStale: () => void; children: ReactNode }) {
  const t = useT();
  const [saved, setSaved] = useState<Map<string, Saved> | null>(null);
  const [choices, setDraft] = useState<Map<string, Answer>>(new Map());
  const [status, setStatus] = useState<Status>("clean");
  const [stays, setStays] = useState<Stay[] | null>(null);
  const [travel, setTravel] = useState<Journey[] | null>(null);
  const [transfers, setTransfers] = useState<GuestRides[] | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const token = linkToken(window.location.hash) ?? "";
  const pairs = home.guests.flatMap((g) => g.ceremonies.map((c) => pairKey(g.id, c)));
  const draft = new Map([...choices].filter(([key]) => pairs.includes(key))); // a choice for a row now gone is dropped

  /** Take in what the API answers with: the stay questions follow the attendance that was saved. */
  function take(body: Body): Map<string, Saved> {
    setStays(body.stays ?? null);
    setTravel(body.travel ?? null);
    setTransfers(body.transfers ?? null);
    return byPair(body.answers);
  }

  async function fetchAnswers(): Promise<Body> {
    const response = await linkFetch("/link/rsvp", token);
    if (!response.ok) throw new Error("load");
    return response.json();
  }

  const saveStay = (guest: string, body: object) => saveGuest(guest, "stay", body);
  const saveTravel = (guest: string, body: object) => saveGuest(guest, "travel", body);

  const saveTransfers = (guest: string, body: object) => saveGuest(guest, "transfers", body);

  async function saveGuest(guest: string, part: "stay" | "travel" | "transfers", body: object): Promise<string | null> {
    try {
      const response = await linkFetch(`/link/rsvp/guests/${guest}/${part}`, token, { method: "PUT", body: JSON.stringify(body) });
      if (response.ok) {
        setSaved(take(await response.json()));
        return null;
      }
      const refused: string = (await response.json().catch(() => ({}))).error ?? "failed";
      // Stopped, or the Privacy Notice changed while the page was open (Spec 4.1): ask for the page again.
      if (response.status === 404 || refused === "privacy_notice_required") onStale();
      else if (response.status === 409) setSaved(take(await fetchAnswers())); // no longer open: show where it stands
      // The days a Guest attends moved while the page was open: the refusal is shown with today's days.
      else if (refused === "stay_window_misses_ceremony") await fetchAnswers().then((found) => setSaved(take(found)), () => {});
      return refused;
    } catch {
      return "failed";
    }
  }

  useEffect(() => {
    let live = true;
    fetchAnswers().then(
      (body) => live && (setSaved(take(body)), setLoadFailed(false)),
      () => live && setLoadFailed(true),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, attempt]);

  /** A choice equal to what is saved isn't a change, except while a save is on its way: what is saved is changing. */
  function withChoices(before: Map<string, Answer>, keys: string[], answer: Answer): Map<string, Answer> {
    const next = new Map(before);
    for (const key of keys) {
      if (saved?.get(key)?.overridden) continue;
      if (status !== "saving" && saved?.get(key)?.answer === answer) next.delete(key);
      else next.set(key, answer);
    }
    return next;
  }

  function choose(keys: string[], answer: Answer) {
    setDraft((before) => withChoices(before, keys, answer));
    if (status !== "saving") setStatus("clean");
  }

  async function save() {
    const sent = new Map(draft);
    const answers = pairs.filter((key) => sent.has(key)).map((key) => {
      const [guest_id, ceremony_id] = key.split(":");
      return { guest_id, ceremony_id, answer: sent.get(key) };
    });
    setStatus("saving");
    try {
      const response = await linkFetch("/link/rsvp/attendance", token, { method: "PUT", body: JSON.stringify({ answers }) });
      if (response.status === 409 && (await response.clone().json()).error === "privacy_notice_required") {
        // The Privacy Notice changed while the page was open: show it (Spec 4.1).
        onStale();
        return setStatus("clean");
      }
      if (response.status === 409) {
        // One was overridden while the page was open: show it, and keep the other choices.
        const found = take(await fetchAnswers());
        setSaved(found);
        setDraft((now) => new Map([...now].filter(([key]) => !found.get(key)?.overridden)));
        return setStatus("changed");
      }
      if (response.status === 404) {
        // The link was stopped, or who is invited changed, while the page was open: ask for the page again.
        onStale();
        return setStatus("refreshed");
      }
      if (!response.ok) return setStatus("failed");
      const found = take(await response.json());
      setSaved(found);
      // Anything chosen while saving stays to be saved.
      setDraft((now) => new Map([...now].filter(([key, answer]) => found.get(key)?.answer !== answer)));
      setStatus("saved");
    } catch {
      setStatus("failed");
    }
  }

  const problem = status === "failed" ? t("rsvp.failed") : status === "changed" ? t("rsvp.changed") : status === "refreshed" ? t("rsvp.refreshed") : null;
  const note = status === "saving" ? t("rsvp.saving") : draft.size > 0 ? (problem ? "" : t("rsvp.unsaved")) : status === "saved" ? t("rsvp.saved") : "";

  return (
    <Answers.Provider value={{ saved, draft, choose, pairs, loadFailed, retry: () => setAttempt((n) => n + 1), stays, saveStay, travel, saveTravel, transfers, saveTransfers }}>
      {children}
      {saved && pairs.length > 0 && (
        <div className="sticky bottom-0 -mx-5 flex flex-col gap-2 border-t border-stone-200 bg-white/95 px-5 py-3">
          {problem && <p role="alert" className="text-sm font-medium text-rose-700">{problem}</p>}
          <p role="status" className="text-sm text-stone-700 empty:hidden">{note}</p>
          <button type="button" onClick={save} disabled={draft.size === 0 || status === "saving"} className="min-h-11 rounded-xl bg-rose-700 px-4 text-base font-semibold text-white disabled:bg-stone-300">
            {t("rsvp.save")}
          </button>
        </div>
      )}
    </Answers.Provider>
  );
}

/** Above the cards: fill in Attending everywhere (to adjust, then Save), or try loading the answers again. */
export function EveryoneComing() {
  const t = useT();
  const { saved, choose, pairs, loadFailed, retry } = useContext(Answers);
  if (!saved) {
    return loadFailed ? (
      <div role="alert" className="flex flex-col items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-4">
        <p className="text-base text-stone-800">{t("guest.fallback.error")}</p>
        <button type="button" onClick={retry} className="min-h-11 rounded-lg bg-stone-900 px-4 text-base font-semibold text-white">
          {t("guest.fallback.retry")}
        </button>
      </div>
    ) : null;
  }
  if (pairs.length === 0) return null;
  return (
    <button type="button" onClick={() => choose(pairs, "attending")} className="min-h-11 rounded-xl border border-rose-700 bg-white px-4 py-2 text-base font-semibold text-rose-700">
      {t("rsvp.everyone")}
    </button>
  );
}

export function CeremonyAttendance({ ceremony, guests, fallback }: { ceremony: LinkCeremony; guests: LinkGuest[]; fallback: ReactNode }) {
  const { saved } = useContext(Answers);
  if (!saved) return fallback;
  return (
    <ul className="divide-y divide-stone-200 border-t border-stone-200">
      {guests.map((guest) => <Row key={guest.id} guest={guest} ceremony={ceremony} />)}
    </ul>
  );
}

function Row({ guest, ceremony }: { guest: LinkGuest; ceremony: LinkCeremony }) {
  const t = useT();
  const { saved, draft, choose } = useContext(Answers);
  const key = pairKey(guest.id, ceremony.id);
  const before = saved?.get(key);
  const chosen = draft.get(key) ?? before?.answer;
  return (
    <li>
      <div role="group" aria-label={`${guest.name}, ${ceremony.name}`} className="flex flex-col gap-2 py-3">
        <p className="text-base font-medium">{guest.name}</p>
        <div className="grid grid-cols-2 gap-2">
          {(Object.keys(ANSWER_KEYS) as Answer[]).map((answer) => (
            <button
              key={answer}
              type="button"
              aria-pressed={chosen === answer}
              disabled={before?.overridden}
              onClick={() => choose([key], answer)}
              className="min-h-11 rounded-lg border border-stone-300 bg-white px-2 text-base text-stone-800 aria-pressed:border-rose-700 aria-pressed:bg-rose-700 aria-pressed:font-semibold aria-pressed:text-white disabled:opacity-70"
            >
              {t(ANSWER_KEYS[answer])}
            </button>
          ))}
        </div>
        {draft.has(key) ? null : before ? (
          <GivenBy given={before} />
        ) : (
          <p className="text-sm text-amber-800">{t("rsvp.unanswered")}</p>
        )}
        {before?.overridden && <p className="text-sm text-stone-600">{t("rsvp.overridden")}</p>}
      </div>
    </li>
  );
}
