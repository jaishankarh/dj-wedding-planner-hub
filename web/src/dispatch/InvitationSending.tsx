import { useCallback, useEffect, useState } from "react";
import { apiFetch, newRequestId } from "../api";
import { CHANNEL_LABELS, LANGUAGE_LABELS } from "../householdLabels";
import { primary, secondary, Select } from "../householdUi";
import { mailtoLink } from "./mailto";
import { didNotSend, onDelivered, tapSend, type Tap } from "./outbox";
import { cancelledText, StatusBadge, type InvitationStatus } from "./status";

// Sending an Invitation personally (Spec 4.4, #214), on a Household of the Circle view or the Admin
// detail, for holders of Send to Circle: the Invitation status, "Send Invitation" (the message in the
// Household's language, then one tap into the sender's own mail app, recorded on that tap) and the
// Dispatch history. Making the message makes a new Household Link, so an earlier one stops working:
// the sheet asks first when one is live, and switching language never makes another.

type Sender = { id: string; name: string };
type Message = {
  language: string; preferred_language: string; subject: string; text: string; message_version: string;
  ceremonies: { id: string; name: string }[]; household_link: string | null; link_live: boolean;
  contacts: { id: string; value: string; mailto_address: string | null }[]; test_mode: boolean;
  last_dispatch: { at: string; channel: string; mode: string; sender: Sender } | null;
};
type Dispatch = {
  id: string; channel: string; mode: string; sender: Sender; contact_kind: string | null; language: string; status: string; sending_account?: string | null;
  at: string; ceremonies: { id: string; name: string }[]; can_mark_not_sent: boolean;
  events?: { status: string; detail_code: string | null }[];
  member?: { id: string; name: string } | null; // whose Guest Link it carried
};
type History = { invitation_status: InvitationStatus; dispatches: Dispatch[] };

const PROBLEMS: Record<string, string> = {
  no_invitations: "This Household isn't invited to any Ceremony yet.",
  not_reachable: "There's no email address for this Household. Add one under Contacts, or use Hand Delivery or Post/Courier.",
  link_exists: "Someone else was making a link just then. Try again.",
};
const OFFLINE = "Couldn't get the message. Check your connection and try again.";
const STATUS_WORDS: Record<string, string> = {
  opened: "Opened in the sender's app", not_sent: "Not sent", queued: "Queued", handed_over: "Handed over", delivered: "Delivered",
  bounced: "Bounced", complained: "Complained", failed: "Failed", cancelled: "Cancelled",
};
const LINK_PLACEHOLDER = "{household_link}";

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

type Sent = { body: Tap; recorded: boolean; id?: string; refused?: boolean; waiting?: boolean; undone: boolean };

function statusLine(d: Dispatch): string {
  if (d.status === "cancelled") return cancelledText(d.events?.find((e) => e.status === "cancelled")?.detail_code, !!d.member);
  if (d.sending_account === "gmail" && d.status === "handed_over") return "Handed over to Gmail (no delivery status)";
  return STATUS_WORDS[d.status] ?? d.status;
}

function sentTo(d: Dispatch): string {
  if (!d.contact_kind) return "";
  const what = d.contact_kind === "email" ? "email address" : "phone";
  return d.member ? ` · to ${d.member.name}'s ${what} (their Guest Link)` : ` · to their ${what}`;
}

function undoneWords({ recorded, refused, waiting }: Sent): string {
  if (refused) return recorded ? "Couldn't mark it as not sent. Check the Dispatch history, or ask an Admin." : "It was never recorded, so it doesn't count as sent.";
  return recorded && !waiting ? "Marked as not sent." : "It will be marked as not sent when you're back online.";
}

function Sheet({ householdId, onChanged, onClose, onLinkMade }: { householdId: string; onChanged: () => void; onClose: () => void; onLinkMade?: () => void }) {
  const [message, setMessage] = useState<Message | null>(null);
  const [link, setLink] = useState<string | null>(null);
  const [contact, setContact] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<Sent | null>(null);
  const [me, setMe] = useState("");
  const base = `/households/${householdId}/invitation/compose`;

  // `write` makes a new link; without it this is a preview that changes nothing.
  const load = useCallback(async (language: string | null, write: boolean): Promise<Message | null> => {
    setProblem("");
    setBusy(true);
    try {
      const response = write
        ? await apiFetch(base, { method: "POST", body: JSON.stringify(language ? { language } : {}) })
        : await apiFetch(language ? `${base}?language=${language}` : base);
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        setProblem(PROBLEMS[body.error] ?? "That didn't work. Try again.");
        return null;
      }
      setMessage(body);
      setSent(null);
      if (body.household_link) {
        setLink(body.household_link);
        onLinkMade?.();
      }
      return body;
    } catch {
      setProblem(OFFLINE);
      return null;
    } finally {
      setBusy(false);
    }
  }, [base, onLinkMade]);

  useEffect(() => {
    (async () => {
      const who = await apiFetch("/auth/me").catch(() => null);
      if (who?.ok) setMe((await who.json()).id);
      const preview = await load(null, false);
      if (preview && !preview.link_live) await load(preview.language, true);
    })().catch(() => undefined);
  }, [load]);

  // How the tap ended, whether it went now or with a later flush.
  useEffect(() => onDelivered((clientId, result) => {
    setSent((s) => (s?.body.client_id === clientId
      ? { ...s, recorded: result.recorded, id: result.id ?? s.id, refused: result.refused, waiting: result.waiting }
      : s));
  }), []);

  const chosen = message?.contacts.find((c) => c.id === contact) ?? message?.contacts[0];
  const text = message && link ? message.text.replace(LINK_PLACEHOLDER, link) : message?.text ?? "";

  function tap() {
    if (!message || !chosen) return;
    if (sent && !sent.undone && !sent.refused) return; // opening the mail app again is the same send
    const body: Tap = {
      client_id: newRequestId(), channel: "email", contact_id: chosen.id, language: message.language,
      message_version: message.message_version, ceremony_ids: message.ceremonies.map((c) => c.id),
    };
    setSent({ body, recorded: false, undone: false });
    tapSend({ owner: me, householdId, body }).then(onChanged);
  }

  async function undo() {
    if (!sent) return;
    await didNotSend({ owner: me, householdId, body: sent.body }, sent.id);
    setSent((s) => (s ? { ...s, undone: true } : s));
    onChanged();
  }

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      {message?.test_mode && chosen && !chosen.mailto_address && (
        <p className="rounded-lg bg-amber-100 px-3 py-2 text-sm text-amber-900">TEST: the address is left out, so a test send can't reach a stranger. Type your own in the mail app.</p>
      )}
      {message?.last_dispatch && !sent && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Already sent by {message.last_dispatch.sender.name} on {when(message.last_dispatch.at)} by {CHANNEL_LABELS[message.last_dispatch.channel]}. You can send again.
        </p>
      )}
      {message && !link && message.link_live && (
        <>
          <p className="text-sm text-stone-700">A new message carries a new Household Link: the link in messages already sent stops working.</p>
          <button type="button" disabled={busy} onClick={() => load(message.language, true)} className={primary}>Write the message</button>
        </>
      )}
      {message && chosen && link && (
        <>
          {message.contacts.length > 1 ? (
            <Select text="Email address" value={chosen.id} onChange={(v) => { setContact(v); setSent(null); }}
              options={Object.fromEntries(message.contacts.map((c) => [c.id, c.value]))} />
          ) : (
            <p className="break-words text-sm text-stone-600">To {chosen.value}</p>
          )}
          <Select text="Language of this message" value={message.language} onChange={(v) => { load(v, false); }} options={LANGUAGE_LABELS} />
          <div data-testid="message" lang={message.language} className="whitespace-pre-wrap break-words rounded-lg bg-stone-50 p-3 text-sm text-stone-800">
            <p className="font-semibold">{message.subject}</p>
            <p className="mt-2">{text}</p>
          </div>
          <a href={mailtoLink(chosen.mailto_address, message.subject, text)} onClick={tap} className={`${primary} text-center`}>Open in my email app</a>
          <p className="text-sm text-stone-500">Press Send in your mail app. It is recorded here when you tap.</p>
        </>
      )}
      {sent && !sent.undone && (
        <>
          <p role="status" className="text-sm text-stone-800">
            {sent.recorded ? "Recorded as sent (Personal, not confirmable)." : sent.refused ? "This send couldn't be recorded, so it doesn't count as sent." : "Not recorded yet. It will be recorded when you're back online."}
          </p>
          {(sent.recorded || !sent.refused) && <button type="button" onClick={undo} className={secondary}>I didn't send it</button>}
        </>
      )}
      {sent?.undone && <p role="status" className="text-sm text-stone-800">{undoneWords(sent)}</p>}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
      <button type="button" onClick={onClose} className={secondary}>Close</button>
    </div>
  );
}

export function InvitationSending({ householdId, onLinkMade }: { householdId: string; onLinkMade?: () => void }) {
  const [history, setHistory] = useState<History | null>(null);
  const [open, setOpen] = useState(false);

  const fetchHistory = useCallback(async (): Promise<History | null> => {
    const response = await apiFetch(`/households/${householdId}/dispatches`).catch(() => null);
    const body = response?.ok ? await response.json().catch(() => null) : null;
    return body?.dispatches ? body : null;
  }, [householdId]);
  const reload = useCallback(async () => {
    const found = await fetchHistory();
    if (found) setHistory(found);
  }, [fetchHistory]);
  useEffect(() => {
    let live = true;
    fetchHistory().then((found) => live && found && setHistory(found), () => undefined);
    return () => {
      live = false;
    };
  }, [fetchHistory]);

  async function notSent(id: string) {
    await apiFetch(`/dispatches/${id}/not-sent`, { method: "POST" }).catch(() => null);
    await reload();
  }

  return (
    <section aria-labelledby="invitation-heading" className="flex flex-col gap-3">
      <h2 id="invitation-heading" className="text-lg font-semibold text-stone-900">Invitation</h2>
      {history && <StatusBadge status={history.invitation_status} />}
      {open ? (
        <Sheet householdId={householdId} onChanged={reload} onLinkMade={onLinkMade} onClose={() => { setOpen(false); reload(); }} />
      ) : (
        <button type="button" onClick={() => setOpen(true)} className={primary}>Send Invitation</button>
      )}
      {!open && history && history.dispatches.length > 0 && (
        <>
          <h3 className="text-base font-semibold text-stone-900">Dispatch history</h3>
          <ul aria-label="Dispatch history" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
            {history.dispatches.map((d) => (
              <li key={d.id} data-testid="dispatch" className="flex flex-col gap-1 px-4 py-3 text-sm text-stone-700">
                <span className="font-medium text-stone-900">
                  {CHANNEL_LABELS[d.channel]} · {d.mode === "bulk" ? "Bulk" : "Personal"} · by {d.sender.name}
                </span>
                <span>{when(d.at)}{sentTo(d)} · {LANGUAGE_LABELS[d.language]}</span>
                <span>{d.ceremonies.map((c) => c.name).join(", ")}</span>
                <span>{statusLine(d)}</span>
                {d.can_mark_not_sent && (
                  <button type="button" onClick={() => notSent(d.id)} className="self-start font-medium text-rose-700">I didn't send it</button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

