import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { APP_LABELS, CONTACT_KIND_LABELS, formatPhone } from "./householdLabels";

// The Contact correction record on the Admin's Household screen (Spec 2.2, #130): every time an
// Inviter fixed, added or removed a Contact of this Household: who, when, the old and new value.
// Read through the API's access check (Manage Households, within reach). Staff screen, English only.

type Entry = {
  id: string; kind: string; action: "fixed" | "added" | "removed" | "changed"; by: { id: string; name: string };
  old: Record<string, unknown> | null; new: Record<string, unknown> | null; at: string;
};

const ACTIONS: Record<string, string> = { fixed: "Fixed", added: "Added", removed: "Removed", changed: "Changed" };
const FIELDS: Record<string, string> = { apps: "Messaging apps", owner_guest_id: "Whose is it?", address_lines: "Address", city: "City", postal_code: "Postal code", country: "Country" };

/** One side of a correction as text: the value, or the fields that changed. */
function shown(kind: string, side: Record<string, unknown> | null): string {
  if (side === null) return "none";
  return Object.entries(side)
    .map(([field, value]) => {
      const text = Array.isArray(value) ? value.map((a) => APP_LABELS[String(a)] ?? String(a)).join(", ") || "none" : String(value ?? "none");
      const plain = field === "value" ? (kind === "phone" ? formatPhone(text) : text) : text;
      return field === "value" ? plain : `${FIELDS[field] ?? field}: ${plain}`;
    })
    .join("; ");
}

function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function ContactCorrections({ householdId }: { householdId: string }) {
  const [entries, setEntries] = useState<Entry[] | null>(null);
  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/households/${householdId}/contact-corrections`);
      if (live && response.ok) setEntries((await response.json()).corrections);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [householdId]);
  if (entries === null) return null;
  return (
    <section aria-labelledby="corrections-heading" className="flex flex-col gap-3">
      <h2 id="corrections-heading" className="text-lg font-semibold text-stone-900">
        Contact corrections <span className="text-sm font-normal text-stone-500">{entries.length}</span>
      </h2>
      {entries.length === 0 ? (
        <p className="text-base text-stone-600">No Inviter has corrected a Contact of this Household.</p>
      ) : (
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {entries.map((e) => (
            <li key={e.id} data-testid="correction" className="flex flex-col gap-1 px-4 py-3">
              <p className="text-base font-medium text-stone-900">{ACTIONS[e.action]} {CONTACT_KIND_LABELS[e.kind]?.toLowerCase()}</p>
              <p className="break-words text-sm text-stone-700">From: {shown(e.kind, e.old)}</p>
              <p className="break-words text-sm text-stone-700">To: {shown(e.kind, e.new)}</p>
              <p className="text-sm text-stone-500">{e.by.name} · {when(e.at)}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
