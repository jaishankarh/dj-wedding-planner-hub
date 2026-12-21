import { useCallback, useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { leaveFor } from "./redirect";
import { Page, card, input, primary, secondary } from "./ui";

// Settings → Email (Super Admin): where the app's email goes out from. The API decides what can be
// chosen and records every change in the settings history; this screen shows readiness and asks.

type Account = { id: "wedding_domain" | "gmail"; label: string; ready: boolean; state?: string; address?: string | null; can_connect?: boolean };
type Overview = { account: Account["id"]; daily_budget: number; accounts: Account[] };
type Summary = {
  account: Account["id"]; grant_state: string; daily_budget: number; used_24h: number; waiting: number;
  oldest_queued_at: string | null; going_next_24h: number; expected_empty_at: string | null;
};

const PROBLEMS: Record<string, string> = {
  gmail_not_connected: "The Gmail account isn't connected, so it can't be chosen yet.",
  unknown_sending_account: "That isn't one of the Sending Accounts.",
  gmail_not_configured: "Gmail can't be connected here yet: the Google sign-in setup (an OAuth client) hasn't been done for this stack.",
  invalid_request: "That doesn't look like an email address.",
  invalid_daily_budget: "The daily budget is a whole number from 1 to 2000.",
};

// What Google's return says, from the address Settings is opened at after Connect Gmail (?gmail=...).
const RETURNS: Record<string, { kind: "status" | "alert"; text: string }> = {
  connected: { kind: "status", text: "Gmail is connected. Choose it below when you want email to go out from it." },
  denied: { kind: "alert", text: "You didn't give Google permission, so nothing changed. Connect Gmail again when you're ready." },
  refused: { kind: "alert", text: "Google refused the connection. Try Connect Gmail again; if it keeps happening, see \"Gmail grant refused\" in the runbook." },
  invalid_state: { kind: "alert", text: "That connection attempt expired or wasn't started here. Start Connect Gmail again." },
};

function when(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "none";
}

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
  const [summary, setSummary] = useState<Summary | null>(null);
  const [budget, setBudget] = useState("");
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(() => {
    const returned = new URLSearchParams(window.location.search).get("gmail");
    return returned ? (RETURNS[returned] ?? null) : null;
  });
  const [address, setAddress] = useState("");

  const fetchAll = useCallback(async () => {
    const r = await apiFetch("/settings/sending-account");
    const q = r.ok ? await apiFetch("/email-queue/summary") : null;
    return { denied: r.status === 403, overview: r.ok ? ((await r.json()) as Overview) : null, summary: q?.ok ? ((await q.json()) as Summary) : null };
  }, []);

  const apply = useCallback((got: Awaited<ReturnType<typeof fetchAll>>) => {
    if (got.denied) setDenied(true);
    if (got.overview) {
      setOverview(got.overview);
      setBudget(String(got.overview.daily_budget));
    }
    setSummary(got.summary);
  }, []);

  const load = useCallback(async () => apply(await fetchAll()), [apply, fetchAll]);

  useEffect(() => {
    let live = true;
    fetchAll()
      .then((got) => live && apply(got))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [apply, fetchAll]);

  async function saveBudget(event: FormEvent) {
    event.preventDefault();
    const value = /^\d+$/.test(budget.trim()) ? Number(budget.trim()) : NaN;
    const r = await apiFetch("/settings/email-budget", { method: "PUT", body: JSON.stringify({ daily_budget: value }) });
    if (r.ok) {
      setMessage({ kind: "status", text: "Saved. The daily budget applies from now on." });
      await load();
    } else {
      const code = (await r.json().catch(() => ({}))).error as string | undefined;
      setMessage({ kind: "alert", text: (code && PROBLEMS[code]) || "That didn't work. Try again." });
    }
  }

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

  useEffect(() => {
    if (window.location.search.includes("gmail=")) window.history.replaceState(null, "", window.location.pathname);
  }, []);

  async function connect(event: FormEvent) {
    event.preventDefault();
    const r = await apiFetch("/settings/sending-account/gmail/connect", { method: "POST", body: JSON.stringify({ address: address.trim() }) });
    const body = (await r.json().catch(() => ({}))) as { authorization_url?: string; error?: string };
    if (r.ok && body.authorization_url) leaveFor(body.authorization_url);
    else setMessage({ kind: "alert", text: (body.error && PROBLEMS[body.error]) || "That didn't work. Check the address and try again." });
  }

  async function disconnect() {
    const r = await apiFetch("/settings/sending-account/gmail", { method: "DELETE" });
    if (r.ok) {
      setMessage({ kind: "status", text: "Gmail is disconnected. Email goes out from the Wedding domain." });
      await load();
    } else setMessage({ kind: "alert", text: "That didn't work. Try again." });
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
              {a.id === "gmail" && chosen && (
                <p data-testid="gmail-caveat" className="text-sm font-medium text-stone-800">
                  While Gmail is in use there is no delivery or bounce status for any email, and replies land in that Gmail inbox.
                </p>
              )}
              {a.id === "gmail" && a.state === "grant_refused" && (
                <p role="alert" className="text-sm font-medium text-amber-900">
                  Google refused the grant, so nothing can go out from Gmail. Emails waiting in the queue are kept and go once you reconnect. Sign-in codes go from the Wedding domain meanwhile.
                </p>
              )}
              {a.id === "gmail" && a.state === "connected" && (
                <button type="button" onClick={() => void disconnect()} className={secondary}>Disconnect Gmail</button>
              )}
              {a.id === "gmail" && a.state !== "connected" && (
                <form onSubmit={(e) => void connect(e)} className="flex flex-col gap-2">
                  <label className="flex flex-col gap-1 text-sm font-medium text-stone-800">
                    Gmail address to connect
                    <input type="email" inputMode="email" autoComplete="off" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="the wedding's own Gmail address" className={input} />
                  </label>
                  <p className="text-sm text-stone-500">
                    Use a Gmail account made just for the wedding, with 2-Step Verification on. You sign in on Google's own page and allow only "send email": the app can't read the inbox.
                  </p>
                  <button type="submit" disabled={!address.trim()} className={primary}>
                    {a.state === "grant_refused" ? "Reconnect Gmail" : "Connect Gmail"}
                  </button>
                  {a.can_connect === false && <p className="text-sm text-stone-500">Connecting isn't set up on this stack yet.</p>}
                  {a.state === "grant_refused" && <button type="button" onClick={() => void disconnect()} className={secondary}>Disconnect Gmail</button>}
                </form>
              )}
            </li>
          );
        })}
      </ul>
      <section aria-label="Daily budget" className={card}>
        <h2 className="text-lg font-semibold text-stone-900">Daily budget</h2>
        <p className="text-sm text-stone-600">
          Most Gmail accounts allow only so many recipients a day. On the Gmail account, emails wait in the queue once this many have gone in 24 hours, and go in order as the day rolls on. Sign-in codes always go at once. The Wedding domain has no daily budget.
        </p>
        <form onSubmit={(e) => void saveBudget(e)} className="flex flex-col gap-2">
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-800">
            Daily budget (recipients, 1 to 2000)
            <input inputMode="numeric" value={budget} onChange={(e) => setBudget(e.target.value)} className="min-h-12 rounded-xl border border-stone-300 px-3 text-base" />
          </label>
          <button type="submit" className={primary}>Save the daily budget</button>
        </form>
      </section>
      {summary && (
        <section aria-label="Email queue" data-testid="queue-summary" className={card}>
          <h2 className="text-lg font-semibold text-stone-900">Email queue</h2>
          <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm text-stone-700">
            <dt>Waiting</dt><dd data-testid="queue-waiting" className="text-right font-medium">{summary.waiting}</dd>
            <dt>Oldest waiting since</dt><dd className="text-right font-medium">{when(summary.oldest_queued_at)}</dd>
            <dt>Going in the next 24 hours</dt><dd className="text-right font-medium">{summary.going_next_24h}</dd>
            <dt>Expected empty</dt><dd className="text-right font-medium">{summary.waiting === 0 ? "Nothing waiting" : when(summary.expected_empty_at)}</dd>
            <dt>Gmail used in 24 hours</dt><dd className="text-right font-medium">{summary.used_24h} of {summary.daily_budget}</dd>
          </dl>
          {summary.account === "gmail" && summary.grant_state === "grant_refused" && (
            <p role="alert" className="text-sm font-medium text-amber-900">Google refused the grant, so the queue is held. Nothing is lost: reconnect Gmail and it goes.</p>
          )}
        </section>
      )}
    </Page>
  );
}
