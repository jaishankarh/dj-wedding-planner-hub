import { Fragment, useId, useState } from "react";
import { BY_KEYS, type Given, type Stay, useAnswers } from "./Attendance";
import type { CatalogueKey } from "./catalogue";
import type { LinkCeremony, LinkGuest } from "./linkTypes";
import { GuestRideCard } from "./Transfers";
import { GuestJourney } from "./Travel";
import { useLanguage, useT } from "./useT";

// Stay Window and Stay Need on the link pages (Spec 4.3, #200), for each Guest who is attending a
// Ceremony with a date. Each Guest saves on their own. A "please arrange it" is shown as a request
// the families will confirm, never a booking; nothing here mentions cost.

type Need = NonNullable<Stay["need"]>["value"];
type StayDraft = { arrival: string | null; departure: string | null; sameDay: boolean | null; need: Need | null }; // null: as saved
const UNTOUCHED: StayDraft = { arrival: null, departure: null, sameDay: null, need: null };
const NEED_KEYS: Record<Need, CatalogueKey> = {
  host_arranged: "stay.need.host_arranged", self_arranged: "stay.need.self_arranged", not_needed: "stay.need.not_needed",
};

export function StayQuestions({ guests, ceremonies }: { guests: LinkGuest[]; ceremonies: LinkCeremony[] }) {
  const t = useT();
  const title = useId();
  const { stays, travel, transfers } = useAnswers();
  if (!stays) return null;
  const asked = guests.flatMap((guest) => {
    const stay = stays.find((s) => s.guest_id === guest.id);
    return stay ? [{ guest, stay }] : [];
  });
  return (
    <section aria-labelledby={title} className="flex flex-col gap-3">
      <h2 id={title} className="text-lg font-semibold">{t("stay.title")}</h2>
      <p className="text-base text-stone-700">{t("stay.note")}</p>
      {asked.length === 0 && <p className="text-base text-stone-600">{t("stay.nobody")}</p>}
      {asked.map(({ guest, stay }) => {
        if (!stay.open) return <p key={guest.id} className="text-base text-stone-600">{t("stay.tba", { name: guest.name })}</p>;
        const journey = travel?.find((j) => j.guest_id === guest.id);
        const rides = transfers?.find((r) => r.guest_id === guest.id);
        return (
          <Fragment key={guest.id}>
            <GuestStay guest={guest} stay={stay} />
            {journey && <GuestJourney guest={guest} journey={journey} />}
            {rides && rides.rides.length > 0 && <GuestRideCard guest={guest} rides={rides} ceremonies={ceremonies} />}
          </Fragment>
        );
      })}
    </section>
  );
}

function GuestStay({ guest, stay }: { guest: LinkGuest; stay: Stay }) {
  const t = useT();
  const language = useLanguage();
  const { saveStay } = useAnswers();
  const saved = stay.window;
  const [draft, setDraft] = useState<StayDraft>(UNTOUCHED);
  const { arrival, departure, sameDay, need } = draft;
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [problem, setProblem] = useState<"" | "covers" | "stay.dates" | "rsvp.failed">("");

  const from = arrival ?? saved?.arrival ?? "";
  const one = sameDay ?? (!!saved && saved.arrival === saved.departure);
  const to = one ? from : departure ?? saved?.departure ?? "";
  const chosen = need ?? stay.need?.value;
  const windowTouched = arrival !== null || departure !== null || sameDay !== null;
  const windowChanged = windowTouched && (from !== (saved?.arrival ?? "") || to !== (saved?.departure ?? ""));
  const needChanged = need !== null && need !== stay.need?.value;

  const day = (iso: string) => new Intl.DateTimeFormat(`${language}-IN`, { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(iso));
  // `days` of the Ceremonies they attend, as one date or a range.
  const mustInclude = () => t("stay.covers", {
    days: stay.first_date === stay.last_date ? day(stay.first_date!) : `${day(stay.first_date!)} – ${day(stay.last_date!)}`,
  });
  const latest = [saved, stay.need].filter((g): g is NonNullable<typeof g> => !!g).sort((a, b) => b.at.localeCompare(a.at))[0] as Given | undefined;

  function edit(change: Partial<StayDraft>) {
    setDraft((before) => ({ ...before, ...change }));
    setState((now) => (now === "saving" ? now : "idle"));
    setProblem("");
  }

  /** What stays unsaved once the server has taken what was `sent`: only what was changed since. The
   * dates and "same day" are one answer, so if any was touched all three stay as they are on the page. */
  function since(now: StayDraft, sent: StayDraft): StayDraft {
    const kept = now.need === sent.need ? UNTOUCHED : { ...UNTOUCHED, need: now.need };
    if (now.arrival === sent.arrival && now.departure === sent.departure && now.sameDay === sent.sameDay) return kept;
    return {
      ...kept,
      arrival: now.arrival ?? saved?.arrival ?? "",
      departure: now.departure ?? saved?.departure ?? "",
      sameDay: now.sameDay ?? (!!saved && saved.arrival === saved.departure),
    };
  }

  async function save() {
    if (windowChanged && (!from || !to || to < from)) return setProblem("stay.dates");
    const sent = draft;
    setState("saving");
    setProblem("");
    const refused = await saveStay(guest.id, {
      ...(windowChanged && { window: { arrival: from, departure: to } }),
      ...(needChanged && { need }),
    });
    if (!refused) {
      setDraft((now) => since(now, sent));
      return setState("saved");
    }
    setState("idle");
    setProblem(refused === "stay_window_misses_ceremony" ? "covers" : refused === "invalid_dates" ? "stay.dates" : "rsvp.failed");
  }

  const date = (label: CatalogueKey, value: string, name: "arrival" | "departure") => (
    <label className="flex min-w-0 flex-col gap-1 text-sm text-stone-700">
      {t(label)}
      <input type="date" value={value} onChange={(e) => edit({ [name]: e.target.value })} className="min-h-11 w-full rounded-lg border border-stone-300 bg-white px-2 text-base" />
    </label>
  );

  return (
    <div role="group" aria-label={t("stay.for", { name: guest.name })} className="flex flex-col gap-3 rounded-2xl border border-stone-200 bg-white px-4 py-4">
      <h3 className="text-base font-semibold">{guest.name}</h3>
      <div className={one ? "flex flex-col" : "grid grid-cols-2 gap-2"}>
        {date(one ? "stay.day" : "stay.arrival", from, "arrival")}
        {!one && date("stay.departure", to, "departure")}
      </div>
      <label className="flex min-h-11 items-center gap-3 text-base">
        <input type="checkbox" checked={one} onChange={(e) => edit({ sameDay: e.target.checked })} className="size-5 accent-rose-700" />
        {t("stay.same_day")}
      </label>
      {stay.misses_ceremony && !windowChanged && !problem && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">{mustInclude()}</p>
      )}
      <div className="flex flex-col gap-2">
        <p className="text-base font-medium">{t("stay.need")}</p>
        {(Object.keys(NEED_KEYS) as Need[]).map((value) => (
          <button
            key={value}
            type="button"
            aria-pressed={chosen === value}
            onClick={() => edit({ need: value })}
            className="min-h-11 rounded-lg border border-stone-300 bg-white px-2 text-base text-stone-800 aria-pressed:border-rose-700 aria-pressed:bg-rose-700 aria-pressed:font-semibold aria-pressed:text-white"
          >
            {t(NEED_KEYS[value])}
          </button>
        ))}
        {!stay.need && need === null && <p className="text-sm text-amber-800">{t("rsvp.unanswered")}</p>}
      </div>
      {stay.request === "requested" && !needChanged && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">{t("stay.requested")}</p>
      )}
      {latest && !windowChanged && !needChanged && (
        <p className="text-sm text-stone-600">
          {t(BY_KEYS[latest.by.kind], {
            name: latest.by.name ?? "",
            when: new Intl.DateTimeFormat(`${language}-IN`, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(latest.at)),
          })}
        </p>
      )}
      {problem && <p role="alert" className="text-sm font-medium text-rose-700">{problem === "covers" ? mustInclude() : t(problem)}</p>}
      {state !== "idle" && <p role="status" className="text-sm text-stone-700">{t(state === "saving" ? "rsvp.saving" : windowChanged || needChanged ? "rsvp.unsaved" : "rsvp.saved")}</p>}
      <button
        type="button"
        onClick={save}
        disabled={(!windowChanged && !needChanged) || state === "saving"}
        className="min-h-11 rounded-xl bg-rose-700 px-4 text-base font-semibold text-white disabled:bg-stone-300"
      >
        {t("stay.save")}
      </button>
    </div>
  );
}
