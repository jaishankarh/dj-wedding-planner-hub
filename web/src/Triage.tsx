import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { SIDE_LABELS } from "./householdLabels";
import { Link } from "./householdUi";
import { NoPermission } from "./NoPermission";

// The Triage Inbox (Spec 5.3, #287): /triage lists the Replies received at the wedding's rsvp@
// address, Unread first, with filters and counts; /triage/<id> shows one (opening it marks it Read)
// with its Household, Open Household when the caller reaches it, and Resolve / Mark Unread. Needs
// Handle Replies; the API decides the rest. Staff screen: English only, 390 px phone first.

type Household = { id?: string; name: string; side: string; inviter: string | null };
type Row = { id: string; received_at: string; from: string; subject: string; match: string; state: string; household: Household | null };
type Counts = { all: number; unread: number; resolved: number; matched: number; unmatched: number };
type Attachment = { id: string; file_name: string; content_type: string; size: number; stored: boolean; url: string | null };
type View = Row & {
  attachments?: Attachment[];
  text: string; truncated: boolean; sent_at: string | null; resolved_by: { id: string; name: string } | null; resolved_at: string | null;
};

const STATE_LABELS: Record<string, string> = { unread: "Unread", read: "Read", resolved: "Resolved", not_a_reply: "Not a reply" };
const MATCH_LABELS: Record<string, string> = {
  matched: "Matched",
  unmatched_none: "No Household has this address.",
  unmatched_several: "Several Households share this address, so it can't be told whose it is.",
};

type Filter = { key: string; label: string; count: keyof Counts; query: string };
const FILTERS: Filter[] = [
  { key: "all", label: "All", count: "all", query: "" },
  { key: "unread", label: "Unread", count: "unread", query: "state=unread" },
  { key: "unmatched", label: "Unmatched", count: "unmatched", query: "match=unmatched" },
  { key: "matched", label: "Matched", count: "matched", query: "match=matched" },
  { key: "resolved", label: "Resolved", count: "resolved", query: "state=resolved" },
];

function when(iso: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

function size(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function kind(contentType: string): string {
  if (contentType === "application/pdf") return "PDF";
  if (contentType.startsWith("image/")) return "Photo";
  return "File";
}

/** A Reply's attachments: kept ones open in a new tab by a link that works for 5 minutes (reopen the
 *  Reply for a fresh one); others are named only. Never shown inline (the app's CSP allows its own images only). */
function Attachments({ items }: { items: Attachment[] }) {
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="attachments-heading" className="flex flex-col gap-2">
      <h2 id="attachments-heading" className="text-lg font-semibold text-stone-900">Attachments <span className="text-sm font-normal text-stone-500">{items.length}</span></h2>
      <ul aria-label="Attachments" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        {items.map((a) => (
          <li key={a.id} data-testid="attachment" className="px-4 py-3">
            {a.stored && a.url ? (
              <a href={a.url} target="_blank" rel="noopener noreferrer" className="flex items-center justify-between gap-3">
                <span className="break-all text-base font-medium text-rose-700">{a.file_name || "(no name)"}</span>
                <span className="shrink-0 text-sm text-stone-500">{kind(a.content_type)} · {size(a.size)}</span>
              </a>
            ) : (
              <div className="flex flex-col gap-0.5">
                <span className="break-all text-base text-stone-800">{a.file_name || "(no name)"}</span>
                <span className="text-sm text-stone-500">{a.content_type} · {size(a.size)} · not kept (only photos and PDFs up to 10 MB, 10 per reply)</span>
              </div>
            )}
          </li>
        ))}
      </ul>
      {items.some((a) => a.stored) && <p className="text-sm text-stone-500">Links work for 5 minutes. Open the reply again for fresh ones.</p>}
    </section>
  );
}

function StateBadge({ state }: { state: string }) {
  const tone = state === "unread" ? "bg-rose-50 text-rose-700" : state === "resolved" ? "bg-emerald-50 text-emerald-700" : "bg-stone-100 text-stone-700";
  return <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${tone}`}>{STATE_LABELS[state] ?? state}</span>;
}

/** `/triage`. */
export function TriageInbox() {
  const [filter, setFilter] = useState("all");
  const [rows, setRows] = useState<Row[] | null>(null);
  const [counts, setCounts] = useState<Counts | null>(null);
  const [refused, setRefused] = useState(false);
  const [gmail, setGmail] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const query = FILTERS.find((f) => f.key === filter)?.query ?? "";
    (async () => {
      const response = await apiFetch(query ? `/replies?${query}` : "/replies");
      if (!live) return;
      if (response.status === 403) return setRefused(true);
      if (response.ok) {
        const body = await response.json();
        setRows(body.replies);
        setCounts(body.counts);
        setGmail(body.gmail_inbox ?? null);
      }
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [filter]);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/" className="text-sm text-rose-700">← Home</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Triage Inbox</h1>
        <p className="mt-1 text-sm text-stone-500">Emails relatives sent back to the wedding. Read each one, record what it says on the Household, then mark it Resolved.</p>
      </header>
      {refused ? <NoPermission /> : (
        <>
          {gmail && (
            <p role="status" className="break-words rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
              Replies are going to {gmail}'s Gmail inbox; no Auto-Replies are sent
            </p>
          )}
          <div role="group" aria-label="Filter" className="flex flex-wrap gap-2">
            {FILTERS.map((f) => (
              <button
                key={f.key}
                type="button"
                aria-pressed={filter === f.key}
                onClick={() => setFilter(f.key)}
                className={`rounded-full border px-3 py-1.5 text-sm font-medium ${filter === f.key ? "border-rose-700 bg-rose-700 text-white" : "border-stone-300 bg-white text-stone-700"}`}
              >
                {f.label} <span className="tabular-nums">{counts ? counts[f.count] : ""}</span>
              </button>
            ))}
          </div>
          {rows && rows.length === 0 && <p className="text-base text-stone-600">Nothing here.</p>}
          <ul aria-label="Replies" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm empty:hidden">
            {(rows ?? []).map((r) => (
              <li key={r.id} data-testid="reply-row">
                <Link to={`/triage/${r.id}`} className="flex flex-col gap-1 px-4 py-3">
                  <span className="flex items-start justify-between gap-3">
                    <span className={`break-words text-base text-stone-900 ${r.state === "unread" ? "font-semibold" : "font-medium"}`}>
                      {r.household ? r.household.name : "Unmatched"}
                    </span>
                    <StateBadge state={r.state} />
                  </span>
                  <span className="break-words text-sm text-stone-700">{r.subject || "(no subject)"}</span>
                  <span className="break-all text-sm text-stone-500">{r.from || "(no sender)"} · {when(r.received_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}

/** `/triage/<id>`. */
export function TriageReply({ id }: { id: string }) {
  const [view, setView] = useState<View | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "missing" | "refused">("loading");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/replies/${id}`);
      if (!live) return;
      if (response.status === 403) return setState("refused");
      if (response.status === 404) return setState("missing");
      if (response.ok) {
        setView(await response.json());
        setState("ok");
      }
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id]);

  async function change(action: "resolve" | "unresolve") {
    setBusy(true);
    setNotice("");
    const response = await apiFetch(`/replies/${id}/${action}`, { method: "POST" }).catch(() => null);
    setBusy(false);
    if (response?.ok) setView(await response.json());
    else setNotice("Couldn't save that. Try again.");
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/triage" className="text-sm text-rose-700">← Triage Inbox</Link>
        <h1 className="mt-1 break-words text-2xl font-semibold text-stone-900">{view ? view.subject || "(no subject)" : state === "missing" ? "Not found" : "…"}</h1>
      </header>
      {state === "refused" && <NoPermission />}
      {state === "missing" && <p role="alert" className="text-base text-stone-700">That reply isn't here.</p>}
      {view && (
        <>
          <dl className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
            <Detail term="From"><span className="break-all">{view.from || "(no sender)"}</span></Detail>
            <Detail term="Received">{when(view.received_at)}</Detail>
            <Detail term="State"><StateBadge state={view.state} /></Detail>
          </dl>
          <section aria-label="Household" className="flex flex-col gap-2 rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
            {view.household ? (
              <>
                <p className="break-words text-base font-medium text-stone-900">{view.household.name}</p>
                <p className="text-sm text-stone-600">
                  {SIDE_LABELS[view.household.side] ?? view.household.side}
                  {view.household.inviter ? ` · Inviter ${view.household.inviter}` : ""}
                </p>
                {view.household.id ? (
                  <Link to={`/households/${view.household.id}`} className="mt-1 rounded-xl border border-stone-300 bg-white px-4 py-2 text-center text-base font-medium text-stone-800">
                    Open Household
                  </Link>
                ) : (
                  <p className="text-sm text-stone-500">This Household isn't one you can open: ask an Admin to record what the reply says.</p>
                )}
              </>
            ) : (
              <>
                <p className="text-base font-medium text-stone-900">Unmatched</p>
                <p className="text-sm text-stone-600">{MATCH_LABELS[view.match] ?? view.match}</p>
              </>
            )}
          </section>
          <section aria-label="Reply" className="flex flex-col gap-2">
            <p className="whitespace-pre-wrap break-words rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-800 shadow-sm">{view.text || "(no text)"}</p>
            {view.truncated && <p className="text-sm text-stone-500">This reply was longer than 100 KB; the rest was cut.</p>}
          </section>
          <Attachments items={view.attachments ?? []} />
          {view.state === "resolved" ? (
            <div className="flex flex-col gap-2">
              {view.resolved_by && <p className="text-sm text-stone-600">Resolved by {view.resolved_by.name} {when(view.resolved_at)}</p>}
              <button type="button" disabled={busy} onClick={() => change("unresolve")} className="rounded-xl border border-rose-700 bg-white px-4 py-3 text-base font-medium text-rose-700">
                Mark Unread
              </button>
            </div>
          ) : (
            <button type="button" disabled={busy} onClick={() => change("resolve")} className="rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white">
              Mark Resolved
            </button>
          )}
          {notice && <p role="alert" className="text-sm text-stone-700">{notice}</p>}
        </>
      )}
    </main>
  );
}

function Detail({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-3">
      <dt className="text-sm text-stone-500">{term}</dt>
      <dd className="text-right text-base font-medium text-stone-900">{children}</dd>
    </div>
  );
}
