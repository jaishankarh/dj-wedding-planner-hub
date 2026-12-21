import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { navigate } from "./router";

// Invitation Quotas on the Settings screen (Super Admin) and My Quota on My access (proposers).
// A Quota counts Households. A person's own Quota replaces their Role's Default Quota; Coordinators
// have none. The API validates and records every change.

type Proposer = { id: string; name: string; role: string; quota: number; source: "own" | "role_default"; role_default: number };
type Worst = { quotas: number; size_cap: number; guests: number };

const ROLE_NAMES: Record<string, string> = { super_admin: "Super Admin", admin: "Admin", inviter: "Inviter" };
const PROPOSING = ["super_admin", "admin", "inviter"] as const;
const input = "w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900";
const card = "flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm";
const primary = "rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60";
const PROBLEMS: Record<string, string> = {
  quota_out_of_range: "A Quota must be a whole number from 0 to 1000.",
  no_quota_for_coordinators: "Coordinators have no Quota.",
  invalid_request: "Type a whole number.",
};

async function problemText(response: Response): Promise<string> {
  const code = (await response.json().catch(() => ({}))).error as string | undefined;
  return (code && PROBLEMS[code]) || "That didn't work. Try again.";
}

export function QuotaSettings({
  defaults, worst, save, refresh, say,
}: {
  defaults: Record<string, number> | undefined;
  worst: Worst | undefined;
  save: (body: object) => Promise<void>;
  refresh: () => Promise<void>;
  say: (kind: "status" | "alert", text: string) => void;
}) {
  const [typed, setTyped] = useState<Record<string, string> | null>(null);
  const [people, setPeople] = useState<Proposer[] | null>(null);
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [own, setOwn] = useState("");
  const [version, setVersion] = useState(0);

  const shownDefaults = typed ?? Object.fromEntries(PROPOSING.map((r) => [r, defaults ? String(defaults[r]) : ""]));

  useEffect(() => {
    let live = true;
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    if (role) params.set("role", role);
    const query = params.toString();
    apiFetch(`/settings/quotas${query ? `?${query}` : ""}`)
      .then(async (r) => { if (live && r.ok) setPeople((await r.json()).people); })
      .catch(() => undefined);
    return () => { live = false; };
  }, [q, role, version]);

  async function saveDefaults(event: React.FormEvent) {
    event.preventDefault();
    await save({ default_quotas: Object.fromEntries(PROPOSING.map((r) => [r, Number(shownDefaults[r])])) });
    setTyped(null);
    setVersion((v) => v + 1);
  }

  async function setQuota(person: Proposer) {
    const response = await apiFetch(`/settings/quotas/${person.id}`, { method: "PUT", body: JSON.stringify({ quota: Number(own) }) });
    if (!response.ok) return say("alert", await problemText(response));
    say("status", `${person.name}'s Quota is now ${own}.`);
    setEditing(null);
    setVersion((v) => v + 1);
    await refresh();
  }

  async function clearQuota(person: Proposer) {
    const response = await apiFetch(`/settings/quotas/${person.id}`, { method: "DELETE" });
    if (!response.ok) return say("alert", await problemText(response));
    say("status", `${person.name} now has the ${ROLE_NAMES[person.role]} Default Quota.`);
    setVersion((v) => v + 1);
    await refresh();
  }

  return (
    <section aria-labelledby="quotas-heading" className="flex flex-col gap-3">
      <h2 id="quotas-heading" className="text-lg font-semibold text-stone-900">Invitation Quotas</h2>
      <p className="text-sm text-stone-500">How many Households each proposer may put forward. A person's own Quota replaces their Role's Default Quota. Coordinators have none; 0 means may not propose.</p>

      {worst && (
        <div data-testid="worst-case" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3">
          <p className="text-sm text-rose-900">Worst case these rules allow</p>
          <p className="text-2xl font-semibold text-rose-900">{worst.guests} Guests</p>
          <p className="text-sm text-rose-900">{worst.quotas} Households × Size Cap {worst.size_cap}. Give this ceiling to venues and caterers.</p>
        </div>
      )}

      <form onSubmit={saveDefaults} className={card}>
        <div className="grid grid-cols-3 gap-2">
          {PROPOSING.map((r) => (
            <label key={r} className="flex flex-col gap-1 text-sm text-stone-600">
              <span aria-hidden="true">{ROLE_NAMES[r]}</span>
              <input
                aria-label={`Default Quota, ${ROLE_NAMES[r]}`} type="number" inputMode="numeric" required disabled={!defaults}
                value={shownDefaults[r]} onChange={(e) => setTyped({ ...shownDefaults, [r]: e.target.value })} className={input}
              />
            </label>
          ))}
        </div>
        <button type="submit" disabled={!defaults} className={primary}>Save Default Quotas</button>
      </form>

      <div className="flex flex-col gap-2">
        <label className="flex flex-col gap-1 text-sm text-stone-600">Search by name
          <input value={q} onChange={(e) => setQ(e.target.value)} className={input} />
        </label>
        <label className="flex flex-col gap-1 text-sm text-stone-600">Role
          <select value={role} onChange={(e) => setRole(e.target.value)} className={input}>
            <option value="">Every proposing Role</option>
            {PROPOSING.map((r) => <option key={r} value={r}>{ROLE_NAMES[r]}</option>)}
          </select>
        </label>
      </div>

      <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        {(people ?? []).map((p) => (
          <li key={p.id} data-testid="proposer" className="flex flex-col gap-2 px-4 py-3">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-base font-medium text-stone-900">{p.name}</p>
                <p className="text-sm text-stone-500">{ROLE_NAMES[p.role] ?? p.role}</p>
              </div>
              <p className="text-right text-base text-stone-900">{p.quota} · {p.source === "own" ? "their own" : `${ROLE_NAMES[p.role]} default`}</p>
            </div>
            {editing === p.id ? (
              <form onSubmit={(e) => { e.preventDefault(); void setQuota(p); }} className="flex flex-col gap-2">
                <label className="flex flex-col gap-1 text-sm text-stone-600">Own Quota for {p.name}
                  <input type="number" inputMode="numeric" required value={own} onChange={(e) => setOwn(e.target.value)} className={input} />
                </label>
                {own !== "" && Number(own) < p.quota && (
                  <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">Lowering a Quota doesn't remove any Household already proposed. It only stops further proposals.</p>
                )}
                <div className="flex gap-2">
                  <button type="submit" className="flex-1 rounded-xl bg-rose-700 px-4 py-2 text-base font-medium text-white">Save Quota</button>
                  <button type="button" onClick={() => setEditing(null)} className="flex-1 rounded-xl border border-stone-300 bg-white px-4 py-2 text-base text-stone-800">Cancel</button>
                </div>
              </form>
            ) : (
              <div className="flex flex-wrap gap-2">
                <button type="button" aria-label={`Set Quota for ${p.name}`} onClick={() => { setEditing(p.id); setOwn(String(p.quota)); }} className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-base text-stone-800">Set Quota</button>
                {p.source === "own" && (
                  <button type="button" aria-label={`Use the Role default for ${p.name}`} onClick={() => clearQuota(p)} className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-base text-stone-800">Use Role default ({p.role_default})</button>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
      {people && people.length === 0 && <p className="text-base text-stone-600">Nobody matches.</p>}
    </section>
  );
}

type Mine = { quota: number | null; source: "own" | "role_default" | null };

/** My Quota on My access: only ever the caller's own (none for Coordinators). */
export function MyQuota() {
  const [mine, setMine] = useState<Mine | null>(null);
  useEffect(() => {
    let live = true;
    apiFetch("/my-quota")
      .then(async (r) => { if (live && r.ok) setMine(await r.json()); })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);
  if (!mine || mine.quota === null) return null;
  return (
    <section aria-labelledby="quota-heading" className="flex flex-col gap-3">
      <h2 id="quota-heading" className="text-lg font-semibold text-stone-900">My Quota</h2>
      <p data-testid="my-quota" className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-900 shadow-sm">
        You may put forward up to <span className="font-semibold">{mine.quota} Households</span>
        <span className="text-stone-600"> ({mine.source === "own" ? "set for you by the Super Admin" : "your Role's Default Quota"}).</span>
      </p>
    </section>
  );
}

export type QuotaUse = { quota: number; used: number; proposed: number; accepted: number };

/** "Used X of Y" for a proposer, on Propose and My proposals (the API's `quota` from `/proposals/mine`). */
export function QuotaLine({ quota }: { quota: QuotaUse | null | undefined }) {
  if (!quota) return null;
  const full = quota.used >= quota.quota;
  return (
    <p
      data-testid="quota-used"
      className={`rounded-xl border px-4 py-3 text-base shadow-sm ${full ? "border-amber-300 bg-amber-50 text-amber-950" : "border-stone-200 bg-white text-stone-900"}`}
    >
      <span className="font-semibold">Used {quota.used} of {quota.quota}</span> Households
      <span className="block text-sm text-stone-600">
        {quota.proposed} Proposed, {quota.accepted} Accepted.{" "}
        {full ? "No places left: ask the Super Admin to raise your Quota." : `${quota.quota - quota.used} left.`}
      </span>
    </p>
  );
}

type UsageRow = { id: string; name: string; role: string; active: boolean; quota: number; source: string; proposed: number; accepted: number; used: number };
type Usage = {
  scope: "mine" | "everyone";
  people: UsageRow[];
  totals: { quota: number; proposed: number; accepted: number; used: number };
  worst_case?: { quotas: number; size_cap: number; guests: number };
};

/** `/quota-usage`: Admins see themselves and the Inviters who report to them; the Super Admin everyone, with the totals and the worst-case headcount. */
export function QuotaUsage() {
  const [usage, setUsage] = useState<Usage | null>(null);
  const [refused, setRefused] = useState(false);
  useEffect(() => {
    let live = true;
    apiFetch("/quota-usage")
      .then(async (r) => {
        if (!live) return;
        if (r.status === 403) return setRefused(true);
        if (r.ok) setUsage(await r.json());
      })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }} className="text-sm text-rose-700">← Home</a>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Quota usage</h1>
        <p className="mt-1 text-sm text-stone-500">
          Households, not people. Proposed plus Accepted under each person counts against their Quota.
        </p>
      </header>
      {refused ? <NoPermission /> : !usage ? null : (
        <>
          {usage.worst_case && (
            <p data-testid="worst-case" className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-900 shadow-sm">
              Worst-case headcount: <span className="font-semibold">{usage.worst_case.guests} Guests</span>
              <span className="block text-sm text-stone-600">
                {usage.worst_case.quotas} Households (every Quota added up) × Household Size Cap {usage.worst_case.size_cap}.
              </span>
            </p>
          )}
          <ul aria-label="Quota usage" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
            {usage.people.map((p) => (
              <li key={p.id} data-testid="usage-row" className="flex flex-col gap-1 px-4 py-3">
                <span className="flex items-start justify-between gap-2">
                  <span className="text-base font-medium text-stone-900">{p.name}{!p.active && " (deactivated)"}</span>
                  <span className={`shrink-0 text-base font-semibold ${p.used >= p.quota ? "text-amber-800" : "text-stone-900"}`}>{p.used} of {p.quota}</span>
                </span>
                <span className="text-sm text-stone-500">{ROLE_NAMES[p.role] ?? p.role} · {p.proposed} Proposed · {p.accepted} Accepted</span>
              </li>
            ))}
          </ul>
          {usage.people.length === 0 && <p className="text-base text-stone-600">Nobody to show.</p>}
          <p data-testid="usage-totals" className="rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-700">
            Total: {usage.totals.used} of {usage.totals.quota} Households ({usage.totals.proposed} Proposed, {usage.totals.accepted} Accepted).
          </p>
        </>
      )}
    </main>
  );
}
