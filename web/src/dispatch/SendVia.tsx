import { useState, type ReactNode } from "react";
import { CHANNEL_LABELS, formatPhone } from "../householdLabels";
import { primary, secondary, Select } from "../householdUi";
import { signalLink, telegramLink, whatsappLink } from "./chatLinks";
import { mailtoLink } from "./mailto";

// The part of sending a message personally that doesn't depend on where it came from (Spec 4.4,
// #215): which Channel and Contact, the message as it will be read, and one tap into the sender's own
// app. `onSend` is called on that tap, before the app opens; recording it is the caller's job. Key it
// by Household, so that one Household's choice never carries to the next.

export type SendContact = {
  id: string; kind: "email" | "phone"; value: string; apps: string[];
  /** What may go into a link: both are null where a test send must not reach a stranger. */
  mailto_address: string | null; link_number: string | null;
};
export type Choice = { channel: string; contactId: string };
export type Sending = {
  contacts: SendContact[]; preferred: { channel: string; contact_id: string };
  subject: string; text: string; link: string; language: string; testMode: boolean;
};

const CHANNELS = ["email", "whatsapp", "signal", "telegram"];
const reaches = (contact: SendContact, channel: string) => (channel === "email" ? contact.kind === "email" : contact.apps.includes(channel));
const shown = (contact: SendContact) => (contact.kind === "email" ? contact.value : formatPhone(contact.value));

/** A phone or tablet with a share sheet. Computer browsers have `navigator.share` too, so it alone won't do. */
function canShareOnPhone(): boolean {
  const agent = navigator.userAgent;
  const phone = /Android|iPhone|iPad|iPod/i.test(agent) || (/Macintosh/.test(agent) && navigator.maxTouchPoints > 1);
  return phone && typeof navigator.share === "function";
}

export function SendVia({ contacts, preferred, subject, text, link, language, testMode, children, onChoose, onSend }: Sending & {
  children?: ReactNode; // shown between the choice and the message, e.g. its language
  onChoose: () => void; // another Channel or Contact was picked
  onSend: (channel: string, contactId: string | null) => void;
}) {
  const [picked, setPicked] = useState<Choice>({ channel: preferred.channel, contactId: preferred.contact_id });
  const [copied, setCopied] = useState<"" | "yes" | "no">("");
  const [tapped, setTapped] = useState(false);

  const offered = CHANNELS.filter((channel) => contacts.some((c) => reaches(c, channel)));
  const channel = offered.includes(picked.channel) ? picked.channel : offered[0];
  const usable = contacts.filter((c) => reaches(c, channel));
  const contact = usable.find((c) => c.id === picked.contactId) ?? usable[0];
  const shareSheet = channel === "signal" && canShareOnPhone();
  const senderPicksChat = channel === "telegram" || shareSheet;
  const app = CHANNEL_LABELS[channel];
  // Signal has no link that only picks a chat: with no number to use there is nothing to open.
  const signal = channel === "signal" && !shareSheet ? signalLink(contact.link_number) : null;

  function choose(next: Choice) {
    setPicked(next);
    setCopied("");
    setTapped(false);
    onChoose();
  }

  // Started in the tap itself and not waited for: a browser opens another app only during the tap.
  function copy() {
    const written = navigator.clipboard?.writeText(text) ?? Promise.reject(new Error("no clipboard"));
    written.then(() => setCopied("yes"), () => setCopied("no"));
  }

  function record() {
    setTapped(true);
    onSend(channel, senderPicksChat ? null : contact.id);
  }

  function open() {
    record();
    if (channel === "whatsapp") window.open(whatsappLink(contact.link_number, text), "_blank", "noopener");
    else if (channel === "telegram") window.open(telegramLink(link, text), "_blank", "noopener");
    else {
      copy();
      if (shareSheet) navigator.share({ text }).catch(() => undefined); // closing the sheet is not an error
      else if (signal) window.open(signal, "_blank", "noopener");
    }
  }

  const forSignal = shareSheet ? "Share to Signal" : signal ? "Copy the message and open Signal" : "Copy the message for Signal";
  const button = channel === "signal" ? forSignal : `Open in ${app}`;
  const hint = {
    email: "Press Send in your mail app.",
    whatsapp: "Press Send in WhatsApp.",
    signal: shareSheet ? "Pick Signal, then their chat, and press Send. If only the chat opens, paste the message." : signal ? "Paste the message into their chat and press Send." : "Open Signal, paste the message into a chat and press Send.",
    telegram: "Pick their chat in Telegram and press Send.",
  }[channel];
  const leftOut = channel === "email" ? testMode && !contact.mailto_address : testMode;

  return (
    <>
      {leftOut && (
        <p className="rounded-lg bg-amber-100 px-3 py-2 text-sm text-amber-900">
          TEST: the {channel === "email" ? "address" : "number"} is left out, so a test send can't reach a stranger.{" "}
          {channel === "email" ? "Type your own in the mail app." : "Pick your own chat in the app."}
        </p>
      )}
      <Select text="Channel" value={channel} onChange={(v) => choose({ channel: v, contactId: picked.contactId })}
        options={Object.fromEntries(offered.map((c) => [c, CHANNEL_LABELS[c]]))} />
      {senderPicksChat ? (
        <p className="break-words text-sm text-stone-600">On {app}: {usable.map(shown).join(", ")}</p>
      ) : usable.length > 1 ? (
        <Select text={channel === "email" ? "Email address" : "Phone number"} value={contact.id} onChange={(v) => choose({ channel, contactId: v })}
          options={Object.fromEntries(usable.map((c) => [c.id, shown(c)]))} />
      ) : (
        <p className="break-words text-sm text-stone-600">To {shown(contact)}</p>
      )}
      {children}
      <div data-testid="message" lang={language} className="whitespace-pre-wrap break-words rounded-lg bg-stone-50 p-3 text-sm text-stone-800">
        {channel === "email" && <p className="mb-2 font-semibold">{subject}</p>}
        <p>{text}</p>
      </div>
      {channel === "email" ? (
        <a href={mailtoLink(contact.mailto_address, subject, text)} onClick={record} className={`${primary} text-center`}>Open in my email app</a>
      ) : (
        <button type="button" onClick={open} className={primary}>{button}</button>
      )}
      <p className="text-sm text-stone-500">{hint} It is recorded here when you tap.</p>
      {copied === "yes" && <p role="note" className="text-sm text-stone-800">Message copied. Paste it into the chat.</p>}
      {copied === "no" && <p role="note" className="text-sm text-rose-700">Couldn't copy the message. Press and hold it above to copy it.</p>}
      {tapped && <button type="button" onClick={copy} className={secondary}>Copy the message</button>}
    </>
  );
}
