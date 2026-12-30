import { useCallback, useEffect, useId, useState } from "react";
import { apiFetch } from "./api";
import { INVITATION_STATUS_LABELS, StatusBadge, type InvitationStatus } from "./dispatch/status";
import { Link, primary, secondary } from "./householdUi";
import { NoPermission } from "./NoPermission";
import { useMyAccess } from "./useMyAccess";

// Sending progress (Spec 4.4, #218): at /sending-progress, how many Households have each Invitation
// status, overall and per Inviter (the Proposer), within the person's reach; each count opens those
// Households at /sending-progress/households?status=&proposer_id=. Needs Manage Invitations.

type Status = InvitationStatus["status"];
type Counts = Record<Status, number> & { households: number };
type Person = { id: string; name: string };
type Progress = { total: Counts; proposers: (Counts & { proposer: Person | null })[] };
type Row = { id: string; name: string; proposer: Person | null; invitation_status: InvitationStatus };

const STATUSES = Object.keys(INVITATION_STATUS_LABELS) as Status[];
const PAGE = 50;
const households = (count: number) => (count === 1 ? "1 Household" : `${count} Households`);

function Frame({ title, back, note, refused, children }: { title: string; back: [string, string]; note?: string; refused: boolean; children: React.ReactNode }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to={back[0]} className="text-sm text-rose-700">← {back[1]}</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">{title}</h1>
        {note && <p className="mt-1 text-sm text-stone-500">{note}</p>}
      </header>
      {refused ? <NoPermission /> : children}
    </main>
  );
}

/** One card: a count per status. A count above zero opens its Households. */
function CountCard({ title, counts, proposer }: { title: string; counts: Counts; proposer?: string }) {
  const heading = useId();
  return (
    <section aria-labelledby={heading} className="rounded-xl border border-stone-200 bg-white shadow-sm">
      <div className="flex items-baseline justify-between gap-2 px-4 pt-3">
        <h2 id={heading} className="text-base font-semibold text-stone-900">{title}</h2>
        <span className="shrink-0 text-sm text-stone-500">{households(counts.households)}</span>
      </div>
      <ul className="mt-2 divide-y divide-stone-100">
        {STATUSES.map((status) => {
          const name = `${INVITATION_STATUS_LABELS[status]}: ${counts[status]}`;
          const inside = (
            <>
              <span>{INVITATION_STATUS_LABELS[status]}</span>
              <span className="tabular-nums font-semibold">{counts[status]}</span>
            </>
          );
          const query = new URLSearchParams({ status, ...(proposer ? { proposer_id: proposer } : {}) });
          return (
            <li key={status}>
              {counts[status] > 0 ? (
                <Link to={`/sending-progress/households?${query}`} aria-label={name} className="flex min-h-11 items-center justify-between gap-3 px-4 py-2 text-sm text-rose-800">{inside}</Link>
              ) : (
                <span className="flex min-h-11 items-center justify-between gap-3 px-4 py-2 text-sm text-stone-400">{inside}</span>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function SendingProgress() {
  const [progress, setProgress] = useState<Progress | null>(null);
  const [refused, setRefused] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    apiFetch("/sending-progress")
      .then(async (response) => {
        if (!live) return;
        if (response.status === 403) return setRefused(true);
        if (!response.ok) return setFailed(true);
        setProgress(await response.json());
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, []);

  return (
    <Frame title="Sending progress" back={["/", "Home"]} refused={refused}>
      {failed && <p role="alert" className="text-sm text-rose-700">Couldn't load Sending progress. Try again.</p>}
      {progress && (
        <>
          <CountCard title="All Households" counts={progress.total} />
          {progress.proposers.length > 0 && <h2 className="text-lg font-semibold text-stone-900">By Inviter</h2>}
          {progress.proposers.map((row) => (
            <CountCard key={row.proposer?.id ?? "none"} title={row.proposer?.name ?? "No Proposer"} counts={row} proposer={row.proposer?.id ?? "none"} />
          ))}
        </>
      )}
    </Frame>
  );
}

/** "Start a Send Run for these" (#217): the same filters, on the Send Run screen. Needs Send to Circle. */
function StartRun({ status, proposerId }: { status: string | null; proposerId: string | null }) {
  const maySend = !!useMyAccess()?.permissions.includes("send_to_circle");
  if (!maySend) return null;
  const query = new URLSearchParams();
  if (status) query.set("status", status);
  if (proposerId) query.set("proposer_id", proposerId);
  return <Link to={`/send-run?${query}`} className={`${primary} text-center`}>Start a Send Run for these</Link>;
}

/** The Households behind one count. The filters come from the address, so it can be reloaded. */
export function SendingProgressHouseholds() {
  const [query] = useState(() => new URLSearchParams(window.location.search));
  const status = query.get("status") as Status | null;
  const proposerId = query.get("proposer_id");
  const [rows, setRows] = useState<Row[] | null>(null);
  const [total, setTotal] = useState(0);
  const [refused, setRefused] = useState(false);
  const [failed, setFailed] = useState(false);
  const access = useMyAccess();
  const mayOpen = !!access?.permissions.includes("manage_households");

  const load = useCallback(async (offset: number) => {
    const params = new URLSearchParams(query);
    params.set("limit", String(PAGE));
    params.set("offset", String(offset));
    const response = await apiFetch(`/sending-progress/households?${params}`);
    if (response.status === 403) return setRefused(true);
    if (!response.ok) return setFailed(true);
    const body = await response.json();
    setTotal(body.total);
    // A page goes on only where it starts, so a second tap's copy of it is dropped.
    setRows((before) => (offset === 0 ? body.households : before?.length === offset ? [...before, ...body.households] : before));
  }, [query]);

  useEffect(() => {
    const timer = setTimeout(() => load(0).catch(() => setFailed(true)), 0);
    return () => clearTimeout(timer);
  }, [load]);

  const inviter = proposerId === "none" ? "No Proposer" : proposerId && rows?.[0]?.proposer ? `Inviter: ${rows[0].proposer.name}` : null;
  const note = rows ? [inviter, households(total)].filter(Boolean).join(" · ") : undefined;

  return (
    <Frame title={(status && INVITATION_STATUS_LABELS[status]) || "All statuses"} back={["/sending-progress", "Sending progress"]} note={note} refused={refused}>
      {failed && <p role="alert" className="text-sm text-rose-700">Couldn't load these Households. Try again.</p>}
      {rows && rows.length > 0 && <StartRun status={status} proposerId={proposerId} />}
      {rows && rows.length === 0 && <p className="text-base text-stone-600">No Households here now.</p>}
      <ul aria-label="Households" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm empty:hidden">
        {(rows ?? []).map((h) => {
          const inside = (
            <>
              <span className="text-base font-medium text-stone-900">{h.name}</span>
              <span className="text-sm text-stone-500">{h.proposer ? `Proposer: ${h.proposer.name}` : "No Proposer"}</span>
              <StatusBadge status={h.invitation_status} />
            </>
          );
          return (
            <li key={h.id}>
              {mayOpen ? <Link to={`/households/${h.id}`} className="flex flex-col gap-1 px-4 py-3">{inside}</Link> : <div className="flex flex-col gap-1 px-4 py-3">{inside}</div>}
            </li>
          );
        })}
      </ul>
      {rows && rows.length < total && (
        <button type="button" onClick={() => load(rows.length).catch(() => setFailed(true))} className={secondary}>Show more</button>
      )}
    </Frame>
  );
}
