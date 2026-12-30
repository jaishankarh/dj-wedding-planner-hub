import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { QuotaSettings } from "./Quotas";
import { navigate } from "./router";

// Settings (Super Admin only): the planning rules every later feature reads, and the Privacy Notice details. The API validates and
// records every change in the settings history; this screen only shows and asks.

type Bands = { child_from: number; teen_from: number; adult_from: number };
export type AllSettings = {
  size_cap: number;
  bands?: Bands;
  default_quotas?: Record<string, number>;
  worst_case?: { quotas: number; size_cap: number; guests: number };
  families_names?: string | null;
};
type Change = { setting: string; setting_label: string; person: { id: string; name: string } | null; old: number | string | null; new: number | string | null; by: string; at: string };

const PROBLEMS: Record<string, string> = {
  size_cap_out_of_range: "The Size Cap must be between 1 and 50.",
  no_infant_band: "Child must start at 1 or above, so there is an Infant band.",
  adult_from_out_of_range: "Adult must start at 25 or below.",
  bands_out_of_order: "Each band must start after the one before: Child, then Teen, then Adult.",
  invalid_request: "Type whole numbers only.",
  families_names_too_long: "The families' names must be 120 characters or fewer.",
  quota_out_of_range: "A Quota must be a whole number from 0 to 1000.",
  not_a_proposing_role: "Only the Super Admin, Admins and Inviters have a Quota.",
};

/** Plain-English bands: who falls where. */
function bandRanges(b: Bands) {
  return [
    { key: "infant", label: "Infant", text: `under ${b.child_from}` },
    { key: "child", label: "Child", text: `${b.child_from} to ${b.teen_from - 1}` },
    { key: "teen", label: "Teen", text: `${b.teen_from} to ${b.adult_from - 1}` },
    { key: "adult", label: "Adult", text: `${b.adult_from} and over` },
  ];
}

const input = "w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900";
const card = "flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm";
const primary = "rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60";

function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
}
const ACCOUNT_NAMES: Record<string, string> = { wedding_domain: "Wedding domain", gmail: "Gmail account" };
const shown = (v: number | string | null) => (v === null ? "none" : typeof v === "string" ? (ACCOUNT_NAMES[v] ?? v) : String(v));

export function Settings() {
  const [settings, setSettings] = useState<AllSettings | null>(null);
  const [changes, setChanges] = useState<Change[] | null>(null);
  const [denied, setDenied] = useState(false);
  const [cap, setCap] = useState("");
  const [families, setFamilies] = useState("");
  const [edges, setEdges] = useState({ child_from: "", teen_from: "", adult_from: "" });
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);

  const apply = useCallback(async (s: Response, h: Response) => {
    if (s.status === 403 || h.status === 403) return setDenied(true);
    if (s.ok) {
      const body: AllSettings = await s.json();
      setSettings(body);
      setCap(String(body.size_cap));
      setFamilies(body.families_names ?? "");
      if (body.bands) setEdges({ child_from: String(body.bands.child_from), teen_from: String(body.bands.teen_from), adult_from: String(body.bands.adult_from) });
    }
    if (h.ok) setChanges((await h.json()).changes);
  }, []);
  const load = useCallback(async () => apply(...(await Promise.all([apiFetch("/settings"), apiFetch("/settings/history")]))), [apply]);

  useEffect(() => {
    let live = true;
    Promise.all([apiFetch("/settings"), apiFetch("/settings/history")])
      .then(([s, h]) => (live ? apply(s, h) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [apply]);

  async function save(body: object) {
    const response = await apiFetch("/settings", { method: "PUT", body: JSON.stringify(body) });
    if (response.ok) {
      setMessage({ kind: "status", text: "Saved." });
      await load();
    } else {
      const code = (await response.json().catch(() => ({}))).error as string | undefined;
      setMessage({ kind: "alert", text: (code && PROBLEMS[code]) || "That didn't work. Try again." });
    }
  }

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  const lowering = settings !== null && cap !== "" && Number(cap) < settings.size_cap;
  const typed = { child_from: Number(edges.child_from), teen_from: Number(edges.teen_from), adult_from: Number(edges.adult_from) };
  const previewable = Object.values(edges).every((v) => /^\d+$/.test(v)) && typed.child_from < typed.teen_from && typed.teen_from < typed.adult_from;

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }} className="text-sm text-rose-700">← Home</a>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Settings</h1>
        <p className="mt-1 text-base text-stone-600">The planning rules and Privacy Notice details. Only you can change them; every change is kept in the history below.</p>
      </header>

      {message && <p role={message.kind} className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-800">{message.text}</p>}

      <a href="/settings/email" onClick={(e) => { e.preventDefault(); navigate("/settings/email"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
        Email: the Sending Account
      </a>

      <a href="/settings/headcounts" onClick={(e) => { e.preventDefault(); navigate("/settings/headcounts"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
        Headcounts: the rates behind Expected
      </a>

      <section aria-labelledby="notice-heading" className="flex flex-col gap-3">
        <h2 id="notice-heading" className="text-lg font-semibold text-stone-900">Privacy Notice details</h2>
        <form onSubmit={(e) => { e.preventDefault(); void save({ families_names: families }); }} className={card}>
          {settings && !settings.families_names && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">Privacy Notice not ready: name the families</p>}
          <label className="flex flex-col gap-1 text-sm text-stone-600">Families' names
            <input type="text" maxLength={120} autoComplete="off" disabled={!settings} value={families} onChange={(e) => setFamilies(e.target.value)} className={input} />
          </label>
          <p className="text-sm text-stone-500">How the Privacy Notice names the families, for example "the Sharma and Iyer families". It reads "on behalf of …", shown as typed in every language. While empty it says "the families of the bride and the groom". Changing it asks nobody to agree again.</p>
          <button type="submit" disabled={!settings} className={primary}>Save families' names</button>
        </form>
      </section>

      <section aria-labelledby="cap-heading" className="flex flex-col gap-3">
        <h2 id="cap-heading" className="text-lg font-semibold text-stone-900">Household Size</h2>
        <form onSubmit={(e) => { e.preventDefault(); void save({ size_cap: Number(cap) }); }} className={card}>
          <label className="flex flex-col gap-1 text-sm text-stone-600">Household Size Cap
            <input type="number" inputMode="numeric" required disabled={!settings} value={cap} onChange={(e) => setCap(e.target.value)} className={input} />
          </label>
          <p className="text-sm text-stone-500">The most Guests one Household may hold, including people it adds itself.</p>
          {lowering && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">Lowering the Size Cap doesn't remove anyone. It only stops Households above it from adding more.</p>}
          <button type="submit" disabled={!settings} className={primary}>Save Size Cap</button>
        </form>
      </section>

      <section aria-labelledby="bands-heading" className="flex flex-col gap-3">
        <h2 id="bands-heading" className="text-lg font-semibold text-stone-900">Age Groups</h2>
        <form onSubmit={(e) => { e.preventDefault(); void save(typed); }} className={card}>
          <p className="text-sm text-stone-500">Where each Age Group starts, in whole years. Younger than Child is Infant. A change applies to every Guest at once.</p>
          <div className="grid grid-cols-3 gap-2">
            {(["child_from", "teen_from", "adult_from"] as const).map((edge) => (
              <label key={edge} className="flex flex-col gap-1 text-sm text-stone-600">{edge === "child_from" ? "Child from" : edge === "teen_from" ? "Teen from" : "Adult from"}
                <input type="number" inputMode="numeric" required disabled={!settings} value={edges[edge]} onChange={(e) => setEdges({ ...edges, [edge]: e.target.value })} className={input} />
              </label>
            ))}
          </div>
          {previewable ? (
            <ul aria-label="Who falls where" className="grid grid-cols-2 gap-2">
              {bandRanges(typed).map((b) => (
                <li key={b.key} data-testid={`band-${b.key}`} className="rounded-lg bg-stone-50 px-3 py-2 text-sm text-stone-800"><span className="font-medium">{b.label}</span>: {b.text}</li>
              ))}
            </ul>
          ) : (
            <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">Each band must start after the one before: Child, then Teen, then Adult.</p>
          )}
          <button type="submit" disabled={!settings} className={primary}>Save Age Groups</button>
        </form>
      </section>

      <QuotaSettings
        defaults={settings?.default_quotas}
        worst={settings?.worst_case}
        save={save}
        refresh={async () => { await load(); }}
        say={(kind, text) => setMessage({ kind, text })}
      />

      <section aria-labelledby="history-heading" className="flex flex-col gap-3">
        <h2 id="history-heading" className="text-lg font-semibold text-stone-900">Settings history</h2>
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {(changes ?? []).map((c, i) => (
            <li key={i} data-testid="settings-change" className="px-4 py-3">
              <p className="text-base text-stone-900">{c.setting_label}{c.person ? ` for ${c.person.name}` : ""}: {shown(c.old)} → {shown(c.new)}</p>
              <p className="text-xs text-stone-500">{c.by} · {when(c.at)}</p>
            </li>
          ))}
        </ul>
        {changes && changes.length === 0 && <p className="text-base text-stone-600">No changes yet: every rule is at its starting value.</p>}
      </section>
    </main>
  );
}

type Rules = { size_cap: number; bands?: Bands };

/** The planning rules every staff person works within, read-only (on My access). */
export function PlanningRules() {
  const [rules, setRules] = useState<Rules | null>(null);
  useEffect(() => {
    let live = true;
    apiFetch("/planning-rules")
      .then(async (r) => { if (live && r.ok) setRules(await r.json()); })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);
  if (!rules) return null;
  return (
    <section aria-labelledby="rules-heading" className="flex flex-col gap-3">
      <h2 id="rules-heading" className="text-lg font-semibold text-stone-900">Planning rules</h2>
      <dl className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        <div className="flex items-center justify-between gap-4 px-4 py-3">
          <dt className="text-sm text-stone-500">Household Size Cap</dt>
          <dd data-testid="rule-size-cap" className="text-base font-medium text-stone-900">{rules.size_cap} Guests</dd>
        </div>
        {rules.bands && (
          <div className="flex flex-col gap-1 px-4 py-3">
            <dt className="text-sm text-stone-500">Age Groups</dt>
            <dd data-testid="rule-bands" className="text-base text-stone-900">
              Infant under {rules.bands.child_from} · Child {rules.bands.child_from}–{rules.bands.teen_from - 1} · Teen {rules.bands.teen_from}–{rules.bands.adult_from - 1} · Adult {rules.bands.adult_from}+
            </dd>
          </div>
        )}
      </dl>
      <p className="text-sm text-stone-500">Set by the Super Admin. A Household can't hold more Guests than the Size Cap. A Guest's Age Group comes from their age at the first Ceremony.</p>
    </section>
  );
}
