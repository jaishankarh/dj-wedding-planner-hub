import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { Page, card, primary } from "./ui";

// Settings → Email (Super Admin): where the app's email goes out from. The API decides what can be
// chosen and records every change in the settings history; this screen shows readiness and asks.

type Account = { id: "wedding_domain" | "gmail"; label: string; ready: boolean; state?: string; address?: string | null };
type Overview = { account: Account["id"]; accounts: Account[] };

const PROBLEMS: Record<string, string> = {
  gmail_not_connected: "The Gmail account isn't connected, so it can't be chosen yet.",
  unknown_sending_account: "That isn't one of the Sending Accounts.",
};

const WHAT: Record<Account["id"], string> = {
  wedding_domain:
    "Email from the wedding's own domain through Amazon SES in Mumbai. One address for each kind of email, with delivery and bounce status.",
  gmail:
    "Email from one Gmail address, for all kinds of email. There is no delivery or bounce status, and replies land in that Gmail inbox.",
};

function readiness(a: Account): string {
  if (a.id === "wedding_domain") return a.ready ? "Ready" : "Not set up yet";
  if (a.state === "connected") return a.ready ? `Connected as ${a.address}` : "Connected, but not available here yet";
  if (a.state === "grant_refused") return "Google refused the grant. Reconnect it.";
  return "Not connected";
}

export function SendingAccountSettings() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [denied, setDenied] = useState(false);
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);

  const load = useCallback(async () => {
    const r = await apiFetch("/settings/sending-account");
    if (r.status === 403) return setDenied(true);
    if (r.ok) setOverview(await r.json());
  }, []);

  useEffect(() => {
    let live = true;
    apiFetch("/settings/sending-account")
      .then(async (r) => {
        if (!live) return;
        if (r.status === 403) setDenied(true);
        else if (r.ok) setOverview(await r.json());
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  async function choose(id: Account["id"]) {
    const r = await apiFetch("/settings/sending-account", { method: "PUT", body: JSON.stringify({ account: id }) });
    if (r.ok) {
      setMessage({ kind: "status", text: "Saved. Emails sent from now on go out from this account." });
      await load();
    } else {
      const code = (await r.json().catch(() => ({}))).error as string | undefined;
      setMessage({ kind: "alert", text: (code && PROBLEMS[code]) || "That didn't work. Try again." });
    }
  }

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  return (
    <Page eyebrow="Settings" title="Email" back={{ to: "/settings", label: "Settings" }}>
      <p className="text-base text-stone-600">
        The Sending Account is where every email the app sends goes out from: sign-in codes, welcome emails and, later, invitations. A change applies to emails sent after it. Every change is kept in the settings history.
      </p>
      {message && <p role={message.kind} className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-800">{message.text}</p>}
      <ul aria-label="Sending Accounts" className="flex flex-col gap-3">
        {(overview?.accounts ?? []).map((a) => {
          const chosen = overview?.account === a.id;
          return (
            <li key={a.id} data-testid={`account-${a.id}`} className={card}>
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-lg font-semibold text-stone-900">{a.label}</h2>
                {chosen && <span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">In use</span>}
              </div>
              <p className="text-sm text-stone-600">{WHAT[a.id]}</p>
              <p data-testid={`readiness-${a.id}`} className={`text-sm font-medium ${a.ready ? "text-emerald-800" : "text-amber-900"}`}>{readiness(a)}</p>
              {!chosen && (
                <button type="button" disabled={!a.ready} onClick={() => void choose(a.id)} className={primary}>
                  Use the {a.label}
                </button>
              )}
              {!chosen && a.id === "gmail" && !a.ready && (
                <p className="text-sm text-stone-500">The Gmail account can't be chosen until it is connected.</p>
              )}
            </li>
          );
        })}
      </ul>
    </Page>
  );
}
