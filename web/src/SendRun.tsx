import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "./api";
import { SendSheet } from "./dispatch/InvitationSending";
import { SendRunWalker, type RunAnswer, type RunSource, type RunState } from "./dispatch/SendRunWalker";
import { INVITATION_STATUS_LABELS, type InvitationStatus } from "./dispatch/status";
import { CHANNEL_LABELS, PERSONAL_CHANNELS } from "./householdLabels";
import { card, Link, primary, Select } from "./householdUi";
import { NoPermission } from "./NoPermission";
import { useMyAccess } from "./useMyAccess";

// The Invitation Send Run (Spec 4.4, #217), at /send-run: choose what it takes in, then walk it.
// Reached from My Circle, the Households list, and Sending progress (whose `status` and
// `proposer_id` are in the address). Needs Send to Circle; the API cuts every answer to reach.

const nothing = () => undefined;

async function body(response: Response): Promise<RunAnswer> {
  const found = await response.json().catch(() => null);
  if (response.status === 409 && found?.error === "run_finished") return "finished";
  if (!response.ok || !found) return null;
  return found.run ? found : "finished";
}

// Declared here, not inside `invitationRun`: a new component type would remount the sheet, losing
// what the sender had chosen, when their Permissions arrive and the source is made again.
const InvitationCard: RunSource["Card"] = ({ item, run, onTapped, onUndone }) => (
  <SendSheet householdId={item.id} onChanged={nothing} run={{ id: run.id, channel: run.filter.channel, again: run.filter.include_sent, target: item.target, onTapped, onUndone }} />
);

function invitationRun(mayOpen: boolean, mayFix: boolean): RunSource {
  return {
    current: async () => body(await apiFetch("/send-runs/current")),
    act: async (runId, action, item) =>
      body(await apiFetch(`/send-runs/${runId}/${action}`, { method: "POST", ...(action === "skip" ? { body: JSON.stringify({ household_id: item?.id }) } : {}) })),
    Card: InvitationCard,
    row: (item) =>
      mayOpen || mayFix ? <Link to={`${mayOpen ? "/households" : "/circle"}/${item.id}`} className="font-medium text-rose-800">{item.name}</Link> : <span>{item.name}</span>,
    unreachableNote: "Give these by Hand Delivery or Post/Courier, or add an email address or app number under Contacts.",
    reasons: {
      not_reachable: "No email address, and no number marked WhatsApp, Signal or Telegram.",
      no_invitations: "Not invited to any Ceremony yet.",
    },
  };
}

type Wanted = { status: InvitationStatus["status"] | null; proposerId: string | null };

function StartForm({ wanted, onStarted }: { wanted: Wanted; onStarted: (state: RunState) => void }) {
  const [channel, setChannel] = useState("");
  const [resends, setResends] = useState(false);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const resending = wanted.status ? wanted.status !== "not_sent" && wanted.status !== "some_sent" : resends;

  async function start() {
    setBusy(true);
    setProblem("");
    try {
      const response = await apiFetch("/send-runs", {
        method: "POST",
        body: JSON.stringify({
          ...(channel ? { channel } : {}),
          ...(wanted.status ? { status: wanted.status } : { include_sent: resends }),
          ...(wanted.proposerId ? { proposer_id: wanted.proposerId } : {}),
        }),
      });
      const found = await response.json().catch(() => ({}));
      if (response.ok) return onStarted(found);
      setProblem(found.error === "nothing_to_send" ? "No Household matches. Try other choices." : "That didn't work. Try again.");
    } catch {
      setProblem("Couldn't start the run. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={card}>
      {wanted.proposerId && <p className="text-sm text-stone-700">{wanted.proposerId === "none" ? "Only Households with no Proposer." : "Only this Inviter's Households."}</p>}
      {wanted.status && <p className="text-sm text-stone-700">Only those now: {INVITATION_STATUS_LABELS[wanted.status]}.</p>}
      <Select text="Channel" value={channel} onChange={setChannel} blank="Each Household's own"
        options={Object.fromEntries(PERSONAL_CHANNELS.map((c) => [c, `Only ${CHANNEL_LABELS[c]}`]))} />
      {!wanted.status && (
        <label className="flex items-center gap-2 text-sm text-stone-700">
          <input type="checkbox" checked={resends} onChange={(e) => setResends(e.target.checked)} className="h-5 w-5 accent-rose-700" />
          Also resend to those already sent
        </label>
      )}
      {resending && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          A new message carries a new Household Link, so the link in messages already sent stops working. You are asked for each Household before it is written; Skip leaves their link as it is.
        </p>
      )}
      <button type="button" disabled={busy} onClick={start} className={primary}>Start the Send Run</button>
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </div>
  );
}

export function SendRun() {
  const [wanted, setWanted] = useState<Wanted>(() => {
    const query = new URLSearchParams(window.location.search);
    return { status: query.get("status") as Wanted["status"], proposerId: query.get("proposer_id") };
  });
  const [found, setFound] = useState<{ state: RunState | null; resumed: boolean } | null>(null);
  const [refused, setRefused] = useState(false);
  const [failed, setFailed] = useState(false);
  const permissions = useMyAccess()?.permissions ?? [];
  const mayOpen = permissions.includes("manage_households");
  const mayFix = permissions.includes("fix_contacts");
  const source = useMemo(() => invitationRun(mayOpen, mayFix), [mayOpen, mayFix]);

  useEffect(() => {
    let live = true;
    apiFetch("/send-runs/current")
      .then(async (response) => {
        if (!live) return;
        if (response.status === 403) return setRefused(true);
        if (!response.ok) return setFailed(true);
        const state = await response.json();
        setFound({ state: state.run ? state : null, resumed: true });
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/" className="text-sm text-rose-700">← Home</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Send Run</h1>
        <p className="mt-1 text-sm text-stone-500">One Household at a time, each sent from your own app.</p>
      </header>
      {refused && <NoPermission />}
      {failed && <p role="alert" className="text-sm text-rose-700">Couldn't load the Send Run. Try again.</p>}
      {found?.state && found.resumed && (wanted.status || wanted.proposerId) && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">You already have a Send Run open. Finish it to start the one you asked for.</p>
      )}
      {found && (found.state ? (
        <SendRunWalker key={found.state.run.id} initial={found.state} source={source} onStartAnother={() => setFound({ state: null, resumed: false })} />
      ) : (
        <StartForm wanted={wanted} onStarted={(state) => { setWanted({ status: null, proposerId: null }); setFound({ state, resumed: false }); }} />
      ))}
    </main>
  );
}
