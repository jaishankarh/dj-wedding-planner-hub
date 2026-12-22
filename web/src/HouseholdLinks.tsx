import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { input, label, primary, secondary } from "./householdUi";

// A Household's Magic Links (Spec 4.3, #205): the Household Link and each adult Guest's Guest Link,
// whether one is live, when it was issued and by whom. A link is shown once, in the answer that
// issues it (only its hash is stored), so it is kept here only until the next action.

type State = { live: boolean; issued_at: string | null; issued_by: { id: string; name: string } | null };
type Overview = { household: State; guests: (State & { guest_id: string; name: string; minor: boolean })[] };
type Action = "" | "reissue" | "revoke";

const PROBLEMS: Record<string, string> = {
  link_exists: "There's already a live link. Make a new one if you need it again.",
  no_live_link: "That link had already stopped.",
  minor_no_guest_link: "A child has no link of their own.",
};

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

const CONFIRM = {
  reissue: {
    ask: "Make a new link? The link in messages already sent stops working at once.",
    yes: "Yes, make a new link",
    no: "Keep the current link",
  },
  revoke: {
    ask: "Stop this link? It stops working at once: anyone who opens it sees that it doesn't work.",
    yes: "Yes, stop this link",
    no: "Keep it",
  },
};

function LinkRow({ who, guestId, state, minor, base, reload }: { who: string; guestId?: string; state: State; minor?: boolean; base: string; reload: () => Promise<void> }) {
  const [confirming, setConfirming] = useState<"reissue" | "revoke" | null>(null);
  const [link, setLink] = useState("");
  const [copied, setCopied] = useState(false);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(action: Action) {
    setProblem("");
    setLink("");
    setCopied(false);
    setBusy(true);
    try {
      const response = await apiFetch(action ? `${base}/${action}` : base, { method: "POST", body: JSON.stringify(guestId ? { guest_id: guestId } : {}) });
      const body = await response.json().catch(() => ({}));
      if (response.ok) setLink(body.link ?? "");
      else setProblem(PROBLEMS[body.error] ?? "That didn't work. Try again.");
    } catch {
      setProblem("That didn't work. Try again.");
    }
    setConfirming(null);
    await reload();
    setBusy(false);
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    } catch {
      setProblem("Couldn't copy. Press and hold the link to copy it.");
    }
  }

  return (
    <li data-testid="link-row" className="flex flex-col gap-2 px-4 py-3">
      <p className="break-words text-base font-medium text-stone-900">{who}</p>
      {minor && <p className="text-sm text-stone-600">A child: no link of their own, reached through the Household Link.</p>}
      {(!minor || state.live) && (
        <p className="text-sm text-stone-600">
          {state.live && state.issued_at ? `Live · issued ${when(state.issued_at)}${state.issued_by ? ` by ${state.issued_by.name}` : ""}` : "No live link"}
        </p>
      )}
      {link && (
        <div className="flex flex-col gap-2">
          <label className={label}>
            Link for {who}
            <input readOnly value={link} onFocus={(e) => e.target.select()} className={input} />
          </label>
          <p className="text-sm text-amber-900">Copy it now. It won't be shown again.</p>
          <button type="button" onClick={copy} className={primary}>{copied ? "Copied" : "Copy"}</button>
        </div>
      )}
      {confirming ? (
        <div className="flex flex-col gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3">
          <p className="text-sm text-stone-800">{CONFIRM[confirming].ask}</p>
          <button type="button" disabled={busy} onClick={() => send(confirming)} className={primary}>{CONFIRM[confirming].yes}</button>
          <button type="button" disabled={busy} onClick={() => setConfirming(null)} className={secondary}>{CONFIRM[confirming].no}</button>
        </div>
      ) : (
        (!minor || state.live) && (
          <div className="flex flex-wrap gap-2">
            {!minor && !state.live && (
              <button type="button" disabled={busy} aria-label={`Get link: ${who}`} onClick={() => send("")} className={secondary}>Get link</button>
            )}
            {!minor && state.live && (
              <button type="button" disabled={busy} aria-label={`New link: ${who}`} onClick={() => setConfirming("reissue")} className={secondary}>New link</button>
            )}
            {state.live && (
              <button type="button" disabled={busy} aria-label={`Stop this link: ${who}`} onClick={() => setConfirming("revoke")} className={secondary}>Stop this link</button>
            )}
          </div>
        )
      )}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </li>
  );
}

export function HouseholdLinks({ householdId }: { householdId: string }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const base = `/households/${householdId}/links`;

  const load = useCallback(async (): Promise<Overview | null> => {
    const response = await apiFetch(base);
    return response.ok ? response.json() : null;
  }, [base]);
  // A failed refresh keeps the rows: one of them may be showing a link that can't be shown again.
  const reload = useCallback(async () => {
    const found = await load().catch(() => null);
    if (found) setOverview(found);
  }, [load]);

  useEffect(() => {
    let current = true;
    load().then((found) => current && setOverview(found), () => undefined);
    return () => {
      current = false;
    };
  }, [load]);

  if (!overview?.household) return null;
  return (
    <section aria-labelledby="links-heading" className="flex flex-col gap-3">
      <h2 id="links-heading" className="text-lg font-semibold text-stone-900">Links</h2>
      <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        <LinkRow who="Household Link" state={overview.household} base={base} reload={reload} />
        {overview.guests.map((g) => (
          <LinkRow key={g.guest_id} who={g.name} guestId={g.guest_id} state={g} minor={g.minor} base={base} reload={reload} />
        ))}
      </ul>
    </section>
  );
}
