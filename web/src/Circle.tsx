import { HouseholdInvitations } from "./HouseholdInvitations";
import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import type { Contact } from "./Households";
import { HealthNoteActions } from "./HealthNoteActions";
import { InvitationSending } from "./dispatch/InvitationSending";
import { BounceBadge, StatusBadge, type InvitationStatus } from "./dispatch/status";
import { HouseholdContacts } from "./HouseholdContacts";
import { CHANNEL_LABELS, LANGUAGE_LABELS, SIDE_LABELS } from "./householdLabels";
import { Link, secondary } from "./householdUi";
import { NoPermission } from "./NoPermission";
import { RsvpPanel } from "./RsvpPanel";
import { useMyAccess } from "./useMyAccess";

// My Circle (Spec 2.2, #130): /circle lists the Households an Inviter may help (those accepted under
// them) with why each is there; /circle/<id> shows one (name, Contacts, Preferred Channel and
// Language, Guests' names and Sides: never bookings, costs or ID Proofs) and lets them correct a
// Contact (fix, add, remove) under Spec 2.1's rules. Needs Fix Contacts; the API decides what is in
// reach and answers 404 for anything outside it. Staff screen: English only, 390 px phone first.

const REASON_LABELS: Record<string, string> = {
  accepted_under_you: "Accepted under you",
  every_household: "Every Household",
  own_household: "Your own Household",
  added_by_admin: "Added by an Admin",
};

type Row = { id: string; name: string; default_side: string; guest_count: number; reasons: string[]; invitation_status?: InvitationStatus; bouncing_email?: boolean };
type View = {
  id: string; name: string; default_side: string; preferred_language: string; preferred_channel: string | null; reasons: string[];
  guests: { id: string; name: string; side: string; age_group?: string }[]; contacts: Contact[];
};

function Reasons({ reasons }: { reasons: string[] }) {
  return (
    <span className="flex flex-wrap gap-1">
      {reasons.map((r) => (
        <span key={r} data-testid="reason" className="rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">{REASON_LABELS[r] ?? r}</span>
      ))}
    </span>
  );
}

/** `/circle`. */
export function MyCircle() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [refused, setRefused] = useState(false);
  const [notSent, setNotSent] = useState(false);
  const maySend = !!useMyAccess()?.permissions.includes("send_to_circle");
  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(notSent ? "/circle?invitation_status=to_send" : "/circle");
      if (!live) return;
      if (response.status === 403) return setRefused(true);
      if (response.ok) setRows((await response.json()).households);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [notSent]);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/" className="text-sm text-rose-700">← Home</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">My Circle</h1>
        <p className="mt-1 text-sm text-stone-500">The Households you can help. Open one to correct a Contact.</p>
      </header>
      {refused ? <NoPermission /> : (
        <>
          {maySend && <Link to="/send-run" className={`${secondary} text-center`}>Start a Send Run</Link>}
          {maySend && (
            <label className="flex items-center gap-2 text-sm text-stone-700">
              <input type="checkbox" checked={notSent} onChange={(e) => setNotSent(e.target.checked)} className="h-5 w-5 accent-rose-700" />
              Only those still to send the Invitation
            </label>
          )}
          {rows && rows.length === 0 && (
            <p className="text-base text-stone-600">
              {notSent ? "Everyone in your Circle has been sent their Invitation." : "No Household is in your Circle yet. One joins it when an Admin accepts your proposal."}
            </p>
          )}
          <ul aria-label="My Circle" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm empty:hidden">
            {(rows ?? []).map((h) => (
              <li key={h.id} data-testid="circle-household">
                <Link to={`/circle/${h.id}`} className="flex flex-col gap-1 px-4 py-3">
                  <span className="text-base font-medium text-stone-900">{h.name}</span>
                  <span className="text-sm text-stone-600">{SIDE_LABELS[h.default_side]} · {h.guest_count === 1 ? "1 Guest" : `${h.guest_count} Guests`}</span>
                  <Reasons reasons={h.reasons} />
                  {h.invitation_status && <StatusBadge status={h.invitation_status} />}
                  {h.bouncing_email && <BounceBadge>Email skipped</BounceBadge>}
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}

/** `/circle/<id>`. */
export function CircleHousehold({ id }: { id: string }) {
  const [view, setView] = useState<View | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "missing" | "refused">("loading");
  const access = useMyAccess();
  const canEnter = !!access?.permissions.includes("enter_rsvps");
  const canView = !!access?.permissions.includes("view_health_notes");
  const maySend = !!access?.permissions.includes("send_to_circle");
  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/circle/${id}`);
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

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/circle" className="text-sm text-rose-700">← My Circle</Link>
        <h1 className="mt-1 break-words text-2xl font-semibold text-stone-900">{view?.name ?? (state === "missing" ? "Not found" : "…")}</h1>
      </header>
      {state === "refused" && <NoPermission />}
      {state === "missing" && <p role="alert" className="text-base text-stone-700">That Household isn't in your Circle.</p>}
      {view && (
        <>
          <section aria-label="Household" className="flex flex-col gap-2">
            <Reasons reasons={view.reasons} />
            <dl className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
              <Detail term="Preferred Channel">{view.preferred_channel ? CHANNEL_LABELS[view.preferred_channel] : "Not chosen yet"}</Detail>
              <Detail term="Preferred Language">{LANGUAGE_LABELS[view.preferred_language]}</Detail>
            </dl>
          </section>
          <section aria-labelledby="guests-heading" className="flex flex-col gap-3">
            <h2 id="guests-heading" className="text-lg font-semibold text-stone-900">Guests <span className="text-sm font-normal text-stone-500">{view.guests.length}</span></h2>
            {view.guests.length === 0 ? (
              <p className="text-base text-stone-600">No Guests listed yet.</p>
            ) : (
              <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
                {view.guests.map((g) => (
                  <li key={g.id} data-testid="circle-guest" className="flex flex-col gap-2 px-4 py-3">
                    <p className="flex items-center justify-between gap-3">
                      <span className="break-words text-base font-medium text-stone-900">{g.name}</span>
                      <span className="shrink-0 text-sm text-stone-500">{SIDE_LABELS[g.side]}</span>
                    </p>
                    <HealthNoteActions guest={g} guests={view.guests} canEnter={canEnter} canView={canView} />
                  </li>
                ))}
              </ul>
            )}
          </section>
          <HouseholdContacts household={view} base={`/circle/${view.id}`} onChanged={(h) => setView(h)} />
          <HouseholdInvitations householdId={view.id} readOnly />
          <RsvpPanel householdId={view.id} />
          {maySend && <InvitationSending householdId={view.id} refreshOn={JSON.stringify(view.contacts)} />}
        </>
      )}
    </main>
  );
}

function Detail({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-3">
      <dt className="text-sm text-stone-500">{term}</dt>
      <dd className="break-words text-right text-base font-medium text-stone-900">{children}</dd>
    </div>
  );
}
