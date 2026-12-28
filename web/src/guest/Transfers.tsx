import { useState } from "react";
import { BY_KEYS, type GuestRides, type Ride, useAnswers } from "./Attendance";
import type { CatalogueKey } from "./catalogue";
import type { LinkCeremony, LinkGuest } from "./linkTypes";
import { useLanguage, useT } from "./useT";

// Transfer Needs on the link pages (Spec 4.3, #202): one card a Guest, inside the travel and stay
// section, with the four local rides of each Ceremony they attend and one Save button. A needed ride
// takes a typed place, its city (the Ceremony's to start with) and a time. It is shown as a request
// the families will confirm, never a booking; nothing here mentions cost.

type Need = NonNullable<Ride["need"]>["value"];
type Draft = { need?: Need; place?: string; city?: string; time?: string };
const NEED_KEYS: Record<Need, CatalogueKey> = { needed: "transfer.need.needed", not_needed: "transfer.need.not_needed" };
const KIND_KEYS: Record<Ride["kind"], CatalogueKey> = {
  arrival: "transfer.kind.arrival", to_ceremony: "transfer.kind.to_ceremony",
  from_ceremony: "transfer.kind.from_ceremony", departure: "transfer.kind.departure",
};
const PLACE_KEYS: Record<Ride["kind"], CatalogueKey> = {
  arrival: "transfer.place.pickup", to_ceremony: "transfer.place.pickup",
  from_ceremony: "transfer.place.drop", departure: "transfer.place.drop",
};
const TIME_KEYS: Record<Ride["kind"], CatalogueKey> = {
  arrival: "transfer.time.arrival", to_ceremony: "transfer.time.pickup",
  from_ceremony: "transfer.time.pickup", departure: "transfer.time.departure",
};
const rideKey = (ride: Ride) => `${ride.ceremony_id}|${ride.kind}`;

export function GuestRideCard({ guest, rides, ceremonies }: { guest: LinkGuest; rides: GuestRides; ceremonies: LinkCeremony[] }) {
  const t = useT();
  const language = useLanguage();
  const { saveTransfers } = useAnswers();
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [problem, setProblem] = useState("");

  /** What the page shows for a ride: the draft over what is saved, the Ceremony's city to start with. */
  function shown(ride: Ride, draft: Draft = drafts[rideKey(ride)] ?? {}) {
    return {
      need: draft.need ?? ride.need?.value,
      place: draft.place ?? ride.need?.place ?? "",
      city: draft.city ?? ride.need?.city ?? ride.city,
      time: draft.time ?? ride.need?.time ?? "",
    };
  }

  // Only what differs from what is saved, and only for rides still on the page.
  const changed = rides.rides.filter((ride) => {
    const now = shown(ride);
    if (!drafts[rideKey(ride)] || !now.need) return false;
    if (now.need !== ride.need?.value) return true;
    return now.need === "needed" && (now.place !== ride.need.place || now.city !== ride.need.city || now.time !== ride.need.time);
  });

  function edit(ride: Ride, change: Draft) {
    setDrafts((before) => ({ ...before, [rideKey(ride)]: { ...before[rideKey(ride)], ...change } }));
    setState((now) => (now === "saving" ? now : "idle"));
    setProblem("");
  }

  async function save() {
    const sent = drafts;
    const transfers = changed.map((ride) => {
      const { need, place, city, time } = shown(ride);
      const base = { ceremony_id: ride.ceremony_id, kind: ride.kind, need };
      return need === "needed" ? { ...base, place: place.trim(), city: city.trim(), time } : base;
    });
    if (transfers.some((r) => "place" in r && (!r.place || !r.city || !r.time))) return setProblem(t("transfer.details"));
    setState("saving");
    setProblem("");
    const refused = await saveTransfers(guest.id, { transfers });
    if (!refused) {
      // A ride touched while saving stays exactly as it is on the page (saving Not needed erases its
      // details on the server, which would otherwise empty the fields); the rest is what the server says.
      setDrafts((now) => Object.fromEntries(rides.rides.flatMap((ride) => {
        const key = rideKey(ride);
        return now[key] && now[key] !== sent[key] ? [[key, shown(ride, now[key])]] : [];
      })));
      return setState("saved");
    }
    setState("idle");
    setProblem(refused === "transfer_not_open" ? t("transfer.changed") : t("rsvp.failed"));
  }

  const asked = [...new Set(rides.rides.map((r) => r.ceremony_id))];
  const field = (ride: Ride, label: CatalogueKey, type: "text" | "time", value: string, name: keyof Draft, maxLength?: number) => (
    <label className="flex min-w-0 flex-col gap-1 text-sm text-stone-700">
      {t(label)}
      <input
        type={type}
        value={value}
        maxLength={maxLength}
        onChange={(e) => edit(ride, { [name]: e.target.value })}
        className="min-h-11 w-full rounded-lg border border-stone-300 bg-white px-2 text-base"
      />
    </label>
  );

  return (
    <div role="group" aria-label={t("transfer.for", { name: guest.name })} className="flex flex-col gap-3 rounded-2xl border border-stone-200 bg-white px-4 py-4">
      <h3 className="text-base font-semibold">{t("transfer.for", { name: guest.name })}</h3>
      <p className="text-sm text-stone-700">{t("transfer.note")}</p>
      {asked.map((id) => {
        const ceremony = ceremonies.find((c) => c.id === id)?.name ?? "";
        return (
          <div key={id} className="flex flex-col gap-3 border-t border-stone-200 pt-3">
            <h4 className="text-base font-semibold">{ceremony}</h4>
            {rides.rides.filter((r) => r.ceremony_id === id).map((ride) => {
              const now = shown(ride);
              const kind = t(KIND_KEYS[ride.kind]);
              const touched = changed.includes(ride);
              return (
                <div key={ride.kind} role="group" aria-label={t("transfer.ride", { ceremony, ride: kind })} className="flex flex-col gap-2">
                  <p className="text-base font-medium">{kind}</p>
                  <div className="grid grid-cols-2 gap-2">
                    {(Object.keys(NEED_KEYS) as Need[]).map((value) => (
                      <button
                        key={value}
                        type="button"
                        aria-pressed={now.need === value}
                        onClick={() => edit(ride, { need: value })}
                        className="min-h-11 rounded-lg border border-stone-300 bg-white px-2 text-base text-stone-800 aria-pressed:border-rose-700 aria-pressed:bg-rose-700 aria-pressed:font-semibold aria-pressed:text-white"
                      >
                        {t(NEED_KEYS[value])}
                      </button>
                    ))}
                  </div>
                  {!now.need && <p className="text-sm text-amber-800">{t("rsvp.unanswered")}</p>}
                  {now.need === "needed" && (
                    <div className="flex flex-col gap-2">
                      {field(ride, PLACE_KEYS[ride.kind], "text", now.place, "place", 200)}
                      {field(ride, "transfer.city", "text", now.city, "city", 120)}
                      {field(ride, TIME_KEYS[ride.kind], "time", now.time, "time")}
                    </div>
                  )}
                  {ride.request === "requested" && !touched && (
                    <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">{t("transfer.requested")}</p>
                  )}
                  {ride.need && !touched && (
                    <p className="text-sm text-stone-600">
                      {t(BY_KEYS[ride.need.by.kind], {
                        name: ride.need.by.name ?? "",
                        when: new Intl.DateTimeFormat(`${language}-IN`, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(ride.need.at)),
                      })}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        );
      })}
      {problem && <p role="alert" className="text-sm font-medium text-rose-700">{problem}</p>}
      {state !== "idle" && <p role="status" className="text-sm text-stone-700">{t(state === "saving" ? "rsvp.saving" : changed.length > 0 ? "rsvp.unsaved" : "rsvp.saved")}</p>}
      <button
        type="button"
        onClick={save}
        disabled={changed.length === 0 || state === "saving"}
        className="min-h-11 rounded-xl bg-rose-700 px-4 text-base font-semibold text-white disabled:bg-stone-300"
      >
        {t("transfer.save")}
      </button>
    </div>
  );
}
