import { useState } from "react";
import { BY_KEYS, type Journey, type TravelLeg, useAnswers } from "./Attendance";
import type { CatalogueKey } from "./catalogue";
import type { LinkGuest } from "./linkTypes";
import { useLanguage, useT } from "./useT";

// Travel Need per Travel Leg on the link pages (Spec 4.3, #201): one card a Guest, inside the travel
// and stay section, with the three choices for each leg of their journey and one Save button. City
// names are names of places, never translated. A "please arrange it" is shown as a request the
// families will confirm, never a booking; nothing here mentions cost.

type Need = NonNullable<TravelLeg["need"]>["value"];
const NEED_KEYS: Record<Need, CatalogueKey> = {
  host_arranged: "travel.need.host_arranged", self_arranged: "travel.need.self_arranged", not_needed: "travel.need.not_needed",
};
const legKey = (leg: TravelLeg) => `${leg.direction}|${leg.from}|${leg.to}`;

export function GuestJourney({ guest, journey }: { guest: LinkGuest; journey: Journey }) {
  const t = useT();
  const language = useLanguage();
  const { saveTravel } = useAnswers();
  const [choices, setChoices] = useState<Record<string, Need>>({});
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [problem, setProblem] = useState("");
  // Only what differs from what is saved, and only for legs still on the page.
  const changed = journey.legs.filter((leg) => choices[legKey(leg)] && choices[legKey(leg)] !== leg.need?.value);

  function choose(leg: TravelLeg, value: Need) {
    setChoices((before) => ({ ...before, [legKey(leg)]: value }));
    setState((now) => (now === "saving" ? now : "idle"));
    setProblem("");
  }

  async function save() {
    const sent = choices;
    setState("saving");
    setProblem("");
    const refused = await saveTravel(guest.id, {
      legs: changed.map((leg) => ({ direction: leg.direction, from: leg.from, to: leg.to, need: choices[legKey(leg)] })),
    });
    if (!refused) {
      // Anything chosen while saving stays to be saved; the rest is now what the server says.
      setChoices((now) => Object.fromEntries(Object.entries(now).filter(([key, need]) => sent[key] !== need)));
      return setState("saved");
    }
    setState("idle");
    setProblem(refused === "travel_leg_changed" ? t("travel.changed") : t("rsvp.failed"));
  }

  return (
    <div role="group" aria-label={t("travel.for", { name: guest.name })} className="flex flex-col gap-3 rounded-2xl border border-stone-200 bg-white px-4 py-4">
      <h3 className="text-base font-semibold">{t("travel.for", { name: guest.name })}</h3>
      {journey.legs.length === 0 && journey.home_known && <p className="text-base text-stone-600">{t("travel.none")}</p>}
      {journey.legs.map((leg) => {
        const name = t("travel.leg", { from: leg.from, to: leg.to });
        const chosen = choices[legKey(leg)] ?? leg.need?.value;
        const touched = changed.includes(leg);
        return (
          <div key={legKey(leg)} role="group" aria-label={name} className="flex flex-col gap-2 border-t border-stone-200 pt-3">
            <p className="break-words text-base font-medium">{name}</p>
            {(Object.keys(NEED_KEYS) as Need[]).map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={chosen === value}
                onClick={() => choose(leg, value)}
                className="min-h-11 rounded-lg border border-stone-300 bg-white px-2 text-base text-stone-800 aria-pressed:border-rose-700 aria-pressed:bg-rose-700 aria-pressed:font-semibold aria-pressed:text-white"
              >
                {t(NEED_KEYS[value])}
              </button>
            ))}
            {!chosen && <p className="text-sm text-amber-800">{t("rsvp.unanswered")}</p>}
            {leg.request === "requested" && !touched && (
              <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">{t("travel.requested")}</p>
            )}
            {leg.need && !touched && (
              <p className="text-sm text-stone-600">
                {t(BY_KEYS[leg.need.by.kind], {
                  name: leg.need.by.name ?? "",
                  when: new Intl.DateTimeFormat(`${language}-IN`, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(leg.need.at)),
                })}
              </p>
            )}
          </div>
        );
      })}
      {!journey.home_known && <p className="text-sm text-stone-600">{t("travel.no_home")}</p>}
      {problem && <p role="alert" className="text-sm font-medium text-rose-700">{problem}</p>}
      {state !== "idle" && <p role="status" className="text-sm text-stone-700">{t(state === "saving" ? "rsvp.saving" : changed.length > 0 ? "rsvp.unsaved" : "rsvp.saved")}</p>}
      {journey.legs.length > 0 && (
        <button
          type="button"
          onClick={save}
          disabled={changed.length === 0 || state === "saving"}
          className="min-h-11 rounded-xl bg-rose-700 px-4 text-base font-semibold text-white disabled:bg-stone-300"
        >
          {t("travel.save")}
        </button>
      )}
    </div>
  );
}
