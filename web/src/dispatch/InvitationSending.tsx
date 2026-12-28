import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch, newRequestId } from "../api";
import { CHANNEL_LABELS, LANGUAGE_LABELS } from "../householdLabels";
import { primary, secondary, Select } from "../householdUi";
import { didNotSend, onDelivered, tapSend, type Result, type Tap } from "./outbox";
import { SendVia, type SendContact, type Sending, type SentAsset } from "./SendVia";
import type { SendCard } from "./useCardFiles";
import { cancelledText, StatusBadge, type InvitationStatus } from "./status";

// Sending an Invitation personally (Spec 4.4, #214), on a Household of the Circle view or the Admin
// detail, for holders of Send to Circle: the Invitation status, "Send Invitation" (the message in the
// Household's language, then one tap into the sender's own app, recorded on that tap) and the
// Dispatch history. The Channel, Contact and one-tap part is SendVia (#215). Making the message makes a
// new Household Link, so an earlier one stops working:
// the sheet asks first when one is live, and switching language never makes another.
//
// One adult Guest can also be sent their own Guest Link (spec #383, #386): the same sheet, with their
// Ceremonies and their own Contacts only, one of which every record names. The API lists who can be.

type Sender = { id: string; name: string };
type Guest = { id: string; name: string };
type Message = {
  language: string; preferred_language: string; subject: string; text: string; message_version: string;
  ceremonies: { id: string; name: string }[]; household_link: string | null; link_live: boolean;
  contacts: SendContact[]; preferred: Sending["preferred"]; test_mode: boolean;
  assets: SendCard[]; text_without_cards: string; missing_cards: string[]; send_each_ceremony_asset: boolean;
  last_dispatch: { at: string; channel: string; mode: string; sender: Sender } | null;
  /** Whose link this is (null: the Household Link). */
  guest?: Guest | null;
  /** Who is still to be sent theirs, when only some of the Household have been. */
  remaining?: { guest: Guest | null }[];
};
type Dispatch = {
  id: string; channel: string; mode: string; sender: Sender; contact_kind: string | null; language: string; status: string; sending_account?: string | null;
  at: string; ceremonies: { id: string; name: string }[]; can_mark_not_sent: boolean;
  events?: { status: string; detail_code: string | null }[];
  assets?: SentAsset[];
  guest?: { id: string; name: string } | null; // whose Guest Link it carried
};
type History = { invitation_status: InvitationStatus; dispatches: Dispatch[]; send_each_ceremony_asset: boolean; guests?: Guest[] };

const GUEST_PROBLEMS: Record<string, string> = {
  no_invitations: "They aren't invited to any Ceremony yet.",
  not_reachable: "They have no email address or messaging number of their own. Add one under Contacts.",
  minor_no_guest_link: "A child has no link of their own. Send to the Household instead.",
};
/** The API's name for one of those still to send. */
const targetOf = (guest: Guest | null | undefined) => guest?.id ?? "household";
const FAMILY_TARGET = "The family's own address or number";
const PROBLEMS: Record<string, string> = {
  no_invitations: "This Household isn't invited to any Ceremony yet.",
  not_reachable: "This Household can't be messaged: it has no email address and no phone marked WhatsApp, Signal or Telegram. Use Hand Delivery or Post/Courier, or add one under Contacts.",
  link_exists: "Someone else was making a link just then. Try again.",
  already_reached: "That has been sent since. Close this and open it again.",
};
const OFFLINE = "Couldn't get the message. Check your connection and try again.";
const STATUS_WORDS: Record<string, string> = {
  opened: "Opened in the sender's app", not_sent: "Not sent", queued: "Queued", handed_over: "Handed over", delivered: "Delivered",
  bounced: "Bounced", complained: "Complained", failed: "Failed", cancelled: "Cancelled",
};
const LINK_PLACEHOLDER = "{household_link}";

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

type Sent = { body: Tap; recorded: boolean; id?: string; refused?: boolean; waiting?: boolean; undone: boolean };

/** Whether two taps would send the same thing by the same way. */
function sameContent(a: Tap, b: Tap): boolean {
  const content = (t: Tap) => JSON.stringify([t.guest_id, t.channel, t.contact_id, t.language, t.message_version, t.ceremony_ids, t.assets]);
  return content(a) === content(b);
}

function statusLine(d: Dispatch): string {
  if (d.status === "cancelled") return cancelledText(d.events?.find((e) => e.status === "cancelled")?.detail_code, !!d.guest);
  if (d.sending_account === "gmail" && d.status === "handed_over") return "Handed over to Gmail (no delivery status)";
  return STATUS_WORDS[d.status] ?? d.status;
}

function cardLine(assets: SentAsset[]): string {
  const counted = (how: SentAsset["how"], word: string) => {
    const n = assets.filter((a) => a.how === how).length;
    return n ? `${n === 1 ? "1 card" : `${n} cards`} ${word}` : "";
  };
  return [counted("attached", "attached"), counted("linked", "linked")].filter(Boolean).join(", ");
}

/** "Send each Ceremony's card separately", kept on the Household. */
function EachSwitch({ householdId, checked, onSaved, onProblem }: { householdId: string; checked: boolean; onSaved: () => Promise<unknown>; onProblem: (text: string) => void }) {
  const [saving, setSaving] = useState<boolean | null>(null); // the value being saved, shown meanwhile
  async function change(on: boolean) {
    setSaving(on);
    onProblem("");
    const response = await apiFetch(`/households/${householdId}/invitation/cards`, {
      method: "PUT", body: JSON.stringify({ send_each_ceremony_asset: on }),
    }).catch(() => null);
    if (response?.ok) await onSaved();
    else onProblem("Couldn't save that. Check your connection and try again.");
    setSaving(null);
  }
  return (
    <label className="flex min-h-11 items-center gap-3 text-sm text-stone-800">
      <input type="checkbox" className="h-5 w-5" checked={saving ?? checked} disabled={saving !== null} onChange={(e) => change(e.target.checked)} />
      Send each Ceremony's card separately
    </label>
  );
}

function sentTo(d: Dispatch): string {
  if (!d.contact_kind) return "";
  const what = d.contact_kind === "email" ? "email address" : "phone";
  return d.guest ? ` · to ${d.guest.name}'s ${what} (their Guest Link)` : ` · to their ${what}`;
}

function undoneWords({ recorded, refused, waiting }: Sent): string {
  if (refused) return recorded ? "Couldn't mark it as not sent. Check the Dispatch history, or ask an Admin." : "It was never recorded, so it doesn't count as sent.";
  return recorded && !waiting ? "Marked as not sent." : "It will be marked as not sent when you're back online.";
}

/** What a Send Run (#217) adds to the sheet: the run each tap belongs to, and hearing of it. */
export type InRun = {
  id: string;
  /** A one-Channel run suggests this Channel. */
  channel: string | null;
  /** The run resends to those already sent, so the message is for the whole Household. */
  again?: boolean;
  /** When only some of the Household have been sent: whom the run is for now. */
  target?: string | null;
  onTapped: (body: Tap, owner: string, delivery: Promise<Result>) => void;
  /** A tap is being taken back; `delivery` settles once the API has been told (or can't be). */
  onUndone: (delivery: Promise<unknown>) => void;
};

/** The sheet for the whole Household, or with `guest` for that one adult's own Guest Link (spec #383). */
export function SendSheet({ householdId, guest, onChanged, onClose, onLinkMade, run }: {
  householdId: string; guest?: Guest; onChanged: () => void; onClose?: () => void; onLinkMade?: () => void; run?: InRun;
}) {
  const [message, setMessage] = useState<Message | null>(null);
  const [link, setLink] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<Sent | null>(null);
  const [me, setMe] = useState("");
  const [again, setAgain] = useState(!!run?.again);
  const target = useRef<string | null>(run?.target ?? null); // which of those still to send this sheet is for
  const tapped = useRef<string[]>([]); // this sheet's own sends, so it can still read that message
  const base = `/households/${householdId}/invitation/compose`;
  const guestId = guest?.id;

  // `write` makes a new link; without it this is a preview that changes nothing.
  const load = useCallback(async (language: string | null, write: boolean): Promise<Message | null> => {
    setProblem("");
    setBusy(true);
    try {
      const asked = {
        ...(guestId ? { guest_id: guestId } : {}), ...(language ? { language } : {}),
        ...(again && !guestId ? { again: "true" } : {}), ...(target.current ? { target: target.current } : {}),
        ...(target.current && tapped.current.length ? { after: tapped.current.join(",") } : {}),
      };
      const query = new URLSearchParams(asked).toString();
      const response = write
        ? await apiFetch(base, { method: "POST", body: JSON.stringify(asked) })
        : await apiFetch(query ? `${base}?${query}` : base);
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        setProblem((guestId ? GUEST_PROBLEMS[body.error] : undefined) ?? PROBLEMS[body.error] ?? "That didn't work. Try again.");
        return null;
      }
      setMessage(body);
      target.current = body.remaining?.length ? targetOf(body.guest) : null;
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
  }, [base, guestId, again, onLinkMade]);

  useEffect(() => {
    (async () => {
      const who = await apiFetch("/auth/me").catch(() => null);
      if (who?.ok) setMe((await who.json()).id);
      const preview = await load(null, false);
      if (preview && !preview.link_live) await load(preview.language, true);
    })().catch(() => undefined);
  }, [load]);

  /** Start over for someone else: nothing of the message shown before is kept. */
  function startOver() {
    tapped.current = [];
    setMessage(null);
    setLink(null);
    setSent(null);
  }

  async function choose(wanted: string) {
    target.current = wanted;
    startOver();
    const preview = await load(null, false);
    if (preview && !preview.link_live) await load(preview.language, true);
  }

  function sendToAll() {
    target.current = null;
    startOver();
    setAgain(true); // `load` changes, so the message is read again
  }

  // How the tap ended, whether it went now or with a later flush.
  useEffect(() => onDelivered((clientId, result) => {
    setSent((s) => (s?.body.client_id === clientId
      ? { ...s, recorded: result.recorded, id: result.id ?? s.id, refused: result.refused, waiting: result.waiting }
      : s));
  }), []);

  const wanted = run?.channel;
  const suggested = wanted ? message?.contacts.find((c) => (wanted === "email" ? c.kind === "email" : c.apps.includes(wanted))) : undefined;
  const filled = (words: string) => (link ? words.replace(LINK_PLACEHOLDER, link) : words);
  const text = message ? filled(message.text) : "";

  /** Records the tap; returns how to take that record back, or nothing if it isn't a new send. */
  function tap(channel: string, contactId: string | null, assets: SentAsset[]) {
    if (!message) return;
    const body: Tap = {
      client_id: newRequestId(), channel, contact_id: contactId, language: message.language,
      message_version: message.message_version, ceremony_ids: message.ceremonies.map((c) => c.id), assets,
      ...(message.guest?.id ?? guestId ? { guest_id: message.guest?.id ?? guestId } : {}),
      ...(run ? { send_run_id: run.id } : {}),
    };
    if (sent && !sent.undone && !sent.refused && sameContent(sent.body, body)) return; // opening the app again is the same send
    setSent({ body, recorded: false, undone: false });
    if (target.current) tapped.current.push(body.client_id);
    const delivery = tapSend({ owner: me, householdId, body });
    run?.onTapped(body, me, delivery);
    delivery.then(onChanged);
    return () => void takeBack(body).catch(() => undefined);
  }

  async function takeBack(body: Tap, id?: string) {
    const delivery = didNotSend({ owner: me, householdId, body }, id);
    run?.onUndone(delivery);
    await delivery;
    setSent((s) => (s?.body.client_id === body.client_id ? { ...s, undone: true } : s));
    onChanged();
  }

  const remaining = message?.remaining ?? [];
  const one = guest ?? message?.guest;

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      {remaining.length > 0 && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">Some of this Household have been sent. Only those still to send are offered.</p>
      )}
      {one && <h3 className="break-words text-base font-semibold text-stone-900">For {one.name} only</h3>}
      {remaining.length > 0 && !one && <h3 className="text-base font-semibold text-stone-900">{FAMILY_TARGET}</h3>}
      {remaining.length > 1 && (
        <div className="flex flex-col gap-2">
          <p className="text-sm text-stone-600">Also still to send:</p>
          {remaining.filter((t) => targetOf(t.guest) !== targetOf(message?.guest)).map((t) => (
            <button key={targetOf(t.guest)} type="button" disabled={busy} onClick={() => choose(targetOf(t.guest))} className={`${secondary} break-words`}>
              {t.guest?.name ?? FAMILY_TARGET}
            </button>
          ))}
        </div>
      )}
      {message?.last_dispatch && !sent && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Already sent by {message.last_dispatch.sender.name} on {when(message.last_dispatch.at)} by {CHANNEL_LABELS[message.last_dispatch.channel]}. You can send again.
        </p>
      )}
      {message && (
        <EachSwitch
          householdId={householdId} checked={message.send_each_ceremony_asset} onProblem={setProblem}
          onSaved={() => load(message.language, false)}
        />
      )}
      {message && !link && message.link_live && (
        <>
          <p className="text-sm text-stone-700">
            {one
              ? `A new message carries a new Guest Link for ${one.name}: the link in messages already sent to them stops working.`
              : "A new message carries a new Household Link: the link in messages already sent stops working."}
          </p>
          <button type="button" disabled={busy} onClick={() => load(message.language, true)} className={primary}>Write the message</button>
        </>
      )}
      {message && link && (
        <SendVia
          contacts={message.contacts} preferred={suggested ? { channel: wanted!, contact_id: suggested.id } : message.preferred} subject={message.subject} text={text} link={link}
          cards={message.assets} bareText={filled(message.text_without_cards)} missingCards={message.missing_cards}
          language={message.language} testMode={message.test_mode} onSend={tap} ownContact={!!one}
        >
          <Select text="Language of this message" value={message.language} onChange={(v) => { load(v, false); }} options={LANGUAGE_LABELS} />
        </SendVia>
      )}
      {sent && !sent.undone && (
        <>
          <p role="status" className="text-sm text-stone-800">
            {sent.recorded ? "Recorded as sent (Personal, not confirmable)." : sent.refused ? "This send couldn't be recorded, so it doesn't count as sent." : "Not recorded yet. It will be recorded when you're back online."}
          </p>
          {(sent.recorded || !sent.refused) && <button type="button" onClick={() => takeBack(sent.body, sent.id)} className={secondary}>I didn't send it</button>}
        </>
      )}
      {sent?.undone && <p role="status" className="text-sm text-stone-800">{undoneWords(sent)}</p>}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
      {remaining.length > 0 && !run && (
        <button type="button" disabled={busy} onClick={sendToAll} className={secondary}>Send again to the whole Household instead</button>
      )}
      {onClose && <button type="button" onClick={onClose} className={secondary}>Close</button>}
    </div>
  );
}

/** `refreshOn` changes when the Household's Guests or Contacts do, so who can be sent their own link is read again. */
export function InvitationSending({ householdId, onLinkMade, refreshOn }: { householdId: string; onLinkMade?: () => void; refreshOn?: string }) {
  const [history, setHistory] = useState<History | null>(null);
  const [open, setOpen] = useState<{ guest?: Guest } | null>(null);
  const [problem, setProblem] = useState("");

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
        <SendSheet key={open.guest?.id ?? ""} householdId={householdId} guest={open.guest} onChanged={reload} onLinkMade={onLinkMade}
          onClose={() => { setOpen(null); reload(); }} />
      ) : (
        <>
          {history && (
            <EachSwitch householdId={householdId} checked={history.send_each_ceremony_asset} onSaved={reload} onProblem={setProblem} />
          )}
          {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
          <button type="button" onClick={() => setOpen({})} className={primary}>Send Invitation</button>
          {!!history?.guests?.length && (
            <div className="flex flex-col gap-2">
              <p className="text-sm text-stone-600">Or send one Guest their own link:</p>
              {history.guests.map((guest) => (
                <button key={guest.id} type="button" onClick={() => setOpen({ guest })} className={`${secondary} break-words`}>
                  Send to {guest.name}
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
                {d.assets && d.assets.length > 0 && <span>{cardLine(d.assets)}</span>}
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

