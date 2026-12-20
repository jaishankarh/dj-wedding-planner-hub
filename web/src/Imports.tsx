import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { card, Link, primary, secondary } from "./householdUi";
import { NoPermission } from "./NoPermission";

// Import (Spec 2.3, #142): upload a CSV in the template's shape, read the dry-run preview, then Apply or
// Cancel. Staff screen, English only, laid out for a 390 px phone. Needs Import Households; the API
// decides and this screen shows its answers. The file is read in the browser and sent once; the API
// parses it in memory and never stores it. Later tickets add Excel, the mapping step and Update/Skip.

type Counts = { create: number; update: number; skip: number; error: number };
type Summary = { households: Counts; guests: number };
type Problem = { row: number; field: string; code: string; allowed?: string[] };
type PlannedGuest = {
  name: string; side: string; row: number; diet?: string | null; food_needs?: string[]; access_needs?: string[];
  birth_date?: string | null; stated_age?: number | null; age_group?: string | null;
};
type PlannedHousehold = {
  name: string;
  action: "create" | "update" | "skip" | "error";
  default_side: string | null;
  preferred_channel?: string | null;
  preferred_language?: string | null;
  guests: PlannedGuest[];
  contacts: { kind: string; value: string; row: number; field?: string }[];
  errors: Problem[];
  warnings?: Problem[];
};
type Preview = { id: string; summary: Summary; page: number; page_size: number; total: number; households: PlannedHousehold[] };

const FILE_PROBLEMS: Record<string, string> = {
  wrong_headings: "The first row must have these headings: Household name, Guest name, Side, phone, email (the template has more columns you can add). Download the template and fill that in.",
  not_utf8: "That file isn't a UTF-8 CSV. In your spreadsheet, save it as CSV (UTF-8).",
  empty_file: "That file is empty.",
  no_rows: "That file has headings but no Guests.",
  too_many_rows: "That file has more than 5,000 rows. Split it into two.",
  too_many_columns: "That file has more than 60 columns.",
  file_too_large: "That file is over 5 MB.",
  unsupported_kind: "Only CSV files can be imported for now.",
  not_a_sheet: "That file couldn't be read as a CSV.",
};
const FIELD_LABELS: Record<string, string> = {
  household_name: "Household name", guest_name: "Guest name", side: "Side", phone: "Phone", phone_2: "Phone 2", phone_3: "Phone 3",
  email: "Email", email_2: "Email 2", address: "Address", city: "City", postal_code: "Postal code", country: "Country",
  preferred_channel: "Preferred channel", preferred_language: "Preferred language", diet: "Diet", food_needs: "Food needs",
  access_needs: "Access needs", birth_date: "Birth date", age: "Age", guests: "Guests",
};
const CODE_LABELS: Record<string, string> = {
  required: "is missing", too_long: "is too long", invalid_side: "isn't bride or groom", invalid_phone: "isn't a valid phone number",
  invalid_email: "isn't a valid email address", duplicate_guest: "repeats a Guest already in this Household",
  household_full: "has more Guests than the Household Size Cap allows",
  conflicting_value: "differs from an earlier row of this Household",
  invalid_birth_date: "isn't a date (write 15/03/2010 or 2010-03-15)", birth_date_in_future: "is in the future",
  birth_date_too_old: "is more than 120 years ago", invalid_age: "isn't an age in whole years (0 to 120)",
  age_and_birth_date: "is given together with a birth date: give one or the other",
  needs_enter_rsvps: "can only be imported by someone with the Enter RSVPs Permission",
  invalid_pin: "isn't a 6-digit PIN code", invalid_postal_code: "isn't a postal code", invalid_country: "isn't a country code like IN",
  shared_contact: "is also used by another Household in this file",
};
const CHOICE_CODES = new Set(["invalid_channel", "invalid_language", "invalid_diet", "invalid_food_needs", "invalid_access_needs"]);
const CHANNEL_LABELS: Record<string, string> = {
  email: "Email", whatsapp: "WhatsApp", signal: "Signal", telegram: "Telegram", hand_delivery: "Hand delivery", post: "Post",
};
const LANGUAGE_LABELS: Record<string, string> = { en: "English", kn: "Kannada", ta: "Tamil", hi: "Hindi" };
const ACTION_LABELS: Record<string, string> = { create: "Create", update: "Update", skip: "Skip", error: "Error" };
const FILTERS = ["", "error", "create", "update", "skip"] as const;
const BOUNDARY = "----guestlist7e1c0b";

/** The multipart body as text (the file is text), so the API wrapper can hash it as it does every write. */
function multipart(text: string): string {
  return `--${BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="guest-list.csv"\r\nContent-Type: text/csv\r\n\r\n${text}\r\n--${BOUNDARY}--\r\n`;
}

const words = (value: string) => value.replace(/_/g, " ");

function describe(e: Problem): string {
  const field = FIELD_LABELS[e.field] ?? e.field;
  const what = CHOICE_CODES.has(e.code) && e.allowed?.length ? `isn't one of: ${e.allowed.map(words).join(", ")}` : (CODE_LABELS[e.code] ?? "is not valid");
  return `Row ${e.row}: ${field} ${what}`;
}

function guestLine(g: PlannedGuest): string {
  return [g.name, g.age_group, g.diet ? words(g.diet) : null, ...(g.food_needs ?? []).map(words), ...(g.access_needs ?? []).map(words)].filter(Boolean).join(" · ");
}

export function Imports() {
  const [refused, setRefused] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [batch, setBatch] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function upload(file: File) {
    setProblem(null);
    setBusy(true);
    try {
      const response = await apiFetch("/imports", {
        method: "POST",
        body: multipart(await file.text()),
        headers: { "Content-Type": `multipart/form-data; boundary=${BOUNDARY}` },
      });
      if (response.status === 403) return setRefused(true);
      const body = await response.json().catch(() => ({}));
      if (response.status === 201) setBatch(body.id);
      else setProblem(FILE_PROBLEMS[body.reason] ?? "That file couldn't be read.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/households" className="text-sm text-rose-700">← Households</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Import a guest list</h1>
      </header>
      {refused ? (
        <NoPermission />
      ) : done ? (
        <section className={card}>
          <p role="status" className="text-base text-stone-800">{done}</p>
          <Link to="/households" className={`${primary} text-center`}>See the Households</Link>
        </section>
      ) : batch ? (
        <PreviewScreen id={batch} onDone={setDone} onRefused={() => setRefused(true)} onCancelled={() => { setBatch(null); setDone("Import cancelled. Nothing was saved."); }} />
      ) : (
        <section className={card}>
          <p className="text-sm text-stone-600">
            One row per Guest. Rows with the same Household name become one Household. Nothing is saved until you press Apply.
          </p>
          <a href="/api/imports/template.csv" download className={`${secondary} text-center`}>Download the template</a>
          <label className="flex flex-col gap-1 text-sm text-stone-600">
            Guest list (CSV file)
            <input type="file" accept=".csv,text/csv" disabled={busy} onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); }} className="w-full text-base text-stone-900" />
          </label>
          {busy && <p role="status" className="text-sm text-stone-500">Reading the file…</p>}
          {problem && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{problem}</p>}
        </section>
      )}
    </main>
  );
}

function PreviewScreen({ id, onDone, onRefused, onCancelled }: { id: string; onDone: (m: string) => void; onRefused: () => void; onCancelled: () => void }) {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("");
  const [page, setPage] = useState(1);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const params = new URLSearchParams({ page: String(page) });
    if (filter) params.set("action", filter);
    const response = await apiFetch(`/imports/${id}/preview?${params}`);
    if (response.status === 403) return onRefused();
    if (response.status === 409) return setProblem("This preview has expired or was already used. Upload the file again.");
    if (response.ok) setPreview(await response.json());
  }, [id, filter, page, onRefused]);
  useEffect(() => {
    const timer = setTimeout(() => load().catch(() => undefined), 0);
    return () => clearTimeout(timer);
  }, [load]);

  async function finish(verb: "apply" | "cancel") {
    setBusy(true);
    setProblem(null);
    try {
      const response = await apiFetch(`/imports/${id}/${verb}`, { method: "POST", body: "{}" });
      const body = await response.json().catch(() => ({}));
      if (response.status === 403) return onRefused();
      if (response.ok && verb === "cancel") return onCancelled();
      if (response.ok) return onDone(`Done. ${body.households_created} Households and ${body.guests_created} Guests were added.`);
      setProblem(body.error === "apply_failed" ? "Nothing was saved because a Household couldn't be added. Upload the file again." : "This preview has expired or was already used. Upload the file again.");
    } finally {
      setBusy(false);
    }
  }

  if (!preview) return problem ? <p role="alert" className="text-base text-stone-800">{problem}</p> : <p className="text-base text-stone-500">Reading the preview…</p>;
  const { households: counts, guests } = preview.summary;
  const pages = Math.max(1, Math.ceil(preview.total / preview.page_size));
  return (
    <>
      <section aria-label="Summary" className={card}>
        <h2 className="text-lg font-semibold text-stone-900">Preview</h2>
        <p data-testid="summary" className="text-base text-stone-800">
          {counts.create} to create ({guests} Guests){counts.error > 0 && <> · <strong>{counts.error} with errors</strong>, left out</>}
        </p>
        <div role="group" aria-label="Show" className="flex gap-2">
          {FILTERS.map((f) => (
            <button key={f} type="button" aria-pressed={filter === f} onClick={() => { setFilter(f); setPage(1); }} className={`${secondary} flex-1 !px-2 !py-2 text-sm ${filter === f ? "!border-rose-700 !text-rose-700" : ""}`}>
              {f ? `${ACTION_LABELS[f]} (${counts[f]})` : "All"}
            </button>
          ))}
        </div>
      </section>

      <ul aria-label="Households in this file" className="flex flex-col gap-3">
        {preview.households.map((h, i) => (
          <li key={`${h.name}-${i}`} data-testid="planned" className={card}>
            <div className="flex items-baseline justify-between gap-2">
              <h3 className="text-base font-semibold text-stone-900">{h.name || "(no Household name)"}</h3>
              <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${h.action === "error" ? "bg-red-100 text-red-800" : "bg-emerald-100 text-emerald-800"}`}>{ACTION_LABELS[h.action]}</span>
            </div>
            {h.errors.length > 0 && (
              <ul className="flex flex-col gap-1 text-sm text-red-800">
                {h.errors.map((e, n) => <li key={n}>{describe(e)}</li>)}
              </ul>
            )}
            {h.action !== "error" && (
              <>
                <p className="text-sm text-stone-600">{h.guests.length === 1 ? "1 Guest" : `${h.guests.length} Guests`}</p>
                <ul className="flex flex-col gap-0.5 text-sm text-stone-600">
                  {h.guests.map((g, n) => <li key={n}>{guestLine(g)}</li>)}
                </ul>
                {h.contacts.length > 0 && <p className="text-sm text-stone-500">{h.contacts.map((c) => c.value).join(" · ")}</p>}
                {(h.preferred_channel || h.preferred_language) && (
                  <p className="text-sm text-stone-500">{[h.preferred_channel && CHANNEL_LABELS[h.preferred_channel], h.preferred_language && LANGUAGE_LABELS[h.preferred_language]].filter(Boolean).join(" · ")}</p>
                )}
              </>
            )}
            {(h.warnings ?? []).length > 0 && (
              <ul className="flex flex-col gap-1 text-sm text-amber-800">
                {(h.warnings ?? []).map((w, n) => <li key={n}>{describe(w)}</li>)}
              </ul>
            )}
          </li>
        ))}
      </ul>
      {pages > 1 && (
        <nav aria-label="Pages" className="flex items-center justify-between text-sm text-stone-600">
          <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)} className={secondary}>Previous</button>
          <span>Page {page} of {pages}</span>
          <button type="button" disabled={page >= pages} onClick={() => setPage(page + 1)} className={secondary}>Next</button>
        </nav>
      )}

      {problem && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{problem}</p>}
      <div className="sticky bottom-0 flex gap-3 bg-stone-50 py-3">
        <button type="button" disabled={busy} onClick={() => void finish("cancel")} className={`${secondary} flex-1`}>Cancel</button>
        <button type="button" disabled={busy || counts.create === 0} onClick={() => void finish("apply")} className={`${primary} flex-1`}>Apply</button>
      </div>
    </>
  );
}
