import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { card, Link, primary, secondary } from "./householdUi";
import { NoPermission } from "./NoPermission";

// Import (Spec 2.3, #142, #144): upload a CSV or Excel file, choose the sheet when there are several,
// say which column means what, read the dry-run preview, then Apply or Cancel. Staff screen, English
// only, laid out for a 390 px phone. Needs Import Households; the API decides and this screen shows its
// answers. The file is sent once as bytes; the API parses it in memory and never stores it. Columns set
// to Ignore are dropped and never stored. Later tickets add Update/Skip and the remaining fields.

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
type FieldSpec = { key: string; label: string; required: boolean };
type SheetInfo = {
  name: string; hidden: boolean; problem: string | null; headings: string[]; rows: number; sample: string[][];
  from_saved: boolean; suggested: Record<string, number>;
};
type Uploaded = { id: string; fields: FieldSpec[]; sheets: SheetInfo[] };

const FILE_PROBLEMS: Record<string, string> = {
  not_utf8: "That file isn't a UTF-8 CSV. In your spreadsheet, save it as CSV (UTF-8).",
  empty_file: "That file is empty.",
  no_rows: "That sheet has headings but no Guests.",
  too_many_rows: "That sheet has more than 5,000 rows. Split it into two.",
  too_many_columns: "That sheet has more than 60 columns.",
  file_too_large: "That file is over 5 MB.",
  unsupported_kind: "Only CSV and Excel (.xlsx) files can be imported.",
  not_a_sheet: "That file couldn't be read as a spreadsheet.",
  macro_enabled: "That workbook has macros (.xlsm). Save a copy as a plain Excel workbook (.xlsx) and upload that.",
  old_excel_format: "That is an old Excel file (.xls). Open it and save it as .xlsx or CSV, then upload that.",
  password_protected: "That file is password-protected or encrypted. Remove the password, save it again and upload that.",
  file_expands_too_much: "That file is far bigger than it looks once opened, so it was refused.",
};
const MAPPING_PROBLEMS: Record<string, string> = {
  not_mapped: "needs a column", column_used_twice: "is on a column already used", invalid_column: "isn't a column of this sheet",
  unknown_field: "isn't something that can be imported",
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

/** The multipart body as bytes (an Excel file isn't text), so the API wrapper can hash it as it does every write. */
function multipart(file: Uint8Array, name: string): Uint8Array<ArrayBuffer> {
  const safe = name.replace(/[^A-Za-z0-9._-]/g, "_");
  const head = new TextEncoder().encode(`--${BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="${safe}"\r\nContent-Type: application/octet-stream\r\n\r\n`);
  const tail = new TextEncoder().encode(`\r\n--${BOUNDARY}--\r\n`);
  const body = new Uint8Array(head.length + file.length + tail.length);
  body.set(head, 0);
  body.set(file, head.length);
  body.set(tail, head.length + file.length);
  return body;
}

/** "A", "B", … "AA": how a spreadsheet names the column at this index. */
function columnLetter(index: number): string {
  let n = index + 1, out = "";
  while (n > 0) { out = String.fromCharCode(65 + ((n - 1) % 26)) + out; n = Math.floor((n - 1) / 26); }
  return out;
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
  const [uploaded, setUploaded] = useState<Uploaded | null>(null);
  const [sheet, setSheet] = useState<SheetInfo | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function upload(file: File) {
    setProblem(null);
    setBusy(true);
    try {
      const response = await apiFetch("/imports", {
        method: "POST",
        body: multipart(new Uint8Array(await file.arrayBuffer()), file.name),
        headers: { "Content-Type": `multipart/form-data; boundary=${BOUNDARY}` },
      });
      if (response.status === 403) return setRefused(true);
      const body = await response.json().catch(() => ({}));
      if (response.status !== 201) return setProblem(FILE_PROBLEMS[body.reason] ?? "That file couldn't be read.");
      if (body.status === "previewed") return setBatch(body.id);
      setUploaded(body);
      const usable = (body.sheets as SheetInfo[]).filter((s) => !s.problem);
      setSheet(body.sheets.length === 1 && usable.length === 1 ? usable[0] : null);
    } finally {
      setBusy(false);
    }
  }

  async function startAgain() {
    const id = uploaded?.id;
    setUploaded(null);
    setSheet(null);
    if (id) await apiFetch(`/imports/${id}/cancel`, { method: "POST", body: "{}" }).catch(() => undefined);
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
        <PreviewScreen id={batch} onDone={setDone} onRefused={() => setRefused(true)} onCancelled={() => { setBatch(null); setUploaded(null); setSheet(null); setDone("Import cancelled. Nothing was saved."); }} />
      ) : uploaded && sheet ? (
        <MappingStep
          batch={uploaded.id} fields={uploaded.fields} sheet={sheet} several={uploaded.sheets.length > 1}
          onPreview={setBatch} onRefused={() => setRefused(true)} onBack={() => (uploaded.sheets.length > 1 ? setSheet(null) : void startAgain())}
        />
      ) : uploaded ? (
        <SheetChoice sheets={uploaded.sheets} onChoose={setSheet} onBack={() => void startAgain()} />
      ) : (
        <section className={card}>
          <p className="text-sm text-stone-600">
            One row per Guest. Rows with the same Household name become one Household. Nothing is saved until you press Apply.
          </p>
          <a href="/api/imports/template.csv" download className={`${secondary} text-center`}>Download the template</a>
          <label className="flex flex-col gap-1 text-sm text-stone-600">
            Guest list (CSV or Excel file)
            <input type="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" disabled={busy} onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); }} className="w-full text-base text-stone-900" />
          </label>
          {busy && <p role="status" className="text-sm text-stone-500">Reading the file…</p>}
          {problem && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{problem}</p>}
        </section>
      )}
    </main>
  );
}

function SheetChoice({ sheets, onChoose, onBack }: { sheets: SheetInfo[]; onChoose: (s: SheetInfo) => void; onBack: () => void }) {
  return (
    <section aria-label="Choose a sheet" data-testid="sheet-choice" className={card}>
      <h2 className="text-lg font-semibold text-stone-900">Which sheet?</h2>
      <p className="text-sm text-stone-600">This workbook has {sheets.length} sheets. Pick the one with the guest list; you can import the others afterwards.</p>
      <ul className="flex flex-col gap-2">
        {sheets.map((s) => (
          <li key={s.name}>
            <button type="button" disabled={!!s.problem} onClick={() => onChoose(s)} className={`${secondary} flex w-full flex-col items-start gap-0.5 text-left disabled:opacity-60`}>
              <span className="text-base font-medium text-stone-900">{s.name || "(unnamed sheet)"}{s.hidden && <span className="ml-2 rounded-full bg-stone-200 px-2 py-0.5 text-xs font-normal text-stone-700">hidden</span>}</span>
              <span className="text-sm text-stone-600">
                {s.problem ? FILE_PROBLEMS[s.problem] ?? "This sheet can't be imported." : `${s.rows} ${s.rows === 1 ? "row" : "rows"}: ${s.headings.slice(0, 3).filter(Boolean).join(", ")}…`}
              </span>
            </button>
          </li>
        ))}
      </ul>
      <button type="button" onClick={onBack} className={secondary}>Choose another file</button>
    </section>
  );
}

function MappingStep({ batch, fields, sheet, several, onPreview, onRefused, onBack }: {
  batch: string; fields: FieldSpec[]; sheet: SheetInfo; several: boolean;
  onPreview: (id: string) => void; onRefused: () => void; onBack: () => void;
}) {
  // column index -> field key ("" = ignore), from the API's suggestion (the person's remembered one, else the headings' synonyms)
  const [choice, setChoice] = useState<Record<number, string>>(() =>
    Object.fromEntries(Object.entries(sheet.suggested).map(([key, index]) => [index, key])),
  );
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const missing = fields.filter((f) => f.required && !Object.values(choice).includes(f.key));

  function pick(column: number, key: string) {
    setChoice((was) => {
      const next = { ...was };
      for (const [c, k] of Object.entries(next)) if (key && k === key) delete next[Number(c)]; // a field has one column
      if (key) next[column] = key;
      else delete next[column];
      return next;
    });
  }

  async function submit() {
    setBusy(true);
    setProblem(null);
    try {
      const mapping = Object.fromEntries(Object.entries(choice).map(([column, key]) => [key, Number(column)]));
      const response = await apiFetch(`/imports/${batch}/mapping`, { method: "POST", body: JSON.stringify({ sheet: sheet.name, mapping }) });
      if (response.status === 403) return onRefused();
      const body = await response.json().catch(() => ({}));
      if (response.ok) return onPreview(batch);
      if (body.error === "invalid_file") return setProblem(FILE_PROBLEMS[body.reason] ?? "That sheet couldn't be read.");
      if (body.fields) {
        return setProblem(Object.entries(body.fields as Record<string, string>).map(([k, c]) => `${FIELD_LABELS[k] ?? k} ${MAPPING_PROBLEMS[c] ?? "is not valid"}`).join("; ") + ".");
      }
      setProblem("This upload has expired or was already used. Upload the file again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Match the columns" data-testid="mapping" className={card}>
      <h2 className="text-lg font-semibold text-stone-900">What is in each column?</h2>
      <p className="text-sm text-stone-600">
        {sheet.name ? `Sheet “${sheet.name}”, ` : ""}{sheet.rows} {sheet.rows === 1 ? "row" : "rows"}.{" "}
        {sheet.from_saved ? "These are the choices you made last time for a sheet with these headings. " : "We guessed from the headings. "}
        Columns set to Ignore are left out and never saved. Health or medical notes can't be imported: leave those columns on Ignore.
      </p>
      <ul className="flex flex-col gap-3">
        {sheet.headings.map((heading, index) => {
          const name = heading || `Column ${columnLetter(index)}`;
          const example = sheet.sample.map((r) => r[index]).find(Boolean);
          return (
            <li key={index} data-testid="column" className="flex flex-col gap-1">
              <label className="flex flex-col gap-1 text-sm text-stone-600">
                <span><strong className="text-base font-medium text-stone-900">{name}</strong>{example ? <span className="text-stone-500"> · e.g. {example}</span> : null}</span>
                <select aria-label={`Meaning of ${name}`} value={choice[index] ?? ""} onChange={(e) => pick(index, e.target.value)} className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900">
                  <option value="">Ignore this column</option>
                  {fields.map((f) => <option key={f.key} value={f.key}>{f.label}{f.required ? " (needed)" : ""}</option>)}
                </select>
              </label>
            </li>
          );
        })}
      </ul>
      {missing.length > 0 && <p role="status" className="text-sm text-amber-800">Still needed: {missing.map((f) => f.label).join(" and ")}.</p>}
      {problem && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{problem}</p>}
      <div className="flex gap-3">
        <button type="button" disabled={busy} onClick={onBack} className={`${secondary} flex-1`}>{several ? "Other sheet" : "Other file"}</button>
        <button type="button" disabled={busy || missing.length > 0} onClick={() => void submit()} className={`${primary} flex-1`}>Show the preview</button>
      </div>
    </section>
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
