import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import "./guest/fonts";
import { NoPermission } from "./NoPermission";

// The translation edit screen (Spec 4.2, #167): a staff screen, English only, at /translations.
// Anyone with Edit Translations sees every Guest-facing string in English, Kannada, Tamil and Hindi
// and corrects any of them; the Super Admin also chooses which Roles hold it by default.

const LANGS = ["kn", "ta", "hi"] as const;
type Lang = (typeof LANGS)[number];
const LANG_NAMES: Record<Lang, string> = { kn: "Kannada", ta: "Tamil", hi: "Hindi" };
const LANG_LABELS: Record<Lang, string> = { kn: "Kannada (ಕನ್ನಡ)", ta: "Tamil (தமிழ்)", hi: "Hindi (हिन्दी)" };

const STATE_LABELS: Record<string, string> = {
  machine: "Machine translated",
  corrected: "Corrected",
  missing: "Not yet translated",
  english_changed: "English changed since correction",
  pending: "Waiting to translate",
  failed: "Translation failed",
};
const STATE_STYLES: Record<string, string> = {
  machine: "bg-stone-100 text-stone-700",
  corrected: "bg-emerald-50 text-emerald-800",
  missing: "bg-amber-50 text-amber-800",
  english_changed: "bg-amber-100 text-amber-900",
  pending: "bg-sky-50 text-sky-800",
  failed: "bg-rose-50 text-rose-800",
};

type LangView = { text: string | null; state: string; machine_text: string | null; corrected_by: string | null; corrected_at: string | null; hash: string };
type Str = { key: string; english: string; note: string; legal: boolean; origin: string; owner_id?: string | null; placeholders: string[]; languages: Record<Lang, LangView> };
type Listing = { strings: Str[]; total: number; page: number; per_page: number; can_edit_legal: boolean };
type Change = { language: Lang; action: string; old: string | null; new: string | null; by: string; at: string };

// Where a string comes from: the Catalogue (fixed Guest page text) or text staff write (#170).
const ORIGINS = [
  ["catalogue", "Guest page text"],
  ["ceremony", "Ceremony names"],
  ["invitation_message", "Invitation Message"],
] as const;
const ORIGIN_TAGS: Record<string, string> = { ceremony: "Ceremony name", invitation_message: "Invitation Message" };

function initialOrigin(): string {
  const value = new URLSearchParams(window.location.search).get("origin") ?? "";
  return ORIGINS.some(([v]) => v === value) ? value : "";
}

const ROLE_OPTIONS = [
  ["admin", "Admin"],
  ["inviter", "Inviter"],
  ["coordinator", "Coordinator"],
] as const;

function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

function Badge({ state }: { state: string }) {
  return <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${STATE_STYLES[state] ?? ""}`}>{STATE_LABELS[state] ?? state}</span>;
}

export function Translations() {
  const [listing, setListing] = useState<Listing | null>(null);
  const [denied, setDenied] = useState(false);
  const [language, setLanguage] = useState("");
  const [state, setState] = useState("");
  const [q, setQ] = useState(() => new URLSearchParams(window.location.search).get("q") ?? "");
  const [origin, setOrigin] = useState(initialOrigin);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const params = new URLSearchParams();
    if (language) params.set("language", language);
    if (state) params.set("state", state);
    if (q.trim()) params.set("q", q.trim());
    if (origin) params.set("origin", origin);
    params.set("per_page", "200");
    (async () => {
      const response = await apiFetch(`/staff/translations?${params}`);
      if (!live) return;
      if (response.status === 403) setDenied(true);
      else if (response.ok) setListing(await response.json());
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [language, state, q, origin]);

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  const current = listing?.strings.find((s) => s.key === open);

  return (
    <main className="guest-text mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-5 py-8">
      <header>
        <p className="text-xs font-medium uppercase tracking-widest text-rose-700">Guests' languages</p>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Translations</h1>
        <p className="mt-1 text-sm text-stone-600">
          What Guests read in Kannada, Tamil and Hindi. Fix any wording that sounds wrong: your correction is used from then on.
        </p>
      </header>

      {current ? (
        <Detail item={current} canEditLegal={listing?.can_edit_legal ?? false} onBack={() => setOpen(null)} onChanged={(next) => setListing((l) => l && { ...l, strings: l.strings.map((s) => (s.key === next.key ? next : s)) })} />
      ) : (
        <>
          <section aria-label="Filters" className="grid grid-cols-2 gap-3">
            <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
              Language
              <select value={language} onChange={(e) => setLanguage(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-base">
                <option value="">All</option>
                {LANGS.map((l) => <option key={l} value={l}>{LANG_NAMES[l]}</option>)}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
              State
              <select value={state} onChange={(e) => setState(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-base">
                <option value="">All states</option>
                {Object.entries(STATE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label className="col-span-2 flex flex-col gap-1 text-sm font-medium text-stone-700">
              Show
              <select value={origin} onChange={(e) => setOrigin(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-base">
                <option value="">All text</option>
                {ORIGINS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label className="col-span-2 flex flex-col gap-1 text-sm font-medium text-stone-700">
              Search
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="English or translated words" className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-base" />
            </label>
          </section>

          <p className="text-sm text-stone-500" aria-live="polite">{listing ? `${listing.total} ${listing.total === 1 ? "string" : "strings"}` : "Loading…"}</p>
          <ul className="flex flex-col gap-3">
            {(listing?.strings ?? []).map((s) => (
              <li key={s.key}>
                <button type="button" onClick={() => setOpen(s.key)} className="w-full rounded-xl border border-stone-200 bg-white px-4 py-3 text-left shadow-sm">
                  <span className="block text-xs text-stone-500">{s.note}</span>
                  <span className="mt-1 block text-base font-medium text-stone-900">{s.english}</span>
                  {ORIGIN_TAGS[s.origin] && <span className="mr-1 mt-1 inline-block rounded-full bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-800">{ORIGIN_TAGS[s.origin]}</span>}
                  {s.legal && <span className="mt-1 inline-block rounded-full bg-violet-50 px-2 py-0.5 text-xs font-medium text-violet-800">Legal wording</span>}
                  <span className="mt-2 flex flex-col gap-1">
                    {LANGS.filter((l) => !language || l === language).map((l) => (
                      <span key={l} className="flex items-start justify-between gap-2 text-sm">
                        <span className="min-w-0 text-stone-700">
                          <span className="font-medium text-stone-500">{LANG_NAMES[l]}: </span>
                          {s.languages[l].text ?? <span className="italic text-stone-400">English shown</span>}
                        </span>
                        <Badge state={s.languages[l].state} />
                      </span>
                    ))}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <DefaultRoles />
        </>
      )}
    </main>
  );
}

function Detail({ item, canEditLegal, onBack, onChanged }: { item: Str; canEditLegal: boolean; onBack: () => void; onChanged: (s: Str) => void }) {
  const [drafts, setDrafts] = useState<Record<Lang, string>>(() => ({
    kn: item.languages.kn.text ?? "",
    ta: item.languages.ta.text ?? "",
    hi: item.languages.hi.text ?? "",
  }));
  const [message, setMessage] = useState<{ lang: Lang; text: string; error: boolean } | null>(null);
  const [changes, setChanges] = useState<Change[] | null>(null);
  const readOnly = item.legal && !canEditLegal;

  async function loadHistory() {
    const response = await apiFetch(`/staff/translations/${item.key}/history`);
    if (response.ok) setChanges((await response.json()).changes);
  }

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/staff/translations/${item.key}/history`);
      if (live && response.ok) setChanges((await response.json()).changes);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [item.key]);

  async function act(lang: Lang, path: string, init: { method: string; body?: string }, done: string) {
    const response = await apiFetch(`/staff/translations/${item.key}/${lang}${path}`, init);
    const body = await response.json().catch(() => ({}));
    if (response.ok) {
      onChanged(body as Str);
      setDrafts((d) => ({ ...d, [lang]: (body as Str).languages?.[lang]?.text ?? d[lang] }));
      setMessage({ lang, text: done, error: false });
      await loadHistory();
      return;
    }
    let text = "Something went wrong. Nothing was changed; try again.";
    if (body.error === "placeholders_mismatch") text = `Not saved: keep every placeholder exactly as in the English: ${(body.expected as string[]).map((p) => `{${p}}`).join(", ")}.`;
    else if (body.error === "empty") text = "Not saved: type the wording first.";
    else if (response.status === 403) text = "You can't change this wording. Ask the Super Admin.";
    else if (body.error === "not_pending") text = "This one is already translated.";
    setMessage({ lang, text, error: true });
  }

  return (
    <section aria-label="Translation" className="flex flex-col gap-4">
      <button type="button" onClick={onBack} className="self-start text-sm font-medium text-rose-700">← All strings</button>
      <div className="rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
        <p className="text-xs text-stone-500">{item.note}</p>
        <p className="mt-2 text-xs font-medium uppercase tracking-wide text-stone-500">English</p>
        <p className="text-base text-stone-900">{item.english}</p>
        {item.placeholders.length > 0 && (
          <div className="mt-2 text-sm text-stone-700">
            <p>Keep these exactly as they are:</p>
            <p className="flex flex-wrap gap-1">{item.placeholders.map((p) => <code key={p} className="rounded bg-stone-100 px-1.5 py-0.5">{`{${p}}`}</code>)}</p>
            <p className="text-xs text-stone-500">They are filled in with names and dates for each Guest.</p>
          </div>
        )}
        {readOnly && <p className="mt-2 rounded-lg bg-violet-50 px-3 py-2 text-sm text-violet-900">Privacy Notice and consent wording: only people with Edit Legal Translations can change it.</p>}
      </div>

      {LANGS.map((lang) => {
        const view = item.languages[lang];
        const corrected = view.state === "corrected" || view.state === "english_changed";
        return (
          <div key={lang} className="flex flex-col gap-2 rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <label htmlFor={`t-${lang}`} className="text-sm font-semibold text-stone-800">{LANG_LABELS[lang]}</label>
              <Badge state={view.state} />
            </div>
            <textarea id={`t-${lang}`} lang={lang} rows={3} disabled={readOnly} value={drafts[lang]} placeholder="Not translated yet: Guests see the English" onChange={(e) => setDrafts((d) => ({ ...d, [lang]: e.target.value }))} className="guest-text rounded-lg border border-stone-300 px-3 py-2 text-base disabled:bg-stone-50" />
            {view.state === "english_changed" && <p className="text-sm text-amber-900">The English changed after this was corrected. Check it still fits, then save it again.</p>}
            {corrected && view.corrected_by && <p className="text-xs text-stone-500">Corrected by {view.corrected_by}{view.corrected_at ? `, ${when(view.corrected_at)}` : ""}</p>}
            {message?.lang === lang && <p role={message.error ? "alert" : "status"} className={`text-sm ${message.error ? "text-rose-800" : "text-emerald-800"}`}>{message.text}</p>}
            {!readOnly && (
              <div className="flex flex-wrap gap-2">
                <button type="button" aria-label={`Save ${LANG_NAMES[lang]}`} onClick={() => act(lang, "", { method: "PUT", body: JSON.stringify({ text: drafts[lang] }) }, "Saved. Guests now see this wording.")} className="rounded-lg bg-stone-900 px-4 py-2 text-sm font-semibold text-white">Save</button>
                {corrected && <button type="button" aria-label={`Put back the machine translation (${LANG_NAMES[lang]})`} onClick={() => act(lang, "/revert", { method: "POST" }, "Put back the machine translation.")} className="rounded-lg border border-stone-300 px-4 py-2 text-sm">Put back machine translation</button>}
                {(view.state === "pending" || view.state === "failed") && <button type="button" aria-label={`Translate again (${LANG_NAMES[lang]})`} onClick={() => act(lang, "/retry", { method: "POST" }, "Translated again.")} className="rounded-lg border border-stone-300 px-4 py-2 text-sm">Translate again</button>}
              </div>
            )}
          </div>
        );
      })}

      <section aria-labelledby="t-history" className="flex flex-col gap-2">
        <h2 id="t-history" className="text-lg font-semibold text-stone-900">Earlier wordings</h2>
        {changes && changes.length === 0 && <p className="text-sm text-stone-500">No corrections yet.</p>}
        <ul className="flex flex-col gap-2">
          {(changes ?? []).map((c, i) => (
            <li key={i} className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-sm shadow-sm">
              <p className="font-medium text-stone-800">{c.by} {c.action === "reverted" ? "put back the machine translation for" : "corrected"} {LANG_NAMES[c.language]}</p>
              <p className="text-xs text-stone-500">{when(c.at)}</p>
              <p className="mt-1 text-stone-500 line-through">{c.old ?? "(English)"}</p>
              <p className="text-stone-900">{c.new ?? "(English)"}</p>
            </li>
          ))}
        </ul>
      </section>
    </section>
  );
}

/** Super Admin only (the API answers 403 to anyone else, and then this shows nothing). */
function DefaultRoles() {
  const [roles, setRoles] = useState<string[] | null>(null);
  const [saved, setSaved] = useState("");

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch("/staff/translation-rules");
      if (live && response.ok) setRoles((await response.json()).default_roles);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  if (roles === null) return null;

  async function save() {
    const response = await apiFetch("/staff/translation-rules", { method: "PUT", body: JSON.stringify({ default_roles: roles }) });
    setSaved(response.ok ? "Saved. It applies on everyone's next tap." : "Couldn't save. Try again.");
  }

  return (
    <fieldset aria-label="Roles that hold Edit Translations by default" className="flex flex-col gap-2 rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
      <legend className="px-1 text-sm font-semibold text-stone-800">Who holds Edit Translations by default</legend>
      <p className="text-xs text-stone-500">Untick a Role to take it from everyone in it; then grant it on People to anyone who should keep it.</p>
      {ROLE_OPTIONS.map(([value, label]) => (
        <label key={value} className="flex items-center gap-2 text-base">
          <input type="checkbox" checked={roles.includes(value)} onChange={(e) => setRoles((r) => (e.target.checked ? [...(r ?? []), value] : (r ?? []).filter((x) => x !== value)).sort())} />
          {label}
        </label>
      ))}
      <button type="button" onClick={save} className="self-start rounded-lg bg-stone-900 px-4 py-2 text-sm font-semibold text-white">Save</button>
      {saved && <p role="status" className="text-sm text-stone-700">{saved}</p>}
    </fieldset>
  );
}
