import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { CHANNEL_LABELS, LANGUAGE_LABELS, problemOf, SIDE_LABELS } from "./householdLabels";
import { card, input, label, Link, primary, secondary, Select } from "./householdUi";
import { NoPermission } from "./NoPermission";
import { QuotaLine, type QuotaUse } from "./Quotas";
import { navigate } from "./router";

// Proposing Households (Spec 2.2, #127): My proposals at /proposals, Propose a Household at
// /proposals/new (with the live duplicate-Contact warning) and one proposal at /proposals/<id>
// (edit what you added, or withdraw, while it is still Proposed). Staff screen: English only, laid
// out for a 390 px phone. Needs Propose Households; the API decides, this screen shows its answers.

export type Proposal = { id: string; name: string; status: Status; changed_at: string | null; note?: string | null; guest_count?: number; rejection_note?: string | null; merged?: boolean; other_proposers?: string[] };
type Status = "proposed" | "accepted" | "rejected" | "withdrawn";
type Match = { status: "proposed" | "accepted"; by: { id: string; name: string } | null; on: string | null; household_name: string };

export const STATUS_LABELS: Record<string, string> = { proposed: "Proposed", accepted: "Accepted", rejected: "Rejected", withdrawn: "Withdrawn" };
export const STATUS_STYLES: Record<string, string> = {
  proposed: "bg-amber-100 text-amber-900", accepted: "bg-emerald-100 text-emerald-900", rejected: "bg-rose-100 text-rose-900", withdrawn: "bg-stone-200 text-stone-700",
};
const FIELD_LABELS = { name: "Household name", contacts: "A Contact", note: "The note", "contacts.0.value": "The Contact" };

export function day(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "";
}

export function StatusBadge({ status }: { status: string }) {
  return <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[status] ?? ""}`}>{STATUS_LABELS[status] ?? status}</span>;
}

/** `/proposals`: every proposal I put forward, with its status and when it changed. */
export function MyProposals() {
  const [rows, setRows] = useState<Proposal[] | null>(null);
  const [notice, setNotice] = useState("");
  const [quota, setQuota] = useState<QuotaUse | null>(null);
  const [refused, setRefused] = useState(false);

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch("/proposals/mine");
      if (!live) return;
      if (response.status === 403) return setRefused(true);
      if (!response.ok) return;
      const body = await response.json();
      setRows(body.proposals);
      setNotice(body.notice);
      setQuota(body.quota ?? null);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/" className="text-sm text-rose-700">← Home</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">My proposals</h1>
      </header>
      {refused ? <NoPermission /> : (
        <>
          <QuotaLine quota={quota} />
          <button type="button" onClick={() => navigate("/proposals/new")} className={primary}>Propose a Household</button>
          {notice && <p role="note" className="rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-700">{notice}</p>}
          {rows && rows.length === 0 && <p className="text-base text-stone-600">You haven't proposed any Households yet.</p>}
          <ul aria-label="My proposals" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm empty:hidden">
            {(rows ?? []).map((p) => (
              <li key={p.id} data-testid="proposal">
                <Link to={`/proposals/${p.id}`} className="flex flex-col gap-1 px-4 py-3">
                  <span className="flex items-start justify-between gap-2">
                    <span className="text-base font-medium text-stone-900">{p.name}</span>
                    <StatusBadge status={p.status} />
                  </span>
                  <span className="text-sm text-stone-500">{p.status === "proposed" ? "Proposed" : STATUS_LABELS[p.status]} {day(p.changed_at)}</span>
                  {p.merged && <span className="w-fit rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">Merged: also proposed by {(p.other_proposers ?? []).join(", ")}</span>}
                  {p.status === "rejected" && p.rejection_note && <span className="text-sm text-stone-700">Note: {p.rejection_note}</span>}
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}

/** The live warning under a Contact field: who already proposed or invited this phone or email. */
function ContactWarning({ kind, value }: { kind: "phone" | "email"; value: string }) {
  const [matches, setMatches] = useState<Match[]>([]);
  useEffect(() => {
    let live = true;
    const timer = setTimeout(async () => {
      if (value.trim().length < 5) return live ? setMatches([]) : undefined;
      const response = await apiFetch(`/proposals/contact-check?${new URLSearchParams({ kind, value: value.trim() })}`);
      if (live && response.ok) setMatches((await response.json()).matches);
    }, 300);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [kind, value]);
  if (matches.length === 0) return null;
  return (
    <div role="status" data-testid="contact-warning" className="flex flex-col gap-1 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
      {matches.map((m, i) => (
        <p key={i}>
          {m.status === "proposed" ? `Already proposed by ${m.by?.name ?? "someone"} on ${day(m.on)}` : `Already invited (accepted under ${m.by?.name ?? "someone"})`}
        </p>
      ))}
      <p>You can still save it. A proposal that matches another is merged with it and counts against your Quota too; one that matches an invited Household goes to an Admin to check.</p>
    </div>
  );
}

/** `/proposals/new`. */
export function ProposeHousehold() {
  const [f, setF] = useState({ name: "", default_side: "groom", preferred_language: "en", preferred_channel: "whatsapp", phone: "", email: "", guests: "", note: "" });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [quota, setQuota] = useState<QuotaUse | null>(null);
  const set = (patch: Partial<typeof f>) => setF({ ...f, ...patch });

  useEffect(() => {
    let live = true;
    apiFetch("/proposals/mine")
      .then(async (r) => { if (live && r.ok) setQuota((await r.json()).quota ?? null); })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      const contacts = [
        ...(f.phone.trim() ? [{ kind: "phone", value: f.phone.trim() }] : []),
        ...(f.email.trim() ? [{ kind: "email", value: f.email.trim() }] : []),
      ];
      const guests = f.guests.split("\n").map((n) => n.trim()).filter(Boolean).map((name) => ({ name }));
      const response = await apiFetch("/proposals", {
        method: "POST",
        body: JSON.stringify({ name: f.name, default_side: f.default_side, preferred_language: f.preferred_language, preferred_channel: f.preferred_channel || null, contacts, guests, note: f.note }),
      });
      if (response.ok) navigate(`/proposals/${(await response.json()).id}`);
      else setProblem(await problemOf(response, FIELD_LABELS));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/proposals" className="text-sm text-rose-700">← My proposals</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Propose a Household</h1>
        <p className="mt-1 text-sm text-stone-500">Your Admin decides. Nothing is sent to the family until it is accepted, and each proposal counts against your Quota.</p>
      </header>
      <QuotaLine quota={quota} />
      <form onSubmit={save} aria-label="Propose a Household" className={card}>
        <label className={label}>
          Household name
          <input value={f.name} onChange={(e) => set({ name: e.target.value })} required maxLength={200} placeholder="e.g. Rao family, Pune" className={input} />
        </label>
        <label className={label}>
          Phone number
          <input type="tel" value={f.phone} onChange={(e) => set({ phone: e.target.value })} placeholder="98450 12345" className={input} />
        </label>
        <ContactWarning kind="phone" value={f.phone} />
        <label className={label}>
          Email address
          <input type="email" value={f.email} onChange={(e) => set({ email: e.target.value })} className={input} />
        </label>
        <ContactWarning kind="email" value={f.email} />
        <Select text="Default Side" value={f.default_side} onChange={(v) => set({ default_side: v })} options={SIDE_LABELS} />
        <Select text="Preferred Language" value={f.preferred_language} onChange={(v) => set({ preferred_language: v })} options={LANGUAGE_LABELS} />
        <Select text="Preferred Channel" value={f.preferred_channel} onChange={(v) => set({ preferred_channel: v })} options={CHANNEL_LABELS} blank="Not chosen yet" />
        <label className={label}>
          Guests you know of (one name per line)
          <textarea value={f.guests} onChange={(e) => set({ guests: e.target.value })} rows={4} className={input} />
        </label>
        <label className={label}>
          Note for your Admin
          <textarea value={f.note} onChange={(e) => set({ note: e.target.value })} rows={2} maxLength={500} placeholder="My college friend's family, they live in Pune" className={input} />
        </label>
        <button type="submit" disabled={busy} className={primary}>Propose Household</button>
        {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
      </form>
    </main>
  );
}

type Own = {
  id: string; name: string; status: Status; changed_at?: string | null; notice: string; note?: string | null; rejection_note?: string | null;
  contacts?: { id: string; kind: string; value: string | null }[]; guests?: { id: string; name: string }[]; proposers?: { id: string; name: string; you?: boolean }[]; merged?: boolean;
};

/** `/proposals/<id>`: my proposal; while Proposed, edit what I added or withdraw. */
export function ProposalDetail({ id }: { id: string }) {
  const [p, setP] = useState<Own | null>(null);
  const [missing, setMissing] = useState(false);
  const [problem, setProblem] = useState("");
  const [guest, setGuest] = useState("");
  const [phone, setPhone] = useState("");

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/proposals/${id}`);
      if (!live) return;
      if (response.status === 404) return setMissing(true);
      if (response.ok) setP(await response.json());
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id]);

  async function send(path: string, method: string, body: unknown) {
    setProblem("");
    const response = await apiFetch(`/proposals/${id}${path}`, { method, body: JSON.stringify(body) });
    if (response.ok) setP(await response.json());
    else setProblem(await problemOf(response, FIELD_LABELS));
    return response.ok;
  }

  if (missing) return <main className="mx-auto max-w-md px-4 py-8"><p>That proposal isn't there.</p><Link to="/proposals" className="text-rose-700">← My proposals</Link></main>;
  if (!p) return <main className="mx-auto max-w-md px-4 py-8" />;
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/proposals" className="text-sm text-rose-700">← My proposals</Link>
        <h1 className="mt-1 flex items-start justify-between gap-2 text-2xl font-semibold text-stone-900">{p.name} <StatusBadge status={p.status} /></h1>
        <p className="mt-1 text-sm text-stone-500">{p.notice}</p>
      </header>
      {p.status !== "proposed" ? (
        <section className={card}>
          <p className="text-base text-stone-800">{STATUS_LABELS[p.status]} {day(p.changed_at)}.</p>
          {p.status === "rejected" && p.rejection_note && <p className="text-sm text-stone-700">Note from your Admin: {p.rejection_note}</p>}
          {p.status === "rejected" && <p className="text-sm text-stone-500">You can propose the family again if things change.</p>}
        </section>
      ) : (
        <>
          {p.merged && p.proposers && (
            <p className="rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-700">
              This family was already proposed, so your proposal was merged with it. Also proposed by {p.proposers.filter((x) => !x.you).map((x) => x.name).join(", ")}. You see only what you added.
            </p>
          )}
          <section aria-label="Contacts" className={card}>
            <h2 className="text-lg font-semibold text-stone-900">Contacts</h2>
            {(p.contacts ?? []).map((c) => (
              <div key={c.id} className="flex items-center justify-between gap-2">
                <span className="text-base text-stone-800">{c.value ?? "Postal address"}</span>
                <button type="button" onClick={() => send("", "PATCH", { remove_contacts: [c.id] })} aria-label={`Remove ${c.value}`} className="text-sm text-rose-700">Remove</button>
              </div>
            ))}
            <form onSubmit={async (e) => { e.preventDefault(); if (await send("", "PATCH", { add_contacts: [{ kind: phone.includes("@") ? "email" : "phone", value: phone }] })) setPhone(""); }} className="flex gap-2">
              <input aria-label="Phone or email" value={phone} onChange={(e) => setPhone(e.target.value)} className={`${input} flex-1`} placeholder="Phone or email" />
              <button type="submit" className={secondary}>Add</button>
            </form>
          </section>
          <section aria-label="Guests" className={card}>
            <h2 className="text-lg font-semibold text-stone-900">Guests</h2>
            {(p.guests ?? []).map((g) => (
              <div key={g.id} className="flex items-center justify-between gap-2">
                <span className="text-base text-stone-800">{g.name}</span>
                <button type="button" onClick={() => send("", "PATCH", { remove_guests: [g.id] })} aria-label={`Remove ${g.name}`} className="text-sm text-rose-700">Remove</button>
              </div>
            ))}
            <form onSubmit={async (e) => { e.preventDefault(); if (await send("", "PATCH", { add_guests: [{ name: guest }] })) setGuest(""); }} className="flex gap-2">
              <input aria-label="Guest name" value={guest} onChange={(e) => setGuest(e.target.value)} required className={`${input} flex-1`} placeholder="Guest name" />
              <button type="submit" className={secondary}>Add</button>
            </form>
          </section>
          {p.note && <p className="text-sm text-stone-600">Your note: {p.note}</p>}
          <button type="button" onClick={() => send("/withdraw", "POST", {})} className="rounded-xl border border-rose-700 bg-white px-4 py-3 text-base font-medium text-rose-700">Withdraw this proposal</button>
        </>
      )}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </main>
  );
}
