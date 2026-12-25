// Opening the sender's own messaging app with the message (ADR-011); `mailto.ts` is the email one.
// A null number (outside production) leaves the sender to pick the chat.

export function whatsappLink(number: string | null, text: string): string {
  return `https://wa.me/${(number ?? "").replace(/\D/g, "")}?text=${encodeURIComponent(text)}`;
}

export function telegramLink(link: string, text: string): string {
  return `https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent(text)}`;
}

/** Signal takes no pre-filled text: this only opens the chat, after the message has been copied. */
export function signalLink(number: string | null): string | null {
  return number ? `https://signal.me/#p/${number}` : null;
}
