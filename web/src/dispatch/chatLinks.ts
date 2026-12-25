// The links that open WhatsApp, Telegram and Signal (Spec 4.4, #215). Pure. A null number (always so
// outside production) means the sender picks the chat: no number is ever put into the link.

const encode = (text: string) => encodeURIComponent(text.replace(/\r\n/g, "\n"));
const digits = (number: string) => number.replace(/\D/g, "");

/** WhatsApp click-to-chat, on a phone or WhatsApp Web. */
export function whatsappLink(number: string | null, text: string): string {
  return `https://wa.me/${number ? digits(number) : ""}?text=${encode(text)}`;
}

/** Telegram's share screen. It needs a `url`, so the Household Link goes there as well as in the text. */
export function telegramLink(url: string, text: string): string {
  return `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encode(text)}`;
}

/** Signal opened on a number. It takes no pre-filled text, so the message is copied first. */
export function signalLink(number: string | null): string | null {
  return number ? `https://signal.me/#p/+${digits(number)}` : null;
}
