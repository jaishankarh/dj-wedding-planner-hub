import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { card, input, primary, secondary } from "./ui";

// External Links (Spec 3.2, #180): a Ceremony's Photo Album and Live Stream links. An Admin (Manage
// Invitations) sets, changes and clears them; an Inviter (Send to Circle) sees them read-only with a
// copy button. The app never opens, previews or checks an address, and never prints one into a message.

export const LINK_KINDS = [
  { kind: "photo_album", label: "Photo album" },
  { kind: "live_stream", label: "Live stream" },
] as const;
type Kind = (typeof LINK_KINDS)[number]["kind"];
type Link = { url: string; set_by: string; set_at: string } | null;
type Links = Record<Kind, Link>;

const PROBLEMS: Record<string, string> = {
  invalid_link: "Use a full address that starts with https:// and is at most 2,000 characters.",
  not_found: "That Ceremony isn't there any more.",
};
const problem = (code: string | undefined) => PROBLEMS[code ?? ""] ?? "That didn't work. Try again.";

export const mayReadLinks = (permissions: string[] | undefined) =>
  !!permissions && (permissions.includes("manage_invitations") || permissions.includes("send_to_circle"));

export function ExternalLinks({ ceremonyId, permissions }: { ceremonyId: string; permissions: string[] }) {
  const mayEdit = permissions.includes("manage_invitations");
  const [links, setLinks] = useState<Links | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);

  function take(body: { links: Links }) {
    setLinks(body.links);
    setDrafts({ photo_album: body.links.photo_album?.url ?? "", live_stream: body.links.live_stream?.url ?? "" });
  }

  useEffect(() => {
    let live = true;
    apiFetch(`/ceremonies/${ceremonyId}/external-links`)
      .then(async (response) => {
        if (live && response.ok) take(await response.json());
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [ceremonyId]);

  async function change(kind: Kind, label: string, clear: boolean) {
    const path = `/ceremonies/${ceremonyId}/external-links/${kind}`;
    const response = clear
      ? await apiFetch(path, { method: "DELETE" })
      : await apiFetch(path, { method: "PUT", body: JSON.stringify({ url: drafts[kind]?.trim() ?? "" }) });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) return setMessage({ kind: "alert", text: problem(body.error) });
    take(body);
    setMessage({ kind: "status", text: clear ? `${label} link cleared.` : `Saved. The ${label.toLowerCase()} link is ready.` });
  }

  async function copy(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text);
      setMessage({ kind: "status", text: `${label} link copied.` });
    } catch {
      setMessage({ kind: "alert", text: "Couldn't copy. Press and hold the address to copy it." });
    }
  }

  if (!links) return null;
  return (
    <div data-testid="external-links" className="flex flex-col gap-3">
      {mayEdit && <p className="text-sm text-stone-600">Anyone with an address can open it. The app never opens or checks these links.</p>}
      {LINK_KINDS.map(({ kind, label }) => {
        const link = links[kind];
        return (
          <div key={kind} data-testid={`link-${kind}`} className={card}>
            {mayEdit ? (
              <>
                <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
                  {label} link
                  <input
                    className={input}
                    type="url"
                    inputMode="url"
                    maxLength={2000}
                    placeholder="https://"
                    value={drafts[kind] ?? ""}
                    onChange={(e) => setDrafts((d) => ({ ...d, [kind]: e.target.value }))}
                  />
                </label>
                {link && <p className="text-sm text-stone-500">Set by {link.set_by}.</p>}
                <div className="flex gap-3">
                  <button type="button" aria-label={`Set ${label} link`} onClick={() => change(kind, label, false)} className={`${primary} flex-1`}>Set</button>
                  {link && <button type="button" aria-label={`Clear ${label} link`} onClick={() => change(kind, label, true)} className={`${secondary} flex-1`}>Clear</button>}
                </div>
              </>
            ) : (
              <>
                <h3 className="text-base font-medium text-stone-900">{label}</h3>
                {link ? (
                  <>
                    <p className="break-all text-sm text-stone-800">{link.url}</p>
                    <button type="button" aria-label={`Copy ${label} link`} onClick={() => copy(link.url, label)} className={secondary}>Copy</button>
                  </>
                ) : (
                  <p className="text-sm text-stone-500">No {label} link has been added.</p>
                )}
              </>
            )}
          </div>
        );
      })}
      {message && <p role={message.kind} className={message.kind === "alert" ? "text-sm text-red-700" : "rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-800"}>{message.text}</p>}
    </div>
  );
}
