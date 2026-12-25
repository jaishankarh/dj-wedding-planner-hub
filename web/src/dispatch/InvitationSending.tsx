import { useCallback, useEffect, useState } from "react";
import { apiFetch, newRequestId } from "../api";
import { CHANNEL_LABELS, formatPhone, LANGUAGE_LABELS } from "../householdLabels";
import { primary, secondary, Select } from "../householdUi";
import { signalLink, telegramLink, whatsappLink } from "./appLinks";
import { mailtoLink } from "./mailto";
import { didNotSend, onDelivered, tapSend, type Tap } from "./outbox";
import { cancelledText, StatusBadge, type InvitationStatus } from "./status";

// Sending an Invitation personally (Spec 4.4, #214), on a Household of the Circle view or the Admin
// detail, for holders of Send to Circle: the Invitation status, "Send Invitation" (the message in the
// Household's language, then one tap into the sender's own mail app, recorded on that tap) and the
// Dispatch history. Making the message makes a new Household Link, so an earlier one stops working:
// the sheet asks first when one is live, and switching language never makes another.
//
// One adult member can also be sent their own Guest Link (spec #383, #386), by email, WhatsApp,
// Signal or Telegram, to their own Contacts only: the API lists who can be.

type Sender = { id: string; name: string };
type Member = { id: string; name: string };
type Contact =
  | { id: string; kind: "email"; value: string; mailto_address: string | null }
  | { id: string; kind: "phone"; value: string; apps: string[]; link_number: string | null };
// One way to send: a Contact and the app that reaches it.
type Way = { key: string; channel: string; contact: Contact };
type Message = {
  language: string; preferred_language: string; subject: string; text: string; message_version: string;
  ceremonies: { id: string; name: string }[]; household_link: string | null; link_live: boolean;
  contacts: Contact[]; test_mode: boolean;
  last_dispatch: { at: string; channel: string; mode: string; sender: Sender } | null;
};
type Dispatch = {
  id: string; channel: string; mode: string; sender: Sender; contact_kind: string | null; language: string; status: string; sending_account?: string | null;
  at: string; ceremonies: { id: string; name: string }[]; can_mark_not_sent: boolean;
  events?: { status: string; detail_code: string | null }[];
  member?: { id: string; name: string } | null; // whose Guest Link it carried
};
type History = { invitation_status: InvitationStatus; dispatches: Dispatch[]; members?: Member[] };

const MEMBER_PROBLEMS: Record<string, string> = {
  no_invitations: "They aren't invited to any Ceremony yet.",
  not_reachable: "They have no email address or messaging number of their own. Add one under Contacts.",
  minor_no_guest_link: "A child has no link of their own. Send to the Household instead.",
};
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

function waysOf(contacts: Contact[]): Way[] {
  return contacts.flatMap((contact) =>
    (contact.kind === "phone" ? contact.apps : ["email"]).map((channel) => ({ key: `${channel}:${contact.id}`, channel, contact })));
}

const shown = (c: Contact) => (c.kind === "phone" ? formatPhone(c.value) : c.value);

function undoneWords({ recorded, refused, waiting }: Sent): string {
  if (refused) return recorded ? "Couldn't mark it as not sent. Check the Dispatch history, or ask an Admin." : "It was never recorded, so it doesn't count as sent.";
  return recorded && !waiting ? "Marked as not sent." : "It will be marked as not sent when you're back online.";
}

type SheetProps = { householdId: string; member?: Member; onChanged: () => void; onClose: () => void; onLinkMade?: () => void };

function Sheet({ householdId, member, onChanged, onClose, onLinkMade }: SheetProps) {
  const [message, setMessage] = useState<Message | null>(null);
  const [link, setLink] = useState<string | null>(null);
  const [picked, setPicked] = useState("");
  const [copied, setCopied] = useState(false);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<Sent | null>(null);
  const [me, setMe] = useState("");
  const base = `/households/${householdId}/invitation/compose`;
  const guestId = member?.id;

  // `write` makes a new link; without it this is a preview that changes nothing.
  const load = useCallback(async (language: string | null, write: boolean): Promise<Message | null> => {
    setProblem("");
    setBusy(true);
    try {
      const asked = { ...(guestId ? { guest_id: guestId } : {}), ...(language ? { language } : {}) };
      const query = new URLSearchParams(asked).toString();
      const response = write
        ? await apiFetch(base, { method: "POST", body: JSON.stringify(asked) })
        : await apiFetch(query ? `${base}?${query}` : base);
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        setProblem((guestId ? MEMBER_PROBLEMS[body.error] : undefined) ?? PROBLEMS[body.error] ?? "That didn't work. Try again.");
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
  }, [base, guestId, onLinkMade]);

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

  const ways = message ? waysOf(message.contacts) : [];
  const way = ways.find((w) => w.key === picked) ?? ways[0];
  const chosen = way?.contact;
  const text = message && link ? message.text.replace(LINK_PLACEHOLDER, link) : message?.text ?? "";

  function tap() {
    if (!message || !way) return;
    if (sent && !sent.undone && !sent.refused) return; // opening the mail app again is the same send
    const body: Tap = {
      client_id: newRequestId(), channel: way.channel, contact_id: way.contact.id, language: message.language,
      message_version: message.message_version, ceremony_ids: message.ceremonies.map((c) => c.id),
      ...(guestId ? { guest_id: guestId } : {}),
    };
    setSent({ body, recorded: false, undone: false });
    tapSend({ owner: me, householdId, body }).then(onChanged);
  }

  // Signal takes no pre-filled text: the message is copied first, then shared or Signal opened.
  function viaSignal() {
    tap();
    setCopied(false);
    navigator.clipboard?.writeText(text).then(() => setCopied(true), () => setProblem("Couldn't copy. Press and hold the message to copy it."));
    if (navigator.share) navigator.share({ text }).catch(() => undefined); // the sender may close the sheet
    else {
      const chat = chosen?.kind === "phone" ? signalLink(chosen.link_number) : null;
      if (chat) window.open(chat, "_blank", "noopener,noreferrer");
    }
  }

  function action() {
    if (!message || !way || !link) return null;
    const app = CHANNEL_LABELS[way.channel];
    const button = `${primary} text-center`;
    if (way.contact.kind === "email") {
      return (
        <>
          <a href={mailtoLink(way.contact.mailto_address, message.subject, text)} onClick={tap} className={button}>Open in my email app</a>
          <p className="text-sm text-stone-500">Press Send in your mail app. It is recorded here when you tap.</p>
        </>
      );
    }
    if (way.channel === "signal") {
      return (
        <>
          <button type="button" onClick={viaSignal} className={button}>Copy and open Signal</button>
          <p className="text-sm text-stone-500">The message is copied. Paste it into their chat if it isn't there, then press Send. It is recorded here when you tap.</p>
          {copied && <p className="text-sm text-stone-800">Message copied.</p>}
        </>
      );
    }
    const href = way.channel === "whatsapp" ? whatsappLink(way.contact.link_number, text) : telegramLink(link, text);
    return (
      <>
        <a href={href} target="_blank" rel="noopener noreferrer" onClick={tap} className={button}>Open in {app}</a>
        <p className="text-sm text-stone-500">Press Send in {app}. It is recorded here when you tap.</p>
      </>
    );
  }

  async function undo() {
    if (!sent) return;
    await didNotSend({ owner: me, householdId, body: sent.body }, sent.id);
    setSent((s) => (s ? { ...s, undone: true } : s));
    onChanged();
  }

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      {member && <h3 className="break-words text-base font-semibold text-stone-900">For {member.name} only</h3>}
      {message?.test_mode && chosen && (chosen.kind === "phone" ? !chosen.link_number : !chosen.mailto_address) && (
        <p className="rounded-lg bg-amber-100 px-3 py-2 text-sm text-amber-900">
          {chosen.kind === "phone"
            ? "TEST: the number is left out, so a test send can't reach a stranger. Pick your own chat in the app."
            : "TEST: the address is left out, so a test send can't reach a stranger. Type your own in the mail app."}
        </p>
      )}
      {message?.last_dispatch && !sent && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Already sent by {message.last_dispatch.sender.name} on {when(message.last_dispatch.at)} by {CHANNEL_LABELS[message.last_dispatch.channel]}. You can send again.
        </p>
      )}
      {message && !link && message.link_live && (
        <>
          <p className="text-sm text-stone-700">
            {member
              ? `A new message carries a new Guest Link for ${member.name}: the link in messages already sent to them stops working.`
              : "A new message carries a new Household Link: the link in messages already sent stops working."}
          </p>
          <button type="button" disabled={busy} onClick={() => load(message.language, true)} className={primary}>Write the message</button>
        </>
      )}
      {message && chosen && link && (
        <>
          {way && ways.length > 1 ? (
            <Select text={member ? "How to send" : "Email address"} value={way.key}
              onChange={(v) => { setPicked(v); setSent(null); setCopied(false); }}
              options={Object.fromEntries(ways.map((w) => [w.key, member ? `${CHANNEL_LABELS[w.channel]} · ${shown(w.contact)}` : w.contact.value]))} />
          ) : (
            <p className="break-words text-sm text-stone-600">
              {member && way ? `By ${CHANNEL_LABELS[way.channel]} to ` : "To "}{shown(chosen)}
            </p>
          )}
          <Select text="Language of this message" value={message.language} onChange={(v) => { load(v, false); }} options={LANGUAGE_LABELS} />
          <div data-testid="message" lang={message.language} className="whitespace-pre-wrap break-words rounded-lg bg-stone-50 p-3 text-sm text-stone-800">
            <p className="font-semibold">{message.subject}</p>
            <p className="mt-2">{text}</p>
          </div>
          {action()}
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

/** `refreshOn` changes when the Household's Guests or Contacts do, so who can be sent their own link is read again. */
export function InvitationSending({ householdId, onLinkMade, refreshOn }: { householdId: string; onLinkMade?: () => void; refreshOn?: string }) {
  const [history, setHistory] = useState<History | null>(null);
  const [open, setOpen] = useState<{ member?: Member } | null>(null);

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
  }, [fetchHistory, refreshOn]);

  async function notSent(id: string) {
    await apiFetch(`/dispatches/${id}/not-sent`, { method: "POST" }).catch(() => null);
    await reload();
  }

  return (
    <section aria-labelledby="invitation-heading" className="flex flex-col gap-3">
      <h2 id="invitation-heading" className="text-lg font-semibold text-stone-900">Invitation</h2>
      {history && <StatusBadge status={history.invitation_status} />}
      {open ? (
        <Sheet key={open.member?.id ?? ""} householdId={householdId} member={open.member} onChanged={reload} onLinkMade={onLinkMade}
          onClose={() => { setOpen(null); reload(); }} />
      ) : (
        <>
          <button type="button" onClick={() => setOpen({})} className={primary}>Send Invitation</button>
          {!!history?.members?.length && (
            <div className="flex flex-col gap-2">
              <p className="text-sm text-stone-600">Or send one person their own link:</p>
              {history.members.map((member) => (
                <button key={member.id} type="button" onClick={() => setOpen({ member })} className={`${secondary} break-words`}>
                  Send to {member.name}
                </button>
              ))}
            </div>
          )}
        </>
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

