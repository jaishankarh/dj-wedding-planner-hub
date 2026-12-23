// The `mailto:` link that opens the sender's own mail app (Spec 4.4, #214). Pure: RFC 6068, so
// spaces are %20 (never +), line breaks CRLF and every script percent-encoded as UTF-8.

const encode = (text: string) => encodeURIComponent(text.replace(/\r?\n/g, "\r\n"));

export function mailtoLink(address: string | null, subject: string, body: string): string {
  const to = address ? encodeURIComponent(address).replace(/%40/g, "@") : "";
  return `mailto:${to}?subject=${encode(subject)}&body=${encode(body)}`;
}
