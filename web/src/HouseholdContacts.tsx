import { useState } from "react";
import { BOUNCE_WORDS, BounceBadge } from "./dispatch/status";
import { apiFetch } from "./api";
import { COUNTRY_OPTIONS, countryName, DEFAULT_COUNTRY } from "./countries";
import type { Contact } from "./Households";
import { APP_LABELS, CONTACT_KIND_LABELS, formatPhone, HOW_LABELS, problemOf } from "./householdLabels";
import { card, input, label, primary, secondary, Select } from "./householdUi";

// A Household's Contacts (Spec 2.1, #136): phones (with their messaging apps), emails and postal
// addresses (India by default with a PIN; any country with its own postal code); who each belongs to; which other Households share it. Add, correct (relinks in this
// Household only) and remove (unlinks here only). The API normalises and refuses; this shows it.

const APPS = ["whatsapp", "signal", "telegram"];
const VALUE_LABELS: Record<string, string> = { phone: "Phone number", email: "Email address" };
const FIELD_LABELS = { address_lines: "Address", city: "City", postal_code: "Postal code", country: "Country", apps: "Messaging apps", owner_guest_id: "Whose is it?", kind: "Kind", body: "This edit" };

/** What the Contacts section needs of a Household: the Household screen (Spec 2.1) and the Circle Household view (#130) both fit. */
export type ContactsHousehold = { id: string; guests: { id: string; name: string; age_group?: string }[]; contacts: Contact[] };
type Changed = (household: any) => void; // eslint-disable-line @typescript-eslint/no-explicit-any -- each screen takes back its own view of the Household

type Draft = { value: string; apps: string[]; owner: string; address_lines: string; city: string; postal_code: string; country: string; how: string };
const blank = (kind: string): Draft => ({
  value: "", apps: kind === "phone" ? ["whatsapp"] : [], owner: "", address_lines: "", city: "", postal_code: "", country: DEFAULT_COUNTRY, how: "app",
});
const postalBody = (d: Draft) => ({ address_lines: d.address_lines, city: d.city, postal_code: d.postal_code, country: d.country });

/** Field names for a refusal: an Indian postal code is a "PIN code". */
const labelsFor = (kind: string, d: Draft) => ({
  ...FIELD_LABELS, value: VALUE_LABELS[kind] ?? "Value", postal_code: d.country === DEFAULT_COUNTRY ? "PIN code" : "Postal code",
});

function shownValue(c: Contact): string {
  if (c.kind === "postal") {
    const place = [c.city, c.postal_code].filter(Boolean).join(" ");
    const country = c.country && c.country !== DEFAULT_COUNTRY ? `, ${countryName(c.country)}` : "";
    return `${(c.address_lines ?? "").replace(/\n/g, ", ")}, ${place}${country}`;
  }
  return c.kind === "phone" ? formatPhone(c.value ?? "") : (c.value ?? "");
}

function sharedText(shared: { name: string }[]): string {
  const n = shared.length;
  return `Also a Contact of ${n === 1 ? "1 other Household" : `${n} other Households`}: ${shared.map((h) => h.name).join(", ")}`;
}

/** The value, apps and owner fields, shared by the add and correct forms. */
function ContactFields({ kind, draft, set, household }: { kind: string; draft: Draft; set: (d: Draft) => void; household: ContactsHousehold }) {
  const owners = Object.fromEntries(household.guests.filter((g) => !g.age_group || g.age_group === "adult").map((g) => [g.id, `${g.name}'s own`]));
  return (
    <>
      {kind === "postal" ? (
        <>
          <label className={label}>
            Address
            <textarea value={draft.address_lines} onChange={(e) => set({ ...draft, address_lines: e.target.value })} rows={2} maxLength={300} className={input} />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className={label}>
              City
              <input value={draft.city} onChange={(e) => set({ ...draft, city: e.target.value })} maxLength={100} className={input} />
            </label>
            {draft.country === DEFAULT_COUNTRY ? (
              <label className={label}>
                PIN code
                <input value={draft.postal_code} onChange={(e) => set({ ...draft, postal_code: e.target.value })} inputMode="numeric" maxLength={7} className={input} />
              </label>
            ) : (
              <label className={label}>
                Postal code
                <input value={draft.postal_code} onChange={(e) => set({ ...draft, postal_code: e.target.value })} maxLength={12} placeholder="If there is one" className={input} />
              </label>
            )}
          </div>
          <Select text="Country" value={draft.country} onChange={(v) => set({ ...draft, country: v })} options={COUNTRY_OPTIONS} />
        </>
      ) : (
        <label className={label}>
          {VALUE_LABELS[kind]}
          <input value={draft.value} onChange={(e) => set({ ...draft, value: e.target.value })} type={kind === "email" ? "email" : "tel"} inputMode={kind === "email" ? "email" : "tel"} className={input} />
        </label>
      )}
      {kind === "phone" && (
        <fieldset className="flex flex-wrap gap-4 text-sm text-stone-700">
          <legend className="mb-1 text-sm text-stone-600">Messaging apps on this number</legend>
          {APPS.map((app) => (
            <label key={app} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={draft.apps.includes(app)}
                onChange={(e) => set({ ...draft, apps: e.target.checked ? APPS.filter((a) => a === app || draft.apps.includes(a)) : draft.apps.filter((a) => a !== app) })}
                className="h-5 w-5 accent-rose-700"
              />
              {APP_LABELS[app]}
            </label>
          ))}
        </fieldset>
      )}
      <Select text="Whose is it?" value={draft.owner} onChange={(v) => set({ ...draft, owner: v })} options={owners} blank="The Household's" />
      <Select text="How was this given?" value={draft.how} onChange={(v) => set({ ...draft, how: v })} options={HOW_LABELS} />
    </>
  );
}

function AddContact({ household, base, onAdded }: { household: ContactsHousehold; base: string; onAdded: (h: any, c: Contact) => void }) { // eslint-disable-line @typescript-eslint/no-explicit-any
  const [kind, setKind] = useState("phone");
  const [draft, setDraft] = useState<Draft>(blank("phone"));
  const [problem, setProblem] = useState("");

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setProblem("");
    const body =
      kind === "postal"
        ? { kind, ...postalBody(draft), owner_guest_id: draft.owner || null, how: draft.how }
        : { kind, value: draft.value, ...(kind === "phone" ? { apps: draft.apps } : {}), owner_guest_id: draft.owner || null, how: draft.how };
    const response = await apiFetch(`${base}/contacts`, { method: "POST", body: JSON.stringify(body) });
    if (response.ok) {
      const result = await response.json();
      setDraft(blank(kind));
      onAdded(result, result.contact);
    } else setProblem(await problemOf(response, labelsFor(kind, draft)));
  }

  return (
    <form onSubmit={add} aria-label="Add a Contact" className={card}>
      <h3 className="text-base font-semibold text-stone-900">Add a Contact</h3>
      <Select text="Kind" value={kind} onChange={(k) => { setKind(k); setDraft(blank(k)); setProblem(""); }} options={CONTACT_KIND_LABELS} />
      <ContactFields kind={kind} draft={draft} set={setDraft} household={household} />
      <button type="submit" className={primary}>Add Contact</button>
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </form>
  );
}

function ContactRow({ household, base, contact, onChanged }: { household: ContactsHousehold; base: string; contact: Contact; onChanged: Changed }) {
  const [mode, setMode] = useState<"view" | "correct" | "remove">("view");
  const [draft, setDraft] = useState<Draft>({
    value: contact.kind === "phone" ? formatPhone(contact.value ?? "") : (contact.value ?? ""),
    apps: contact.apps,
    owner: contact.owner_guest_id ?? "",
    address_lines: contact.address_lines ?? "",
    city: contact.city ?? "",
    postal_code: contact.postal_code ?? "",
    country: contact.country ?? DEFAULT_COUNTRY,
    how: "app",
  });
  const [problem, setProblem] = useState("");
  const owner = household.guests.find((g) => g.id === contact.owner_guest_id);

  async function send(path: string, method: string, body: object) {
    setProblem("");
    const response = await apiFetch(`${base}/contacts/${contact.id}${path}`, { method, body: JSON.stringify(body) });
    if (response.ok) {
      setMode("view");
      onChanged(await response.json());
    } else setProblem(await problemOf(response, labelsFor(contact.kind, draft)));
  }

  function save(event: React.FormEvent) {
    event.preventDefault();
    const value = contact.kind === "postal" ? postalBody(draft) : { value: draft.value };
    send("", "PATCH", { ...value, ...(contact.kind === "phone" ? { apps: draft.apps } : {}), owner_guest_id: draft.owner || null, how: draft.how });
  }

  return (
    <li data-testid="contact" className="flex flex-col gap-1 px-4 py-3">
      <p className="flex items-start justify-between gap-3">
        <span className="break-words text-base font-medium text-stone-900">{shownValue(contact)}</span>
        <span className="shrink-0 text-xs text-stone-500">{CONTACT_KIND_LABELS[contact.kind]}</span>
      </p>
      {contact.kind === "phone" && (
        <p className="text-sm text-stone-600">{contact.apps.length ? contact.apps.map((a) => APP_LABELS[a]).join(" · ") : "No messaging apps"}</p>
      )}
      <p className="text-sm text-stone-600">{owner ? `${owner.name}'s own` : "The Household's"}</p>
      {contact.bounce_state && contact.bounce_state !== "none" && (
        <>
          <BounceBadge>{BOUNCE_WORDS[contact.bounce_state]}</BounceBadge>
          <p className="text-sm text-amber-800">
            {contact.bounce_state === "bouncing"
              ? "Email to this address came back. Correct the address, or send their Invitation personally."
              : "They marked our email as spam, so Bulk email to it has stopped. Send their Invitation personally."}
          </p>
        </>
      )}
      {contact.shared_with.length > 0 && <p className="text-sm text-amber-800">{sharedText(contact.shared_with)}</p>}
      {mode === "view" && (
        <div className="flex gap-4">
          <button type="button" onClick={() => setMode("correct")} className="text-sm font-medium text-rose-700">Correct</button>
          <button type="button" onClick={() => setMode("remove")} className="text-sm font-medium text-rose-700">Remove</button>
        </div>
      )}
      {mode === "correct" && (
        <form onSubmit={save} aria-label={`Correct ${CONTACT_KIND_LABELS[contact.kind]}`} className="mt-2 flex flex-col gap-3 rounded-lg bg-stone-50 p-3">
          {contact.shared_with.length > 0 && <p className="text-sm text-stone-600">Correcting changes it for this Household only.</p>}
          <ContactFields kind={contact.kind} draft={draft} set={setDraft} household={household} />
          <div className="flex gap-2">
            <button type="submit" className={`${primary} flex-1`}>Save</button>
            <button type="button" onClick={() => setMode("view")} className={secondary}>Cancel</button>
          </div>
        </form>
      )}
      {mode === "remove" && (
        <div className="mt-2 flex flex-col gap-2 rounded-lg bg-stone-50 p-3">
          <p className="text-sm text-stone-700">It stays with any other Household that has it.</p>
          <button type="button" onClick={() => send("/remove", "POST", { how: "app" })} className={primary}>Yes, remove it from this Household</button>
          <button type="button" onClick={() => setMode("view")} className={secondary}>Keep it</button>
        </div>
      )}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </li>
  );
}

/** The Contacts section of the Household screen. */
export function HouseholdContacts({ household, onChanged, base }: { household: ContactsHousehold; onChanged: Changed; base?: string }) {
  const path = base ?? `/households/${household.id}`;
  const [notice, setNotice] = useState("");
  return (
    <section aria-labelledby="contacts-heading" className="flex flex-col gap-3">
      <h2 id="contacts-heading" className="text-lg font-semibold text-stone-900">
        Contacts <span className="text-sm font-normal text-stone-500">{household.contacts.length}</span>
      </h2>
      {household.contacts.length === 0 ? (
        <p className="text-base text-stone-600">No Contacts yet.</p>
      ) : (
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {household.contacts.map((c) => (
            <ContactRow key={`${c.id}-${c.apps.join()}-${c.owner_guest_id}`} household={household} base={path} contact={c} onChanged={(h) => { setNotice(""); onChanged(h); }} />
          ))}
        </ul>
      )}
      {notice && <p role="status" className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">{notice}</p>}
      <AddContact household={household} base={path} onAdded={(h, c) => { setNotice(c.shared_with.length ? sharedText(c.shared_with) : ""); onChanged(h); }} />
    </section>
  );
}
