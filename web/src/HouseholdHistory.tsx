import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { countryName } from "./countries";
import { ACCESS_NEED_LABELS, ACTION_LABELS, APP_LABELS, CHANNEL_LABELS, CONTACT_KIND_LABELS, DIET_LABELS, FOOD_NEED_LABELS, formatLocation, formatPhone, HEARD_LABELS, HOW_LABELS, LANGUAGE_LABELS, SIDE_LABELS, STAY_NEED_LABELS } from "./householdLabels";
import { Link, secondary } from "./householdUi";
import { NoPermission } from "./NoPermission";

// The Household history at /households/<id>/history (Spec 2.1, #136): every change to the
// Household, its Contacts and its Guests, newest first, with who made it, how and when. Ids are
// left out; values are shown old → new. Readable for a removed Household too.

type Change = { old: unknown; new: unknown };
type Entry = {
  id: string;
  at: string;
  action: string;
  how: string;
  actor: { id: string; name: string; link?: boolean } | null; // link: a Magic Link, named by the API
  guest_id: string | null;
  contact_id: string | null;
  changes: Record<string, Change>;
};

const HIDDEN = new Set(["contact_id", "owner_guest_id", "ceremony_id", "invited_how"]);
const FIELD_NAMES: Record<string, string> = {
  name: "Name", default_side: "Default Side", preferred_language: "Preferred Language", preferred_channel: "Preferred Channel",
  home_city: "Home city", side: "Side", kind: "Kind", value: "Value", apps: "Apps", address_lines: "Address", city: "City",
  postal_code: "Postal code", country: "Country", home_location: "Home location", removed: "Removed", diet: "Diet", food_needs: "Food Needs", access_needs: "Access Needs",
  staff_note: "Staff Note", guest: "Guest", attendance: "Attendance", arrival: "Arrives", departure: "Leaves", stay_need: "Stay Need", travel_leg: "Travel Leg", travel_need: "Travel Need", transfer: "Ride", transfer_need: "Transfer Need", transfer_details: "Place or time", ceremony: "Ceremony", excluded: "Left out", exclusions_ended: "Exclusions ended", import_batch_id: "Import Batch", send_each_ceremony_asset: "Each Ceremony's card separately", link: "Link",
};

// Codes shown in words, per field; the fields in a fixed reading order.
const VALUE_LABELS: Record<string, Record<string, string>> = {
  side: SIDE_LABELS, default_side: SIDE_LABELS, preferred_channel: CHANNEL_LABELS, preferred_language: LANGUAGE_LABELS,
  attendance: { attending: "Attending", not_attending: "Not attending" }, stay_need: STAY_NEED_LABELS, travel_need: STAY_NEED_LABELS,
  transfer: { arrival: "Arrival", to_ceremony: "To the Ceremony", from_ceremony: "From the Ceremony", departure: "Departure" },
  transfer_need: { needed: "Needed", not_needed: "Not needed" },
  kind: CONTACT_KIND_LABELS, apps: APP_LABELS, diet: DIET_LABELS, food_needs: FOOD_NEED_LABELS, access_needs: ACCESS_NEED_LABELS,
  link: { household: "Household Link", guest: "Guest Link" },
};
const ORDER = ["guest", "ceremony", "attendance", "arrival", "departure", "stay_need", "travel_leg", "travel_need", "transfer", "transfer_need", "transfer_details", "kind", "name", "value", "address_lines", "city", "postal_code", "country", "apps", "default_side", "side", "preferred_language", "preferred_channel", "home_city", "home_location", "send_each_ceremony_asset", "diet", "food_needs", "access_needs", "staff_note", "removed", "import_batch_id"];
const rank = (field: string) => (ORDER.includes(field) ? ORDER.indexOf(field) : ORDER.length);

function shown(value: unknown, field = ""): string {
  if (field === "import_batch_id" && typeof value === "string") return value.slice(0, 8); // the batch's short id
  if (field === "diet" && value === null) return "not answered";
  if (value === null || value === undefined || value === "") return "—";
  const words = VALUE_LABELS[field] ?? {};
  if (Array.isArray(value)) return value.length ? value.map((v) => words[v] ?? String(v)).join(", ") : "none";
  if (typeof value === "string" && words[value]) return words[value];
  if (typeof value === "string" && field === "value" && value.startsWith("+")) return formatPhone(value);
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (field === "country" && typeof value === "string") return countryName(value);
  if (field === "home_location" && typeof value === "object") return formatLocation(value as { lat: number; lng: number });
  return String(value).replace(/\n/g, ", ");
}

const PAGE = 50;

export function HouseholdHistory({ id }: { id: string }) {
  const [name, setName] = useState("");
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [total, setTotal] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "refused" | "missing">("loading");

  const load = useCallback(async (offset: number, live: () => boolean = () => true) => {
    const response = await apiFetch(`/households/${id}/history?limit=${PAGE}&offset=${offset}`);
    if (!live()) return;
    if (response.status === 403) return setState("refused");
    if (!response.ok) return setState("missing");
    const body = await response.json();
    setTotal(body.total);
    setEntries((before) => (offset === 0 ? body.entries : [...(before ?? []), ...body.entries]));
    setState("ready");
  }, [id]);

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/households/${id}`);
      if (live && response.ok) setName((await response.json()).name);
      await load(0, () => live);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id, load]);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to={`/households/${id}`} className="text-sm text-rose-700">← {name || "Household"}</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">History</h1>
        {entries && <p className="mt-1 text-sm text-stone-500">{total === 1 ? "1 change" : `${total} changes`}, newest first</p>}
      </header>
      {state === "refused" && <NoPermission />}
      {state === "missing" && <p role="alert" className="text-base text-stone-700">That Household isn't there.</p>}
      {entries && (
        <ol aria-label="Changes" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {entries.map((e) => (
            <li key={e.id} data-testid="history-entry" className="flex flex-col gap-1 px-4 py-3">
              <p className="flex items-start justify-between gap-3">
                <span className="text-base font-medium text-stone-900">{ACTION_LABELS[e.action] ?? e.action.replace(/_/g, " ")}</span>
                <time dateTime={e.at} className="shrink-0 text-xs text-stone-500">
                  {new Date(e.at).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })}
                </time>
              </p>
              <p className="text-sm text-stone-600">{e.actor?.link ? e.actor.name : `${e.actor?.name ?? "Seed data"} · ${HOW_LABELS[e.how] ?? HEARD_LABELS[e.how] ?? e.how}`}</p>
              <ul className="text-sm text-stone-700">
                {Object.entries(e.changes)
                  .filter(([field]) => !HIDDEN.has(field))
                  .sort(([a], [b]) => rank(a) - rank(b))
                  .map(([field, change]) => (
                    <li key={field} className="break-words">
                      {FIELD_NAMES[field] ?? field.replace(/_/g, " ")}: {change.old === null ? shown(change.new, field) : `${shown(change.old, field)} → ${shown(change.new, field)}`}
                    </li>
                  ))}
              </ul>
            </li>
          ))}
        </ol>
      )}
      {entries && entries.length < total && (
        <button type="button" onClick={() => load(entries.length)} className={secondary}>Show more</button>
      )}
    </main>
  );
}
