import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { TOO_LARGE_TEXT, tooLarge } from "./uploads";
import { card, Link, primary, secondary } from "./householdUi";
import { NoPermission } from "./NoPermission";

// Import (Spec 2.3, #142, #144): upload a CSV or Excel file, choose the sheet when there are several,
// say which column means what, read the dry-run preview, then Apply or Cancel. Staff screen, English
// only, laid out for a 390 px phone. Needs Import Households; the API decides and this screen shows its
// answers. The file is sent once as bytes; the API parses it in memory and never stores it. Columns set
// to Ignore are dropped and never stored. A Household already in the app is an Update (old → new per field)
// or a Skip (#145); a preview the guest list has outgrown is refused by Apply and offered again; Past imports
// lists earlier batches. Every Household names its proposer and waits for Acceptance unless the sheet says Accepted
// and the uploader may accept for them; one that shares a Contact with a Proposed Household merges into it (#146).

type Counts = { create: number; update: number; skip: number; error: number };
type Summary = { households: Counts; guests: number; guest_actions?: { create: number; update: number; skip: number } };
type Problem = { row: number; field: string; code: string; allowed?: string[]; matches?: { id?: string; name: string }[]; households?: string[]; quota?: number; used?: number };
type PlannedGuest = {
  name: string; side: string; row: number; diet?: string | null; food_needs?: string[]; access_needs?: string[];
  birth_date?: string | null; stated_age?: number | null; age_group?: string | null;
};
type Diff = Record<string, [unknown, unknown]>;
type Changes = {
  household: Diff;
  contacts: { kind: string; value: string }[];
  guests: { action: "create" | "update"; name: string; row: number; changes: Diff }[];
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
  match?: { id: string; name: string };
  changes?: Changes;
  proposer?: { email: string; name: string | null } | null;
  status?: "proposed" | "accepted";
  accepts?: boolean;
  merge?: { name: string; proposers: string[]; several: boolean };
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
  file_too_large: TOO_LARGE_TEXT,
  unsupported_kind: "Only CSV and Excel (.xlsx) files can be imported.",
  not_a_sheet: "That file couldn't be read as a spreadsheet.",
  macro_enabled: "That workbook has macros (.xlsm). Save a copy as a plain Excel workbook (.xlsx) and upload that.",
  old_excel_format: "That is an old Excel file (.xls). Open it and save it as .xlsx or CSV, then upload that.",
  password_protected: "That file is password-protected or encrypted. Remove the password, save it again and upload that.",
  file_expands_too_much: "That file is far bigger than it looks once opened, so it was refused.",
  different_file: "That isn't the file you uploaded a moment ago. Start again and choose the file once more.",
};
const MAPPING_PROBLEMS: Record<string, string> = {
  not_mapped: "needs a column", column_used_twice: "is on a column already used", invalid_column: "isn't a column of this sheet",
  unknown_field: "isn't something that can be imported",
};
const FIELD_LABELS: Record<string, string> = {
  household_name: "Household name", guest_name: "Guest name", side: "Side", phone: "Phone", phone_2: "Phone 2", phone_3: "Phone 3",
  email: "Email", email_2: "Email 2", address: "Address", city: "City", postal_code: "Postal code", country: "Country",
  preferred_channel: "Preferred channel", preferred_language: "Preferred language", diet: "Diet", food_needs: "Food needs",
  access_needs: "Access needs", birth_date: "Birth date", age: "Age", guests: "Guests", proposer: "Proposer", status: "Status", contacts: "A phone, email or address",
};
/** One casing for a field everywhere: the API's labels are the template's headings ("phone"), these are sentence case. */
const fieldLabel = (f: { key: string; label: string }) => FIELD_LABELS[f.key] ?? f.label;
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
  same_name_exists: "A Household with this name already exists but shares no phone or email with this one. If it is the same family, this will be a duplicate: fix the Contacts in the app first.",
  minor_cannot_own_contact: "would make a Guest who owns a Contact a minor. Change who owns the Contact in the app first.",
  unknown_proposer: "isn't the staff email of anyone in the app",
  inactive_proposer: "is someone who is no longer active in the app",
  cannot_propose: "is someone who can't propose Households",
  cannot_accept_for_proposer: "is Accepted, but you can't accept for this proposer. Leave it blank to propose the Household to their Admin",
  accepted_for_another: "is Accepted, but an earlier row already accepts this Household for another proposer",
  proposal_not_yours: "Already proposed, and waiting for another Admin. Nothing is changed here: ask the proposer or their Admin to edit it.",
  ambiguous_guest: "is the name of more than one Guest already in the matching Household",
};
const CHOICE_CODES = new Set(["invalid_channel", "invalid_language", "invalid_diet", "invalid_food_needs", "invalid_access_needs", "invalid_status"]);
const CHANNEL_LABELS: Record<string, string> = {
  email: "Email", whatsapp: "WhatsApp", signal: "Signal", telegram: "Telegram", hand_delivery: "Hand delivery", post: "Post",
};
const LANGUAGE_LABELS: Record<string, string> = { en: "English", kn: "Kannada", ta: "Tamil", hi: "Hindi" };
const ACTION_LABELS: Record<string, string> = { create: "Create", update: "Update", skip: "Skip", error: "Error" };
const FILTERS = ["", "error", "create", "update", "skip"] as const;
const BOUNDARY = "----guestlist7e1c0b";

/** The multipart body as bytes (an Excel file isn't text), so the API wrapper can hash it as it does every write.
 * `fields` are plain text parts before the file (the mapping step sends the sheet and the mapping with it). */
function multipart(file: Uint8Array, name: string, fields: Record<string, string> = {}): Uint8Array<ArrayBuffer> {
  const safe = name.replace(/[^A-Za-z0-9._-]/g, "_");
  const text = Object.entries(fields).map(([key, value]) => `--${BOUNDARY}\r\nContent-Disposition: form-data; name="${key}"\r\n\r\n${value}\r\n`).join("");
  const head = new TextEncoder().encode(`${text}--${BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="${safe}"\r\nContent-Type: application/octet-stream\r\n\r\n`);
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
  if (e.code === "ambiguous_match") return `Row ${e.row}: matches more than one Household already in the app (${(e.matches ?? []).map((m) => m.name).join("; ")}). Nothing is guessed: fix one of them in the app first.`;
  if (e.code === "already_proposed") return `Row ${e.row}: this proposer already proposed a Household with the same phone or email (${(e.matches ?? []).map((m) => m.name).join("; ")}). Use that name, or correct the Contact.`;
  if (e.code === "over_quota") return `Row ${e.row}: this would take the proposer over their Invitation Quota${e.quota === undefined ? "" : ` (${e.used} of ${e.quota} Households used, counting the rows above)`}. The Super Admin can raise it.`;
  if (e.code === "shared_with_accepted") return `Row ${e.row}: ${FIELD_LABELS[e.field] ?? e.field} is also used by ${(e.households ?? []).join("; ")}, already accepted. This will be a separate Household.`;
  if (e.code === "same_name_exists" || e.code === "proposal_not_yours") return CODE_LABELS[e.code];
  const field = FIELD_LABELS[e.field] ?? e.field;
  const what = CHOICE_CODES.has(e.code) && e.allowed?.length ? `isn't one of: ${e.allowed.map(words).join(", ")}` : (CODE_LABELS[e.code] ?? "is not valid");
  return `Row ${e.row}: ${field} ${what}`;
}

/** Who the Household counts against, and what Apply does with it: wait for Acceptance, or accept it now. */
function proposal(h: PlannedHousehold): string | null {
  if (!h.proposer?.name || h.action === "error" || h.action === "skip") return null;
  if (h.merge) return `Proposed by ${h.proposer.name}`;
  if (h.action === "create") return h.accepts ? `Accepted for ${h.proposer.name}` : `Proposed by ${h.proposer.name}: waits for Acceptance`;
  return h.accepts ? `Accepts the proposal of ${h.proposer.name}` : null;
}

function guestLine(g: PlannedGuest): string {
  return [g.name, g.age_group, g.diet ? words(g.diet) : null, ...(g.food_needs ?? []).map(words), ...(g.access_needs ?? []).map(words)].filter(Boolean).join(" · ");
}

const CHANGE_LABELS: Record<string, string> = { ...FIELD_LABELS, default_side: "Side", food_needs: "Food needs", access_needs: "Access needs", stated_age: "Age" };

/** A changed value as a person reads it: lists joined, snake_case as words, nothing as "(blank)". */
function shown(field: string, value: unknown): string {
  if (value === null || value === undefined || (Array.isArray(value) && value.length === 0)) return "(blank)";
  if (Array.isArray(value)) return value.map((v) => words(String(v))).join(", ");
  if (field === "preferred_channel") return CHANNEL_LABELS[String(value)] ?? words(String(value));
  if (field === "preferred_language") return LANGUAGE_LABELS[String(value)] ?? String(value);
  return words(String(value));
}

function DiffList({ diff }: { diff: Diff }) {
  return (
    <>
      {Object.entries(diff).map(([field, [was, now]]) => (
        <li key={field}>
          {CHANGE_LABELS[field] ?? words(field)}: <span className="text-stone-500">{shown(field, was)}</span> → <strong className="font-medium text-stone-900">{shown(field, now)}</strong>
        </li>
      ))}
    </>
  );
}

function UpdateDiff({ changes }: { changes: Changes }) {
  return (
    <ul data-testid="diff" className="flex flex-col gap-1 text-sm text-stone-700">
      <DiffList diff={changes.household} />
      {changes.contacts.map((c, n) => <li key={`c${n}`}>New {c.kind === "postal" ? "address" : c.kind}: <strong className="font-medium text-stone-900">{c.value}</strong></li>)}
      {changes.guests.map((g, n) =>
        g.action === "create" ? (
          <li key={`g${n}`}>New Guest: <strong className="font-medium text-stone-900">{g.name}</strong> <span className="text-stone-500">(row {g.row})</span></li>
        ) : (
          <li key={`g${n}`}>
            <span className="font-medium text-stone-900">{g.name}</span>
            <ul className="ml-3 flex flex-col gap-0.5"><DiffList diff={g.changes} /></ul>
          </li>
        ),
      )}
    </ul>
  );
}

export function Imports() {
  const [refused, setRefused] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [batch, setBatch] = useState<string | null>(null);
  const [uploaded, setUploaded] = useState<Uploaded | null>(null);
  const [file, setFile] = useState<File | null>(null); // kept in the browser: the mapping step sends it again (the API stores no cells)
  const [sheet, setSheet] = useState<SheetInfo | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [past, setPast] = useState(false);

  async function upload(file: File) {
    setProblem(null);
    if (tooLarge(file)) return setProblem(TOO_LARGE_TEXT); // before anything is sent (ADR-033)
    setBusy(true);
    try {
      const response = await apiFetch("/imports", {
        method: "POST",
        body: multipart(new Uint8Array(await file.arrayBuffer()), file.name),
        headers: { "Content-Type": `multipart/form-data; boundary=${BOUNDARY}` },
      });
      if (response.status === 403) return setRefused(true);
      const body = await response.json().catch(() => ({}));
      if (response.status === 413) return setProblem(TOO_LARGE_TEXT);
      if (response.status !== 201) return setProblem(FILE_PROBLEMS[body.reason] ?? "That file couldn't be read.");
      if (body.status === "previewed") return setBatch(body.id);
      setUploaded(body);
      setFile(file);
      const usable = (body.sheets as SheetInfo[]).filter((s) => !s.problem);
      setSheet(body.sheets.length === 1 && usable.length === 1 ? usable[0] : null);
    } finally {
      setBusy(false);
    }
  }

  async function startAgain() {
    const id = uploaded?.id;
    setUploaded(null);
    setFile(null);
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
      ) : past ? (
        <PastImports onBack={() => setPast(false)} onRefused={() => setRefused(true)} />
      ) : done ? (
        <section className={card}>
          <p role="status" className="text-base text-stone-800">{done}</p>
          <Link to="/households" className={`${primary} text-center`}>See the Households</Link>
          <button type="button" onClick={() => setPast(true)} className={secondary}>Past imports</button>
        </section>
      ) : batch ? (
        <PreviewScreen id={batch} onDone={setDone} onRefused={() => setRefused(true)} onCancelled={() => { setBatch(null); setUploaded(null); setSheet(null); setDone("Import cancelled. Nothing was saved."); }} />
      ) : uploaded && sheet && file ? (
        <MappingStep
          batch={uploaded.id} file={file} fields={uploaded.fields} sheet={sheet} several={uploaded.sheets.length > 1}
          onPreview={setBatch} onRefused={() => setRefused(true)} onBack={() => (uploaded.sheets.length > 1 ? setSheet(null) : void startAgain())}
        />
      ) : uploaded ? (
        <SheetChoice sheets={uploaded.sheets} onChoose={setSheet} onBack={() => void startAgain()} />
      ) : (
        <section className={card}>
          <p className="text-sm text-stone-600">
            One row per Guest. Rows with the same Household name become one Household. Each Household names its proposer by staff email, and waits for Acceptance unless its status is Accepted. Nothing is saved until you press Apply.
          </p>
          <p className="text-sm text-stone-600">Uploading an updated sheet again changes the Households already in the app; it never makes copies and never deletes anyone.</p>
          <a href="/api/imports/template.csv" download className={`${secondary} text-center`}>Download the template</a>
          <button type="button" onClick={() => setPast(true)} className={secondary}>Past imports</button>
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

function MappingStep({ batch, file, fields, sheet, several, onPreview, onRefused, onBack }: {
  batch: string; file: File; fields: FieldSpec[]; sheet: SheetInfo; several: boolean;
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
      const response = await apiFetch(`/imports/${batch}/mapping`, {
        method: "POST",
        body: multipart(new Uint8Array(await file.arrayBuffer()), file.name, { sheet: sheet.name, mapping: JSON.stringify(mapping) }),
        headers: { "Content-Type": `multipart/form-data; boundary=${BOUNDARY}` },
      });
      if (response.status === 403) return onRefused();
      if (response.status === 413) return setProblem(TOO_LARGE_TEXT);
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
                  {fields.map((f) => <option key={f.key} value={f.key}>{fieldLabel(f)}{f.required ? " (needed)" : ""}</option>)}
                </select>
              </label>
            </li>
          );
        })}
      </ul>
      {missing.length > 0 && <p role="status" className="text-sm text-amber-800">Still needed: {missing.map(fieldLabel).join(", ").replace(/, ([^,]*)$/, " and $1")}.</p>}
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
  const [stale, setStale] = useState(false);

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
      if (response.ok) return onDone(applied(body));
      if (body.error === "stale_preview") {
        setStale(true);
        return setProblem("The guest list changed after this preview was made, so nothing was saved. Preview the sheet again to see what would happen now.");
      }
      setProblem(body.error === "apply_failed" ? "Nothing was saved because a Household couldn't be added. Upload the file again." : "This preview has expired or was already used. Upload the file again.");
    } finally {
      setBusy(false);
    }
  }

  async function again() {
    setBusy(true);
    try {
      const response = await apiFetch(`/imports/${id}/mapping`, { method: "POST", body: JSON.stringify({ repeat: true }) });
      if (response.status === 403) return onRefused();
      if (response.ok) {
        setStale(false);
        setProblem(null);
        setPage(1);
        await load();
        return;
      }
      setProblem("This upload has expired or was already used. Upload the file again.");
    } finally {
      setBusy(false);
    }
  }

  if (!preview) return problem ? <p role="alert" className="text-base text-stone-800">{problem}</p> : <p className="text-base text-stone-500">Reading the preview…</p>;
  const { households: counts, guests } = preview.summary;
  const writes = counts.create + counts.update;
  // The "Guests: N new, …" line below covers re-uploads; a sheet of only new Households shows its Guest count inline.
  const guestBreakdown = Boolean(preview.summary.guest_actions) && counts.update + counts.skip > 0;
  const pages = Math.max(1, Math.ceil(preview.total / preview.page_size));
  return (
    <>
      <section aria-label="Summary" className={card}>
        <h2 className="text-lg font-semibold text-stone-900">Preview</h2>
        <p data-testid="summary" className="text-base text-stone-800">
          {counts.create} to create{!guestBreakdown && <> ({guests} {guests === 1 ? "Guest" : "Guests"})</>}{counts.update > 0 && <> · {counts.update} to update</>}{counts.skip > 0 && <> · {counts.skip} unchanged</>}
          {counts.error > 0 && <> · <strong>{counts.error} with errors</strong>, left out</>}
        </p>
        {preview.summary.guest_actions && guestBreakdown && (
          <p className="text-sm text-stone-600">
            Guests: {preview.summary.guest_actions.create} new, {preview.summary.guest_actions.update} changed, {preview.summary.guest_actions.skip} unchanged.
          </p>
        )}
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
              <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${h.action === "error" ? "bg-red-100 text-red-800" : h.action === "skip" ? "bg-stone-200 text-stone-700" : h.action === "update" ? "bg-sky-100 text-sky-800" : "bg-emerald-100 text-emerald-800"}`}>{ACTION_LABELS[h.action]}</span>
            </div>
            {h.errors.length > 0 && (
              <ul className="flex flex-col gap-1 text-sm text-red-800">
                {h.errors.map((e, n) => <li key={n}>{describe(e)}</li>)}
              </ul>
            )}
            {proposal(h) && <p data-testid="proposer" className="text-sm font-medium text-stone-700">{proposal(h)}</p>}
            {h.merge && (
              <p data-testid="merge" className="text-sm text-stone-700">
                Same phone or email as <strong className="font-medium text-stone-900">{h.merge.name}</strong>, proposed by {h.merge.proposers.join(" and ")}. The two are merged into one Household{h.accepts ? " and accepted" : ""}; a Guest or Contact already there isn't added twice.
                {h.merge.several && " Several Proposed Households match: this joins the oldest."}
              </p>
            )}
            {h.action === "update" && h.changes && <UpdateDiff changes={h.changes} />}
            {h.action === "skip" && !(h.warnings ?? []).some((w) => w.code === "proposal_not_yours") && <p className="text-sm text-stone-600">Already in the app exactly like this: nothing to change.</p>}
            {(h.action === "create" || h.action === "skip") && (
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
        {stale ? (
          <button type="button" disabled={busy} onClick={() => void again()} className={`${primary} flex-1`}>Preview again</button>
        ) : (
          <button type="button" disabled={busy || writes === 0} onClick={() => void finish("apply")} className={`${primary} flex-1`}>Apply</button>
        )}
      </div>
    </>
  );
}

function applied(body: { households_created: number; households_proposed?: number; households_updated?: number; guests_created: number; guests_updated?: number }): string {
  const parts = [`${body.households_created} Households and ${body.guests_created} Guests were added`];
  if (body.households_proposed) parts.push(`${body.households_proposed} of them ${body.households_proposed === 1 ? "waits" : "wait"} for Acceptance`);
  if (body.households_updated) parts.push(`${body.households_updated} Households were updated`);
  if (body.guests_updated) parts.push(`${body.guests_updated} Guests were changed`);
  return `Done. ${parts.join(". ")}.`;
}

type Past = {
  id: string; status: string; file_name: string | null; file_kind: string; uploaded_by: { id: string; name: string };
  created_at: string; applied_at: string | null; summary: Summary & { applied?: Record<string, number> };
};
const STATUS_LABELS: Record<string, string> = { uploaded: "Not previewed", previewed: "Waiting", applied: "Applied", cancelled: "Cancelled", expired: "Expired" };

function countsLine(b: Past): string {
  const a = b.summary.applied;
  if (b.status === "applied" && a) return `${a.households_created} created · ${a.households_updated} updated · ${a.guests_created + a.guests_updated} Guests written`;
  const h = b.summary.households;
  if (!h) return "No preview was made";
  return `${h.create} to create · ${h.update} to update · ${h.skip} unchanged · ${h.error} with errors`;
}

function PastImports({ onBack, onRefused }: { onBack: () => void; onRefused: () => void }) {
  const [list, setList] = useState<Past[] | null>(null);
  const [problem, setProblem] = useState(false);
  useEffect(() => {
    let live = true;
    apiFetch("/imports")
      .then(async (response) => {
        if (response.status === 403) return onRefused();
        if (!response.ok) return live && setProblem(true);
        const body = await response.json();
        if (live) setList(body.imports);
      })
      .catch(() => live && setProblem(true));
    return () => { live = false; };
  }, [onRefused]);
  return (
    <section aria-label="Past imports" data-testid="past-imports" className={card}>
      <h2 className="text-lg font-semibold text-stone-900">Past imports</h2>
      {problem ? <p role="alert" className="text-sm text-red-800">The list couldn't be loaded. Try again in a moment.</p>
        : !list ? <p className="text-sm text-stone-500">Loading…</p>
        : list.length === 0 ? <p className="text-sm text-stone-600">Nothing has been imported yet.</p>
        : (
          <ul className="flex flex-col gap-3">
            {list.map((b) => (
              <li key={b.id} data-testid="past-import" className="flex flex-col gap-0.5 border-t border-stone-200 pt-3 first:border-t-0 first:pt-0">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="break-all text-base font-medium text-stone-900">{b.file_name ?? "(no file name)"}</span>
                  <span className="shrink-0 rounded-full bg-stone-200 px-2 py-0.5 text-xs font-medium text-stone-700">{STATUS_LABELS[b.status] ?? b.status}</span>
                </div>
                <span className="text-sm text-stone-600">{b.uploaded_by.name} · {new Date(b.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" })}</span>
                <span className="text-sm text-stone-600">{countsLine(b)}</span>
              </li>
            ))}
          </ul>
        )}
      <button type="button" onClick={onBack} className={secondary}>Back</button>
    </section>
  );
}
