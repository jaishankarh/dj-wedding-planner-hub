import { useEffect, useState } from "react";
import { BOUNCE_WORDS, BounceBadge, cancelledText, type BounceState } from "./dispatch/status";
import { apiFetch } from "./api";
import { LANGUAGE_LABELS } from "./householdLabels";
import { NoPermission } from "./NoPermission";
import { navigate } from "./router";
import { Go, Page, card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// Bulk send (Spec 4.5, #191), for holders of Bulk Send: choose accepted Households, see who gets an email
// and who can't, confirm, then watch or cancel the Bulk Run. The API decides every call.

type Choice = { id: string; name: string };
type Account = "wedding_domain" | "gmail";
type Options = { inviters: Choice[]; ceremonies: Choice[]; account: Account; account_ready: boolean };
type Household = { household_id: string; name: string; inviter_name: string | null };
type Preview = {
  preview_token: string;
  households: number;
  emails: number;
  recipients: { household_id: string; name: string; emails: { address: string; guest: { id: string; name: string } | null }[] }[];
  personal_emails: number;
  household_emails: number;
  addresses_already_sent: number;
  guest_links_replaced: number;
  no_email: Household[];
  bouncing: (Household & { address: string; state: Exclude<BounceState, "none"> })[];
  already_sent: number;
  already_waiting: number;
  links_replaced: number;
  going_today: number;
  waiting_later: number;
  expected_empty_at: string | null;
  account: Account;
  account_ready: boolean;
  sample: Sample | null;
  personal_sample: Sample | null;
};
type Sample = { household_name: string; guest_name: string | null; language: keyof typeof LANGUAGE_LABELS; subject: string; text: string };
type Status = "queued" | "handed_over" | "delivered" | "bounced" | "complained" | "failed" | "cancelled";
type Run = {
  id: string;
  started_at: string;
  started_by: { id: string; name: string };
  filters: { side?: "bride" | "groom"; has_email?: boolean; send_again?: boolean };
  filter_names: { inviter?: string; ceremony?: string };
  sending_account: Account;
  cancelled_at: string | null;
  households: number;
  emails: number;
  counts: Record<Status, number>;
};
type RunDetail = Omit<Run, "households"> & { households: { household_id: string; name: string; emails: { address: string | null; guest?: string | null; status: Status; at: string; reason?: string | null; bounce_state?: BounceState }[] }[] };

const ACCOUNTS: Record<Account, string> = { wedding_domain: "the wedding domain", gmail: "Gmail" };
const SIDES = { bride: "Bride's Side", groom: "Groom's Side" };
const STATUSES: Status[] = ["queued", "handed_over", "delivered", "bounced", "complained", "failed", "cancelled"];

function statusWord(status: Status, account: Account): string {
  if (status === "handed_over") return account === "gmail" ? "Handed over to Gmail" : "Handed over";
  return { queued: "Waiting", delivered: "Delivered", bounced: "Bounced", complained: "Complained", failed: "Failed", cancelled: "Cancelled" }[status];
}

const PROBLEMS: Record<string, string> = {
  preview_stale: "The list has changed since you previewed it. Preview again.",
  account_not_ready: "The Sending Account can't send at the moment. Check Settings → Email.",
  nothing_to_send: "There is nobody to email with these choices.",
  not_found: "That preview has gone. Preview again.",
};
const problem = (code: string | undefined) => PROBLEMS[code ?? ""] ?? "That didn't work. Try again.";

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function described(run: Pick<Run, "filters" | "filter_names">): string {
  const parts = [
    run.filters.side && SIDES[run.filters.side],
    run.filter_names.inviter && `Invited by ${run.filter_names.inviter}`,
    run.filter_names.ceremony && `Invited to ${run.filter_names.ceremony}`,
    run.filters.has_email && "With an email address",
    run.filters.send_again && "Including those already sent",
  ].filter(Boolean);
  return parts.length ? parts.join(" · ") : "Every Household not sent yet";
}

const countsText = (run: Pick<Run, "counts" | "sending_account">) =>
  STATUSES.filter((s) => run.counts[s] > 0).map((s) => `${statusWord(s, run.sending_account)} ${run.counts[s]}`).join(" · ");

/** Reads `path` once (again when `reloads` changes); null until it answers. */
function useRead<T>(path: string, reloads = 0): { data: T | null; missing: boolean } {
  const [state, setState] = useState<{ data: T | null; missing: boolean }>({ data: null, missing: false });
  useEffect(() => {
    let live = true;
    apiFetch(path)
      .then(async (r) => {
        const data = r.ok ? ((await r.json()) as T) : null;
        if (live) setState({ data, missing: r.status === 404 });
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [path, reloads]);
  return state;
}

function Allowed({ children }: { children: React.ReactNode }) {
  const access = useMyAccess();
  if (access && !access.permissions.includes("bulk_send")) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  return <>{children}</>;
}

/** `/bulk-send`, `/bulk-send/runs` and `/bulk-send/runs/<id>`. */
export function BulkSend({ path }: { path: string }) {
  const screen = path === "/bulk-send" ? <Compose /> : path === "/bulk-send/runs" ? <Runs /> : <RunScreen key={path} id={path.slice("/bulk-send/runs/".length)} />;
  return <Allowed>{screen}</Allowed>;
}

function Compose() {
  const { data: options } = useRead<Options>("/bulk-runs/options");
  const [side, setSide] = useState("");
  const [inviter, setInviter] = useState("");
  const [ceremony, setCeremony] = useState("");
  const [hasEmail, setHasEmail] = useState(false);
  const [sendAgain, setSendAgain] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [keepReady, setKeepReady] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const changed = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setPreview(null);
    setConfirming(false);
  };

  async function look(e?: React.FormEvent) {
    e?.preventDefault();
    setBusy(true);
    setMessage("");
    setConfirming(false);
    try {
      const response = await apiFetch("/bulk-runs/preview", {
        method: "POST",
        body: JSON.stringify({ side: side || null, inviter_id: inviter || null, ceremony_id: ceremony || null, has_email: hasEmail, send_again: sendAgain }),
      });
      if (response.ok) setPreview((await response.json()) as Preview);
      else setMessage("That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    if (!preview) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await apiFetch("/bulk-runs", { method: "POST", body: JSON.stringify({ preview_token: preview.preview_token, keep_ready: keepReady }) });
      if (response.ok) {
        const run = (await response.json()) as { id: string };
        navigate(`/bulk-send/runs/${run.id}`);
        return;
      }
      const answer = (await response.json().catch(() => ({}))) as { error?: string };
      setPreview(null);
      setConfirming(false);
      setMessage(problem(answer.error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Page eyebrow="Messages" title="Bulk send" back={{ to: "/", label: "Home" }}>
      <Go to="/bulk-send/runs" className={secondary}>Past Bulk Runs</Go>
      {options && !options.account_ready && (
        <p role="alert" className="rounded-lg bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">
          The Sending Account ({ACCOUNTS[options.account]}) can't send at the moment, so nothing can be sent. Ask the Super Admin to check Settings → Email.
        </p>
      )}
      <form onSubmit={look} className={card}>
        <h2 className="text-lg font-semibold text-stone-900">Choose Households</h2>
        <label className="text-sm font-medium text-stone-800">
          Side
          <select className={input} value={side} onChange={(e) => changed(setSide)(e.target.value)}>
            <option value="">Either Side</option>
            <option value="bride">Bride's Side</option>
            <option value="groom">Groom's Side</option>
          </select>
        </label>
        <label className="text-sm font-medium text-stone-800">
          Inviter
          <select className={input} value={inviter} onChange={(e) => changed(setInviter)(e.target.value)}>
            <option value="">Anyone</option>
            {options?.inviters.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
          </select>
        </label>
        <label className="text-sm font-medium text-stone-800">
          Ceremony
          <select className={input} value={ceremony} onChange={(e) => changed(setCeremony)(e.target.value)}>
            <option value="">Any Ceremony</option>
            {options?.ceremonies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm text-stone-800">
          <input type="checkbox" checked={hasEmail} onChange={(e) => changed(setHasEmail)(e.target.checked)} />
          Only Households with an email address
        </label>
        <label className="flex items-center gap-2 text-sm text-stone-800">
          <input type="checkbox" checked={sendAgain} onChange={(e) => changed(setSendAgain)(e.target.checked)} />
          Send again to Households already sent
        </label>
        <button type="submit" disabled={busy} className={primary}>Preview</button>
      </form>
      {message && <p role="alert" className="rounded-lg bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">{message}</p>}
      {preview && (
        <>
          <PreviewView preview={preview} sendAgain={sendAgain} />
          {preview.emails > 0 && preview.account_ready && !confirming && (
            <button type="button" onClick={() => setConfirming(true)} className={primary}>Continue to send</button>
          )}
          {confirming && (
            <section aria-label="Confirm" className={card}>
              <h2 className="text-lg font-semibold text-stone-900">Send {plural(preview.emails, "email")}?</h2>
              <p className="text-sm text-stone-700">
                To {plural(preview.households, "Household")}, from {ACCOUNTS[preview.account]}.
                {preview.links_replaced > 0 && ` Earlier links of ${plural(preview.links_replaced, "Household")} stop working.`}
                {preview.guest_links_replaced > 0 && ` Earlier Guest Links of ${plural(preview.guest_links_replaced, "Guest")} stop working.`}
              </p>
              <label className="flex items-center gap-2 text-sm text-stone-800">
                <input type="checkbox" checked={keepReady} onChange={(e) => setKeepReady(e.target.checked)} />
                Keep the app ready for the next 6 hours
              </label>
              <button type="button" onClick={send} disabled={busy} className={primary}>Send {plural(preview.emails, "email")}</button>
              <button type="button" onClick={() => setConfirming(false)} className={secondary}>Not yet</button>
            </section>
          )}
        </>
      )}
    </Page>
  );
}

function PreviewView({ preview, sendAgain }: { preview: Preview; sendAgain: boolean }) {
  return (
    <section aria-label="Preview" className="flex flex-col gap-4">
      <div className={card}>
        <h2 className="text-lg font-semibold text-stone-900" data-testid="preview-total">
          {plural(preview.emails, "email")} to {plural(preview.households, "Household")}
        </h2>
        {preview.emails > 0 && (
          <p className="text-sm text-stone-700" data-testid="preview-when">
            {preview.going_today} go within 24 hours{preview.waiting_later > 0 ? `; ${preview.waiting_later} wait for the daily budget` : ""}
            {preview.waiting_later > 0 && preview.expected_empty_at ? `, the last around ${when(preview.expected_empty_at)}` : ""}.
          </p>
        )}
        {preview.emails > 0 && (
          <p className="text-sm text-stone-700" data-testid="preview-links">
            {plural(preview.personal_emails, "personal email")} with their own Guest Link · {preview.household_emails} with the Household Link
          </p>
        )}
        <p className="text-sm text-stone-700">From {ACCOUNTS[preview.account]}.</p>
        {preview.account === "gmail" && (
          <ul className="list-disc pl-5 text-sm text-amber-900">
            <li>Gmail reports no delivery or bounces: the status stops at "Handed over to Gmail".</li>
            <li>Replies arrive in the Gmail inbox, not in the Triage Inbox.</li>
          </ul>
        )}
        {(preview.links_replaced > 0 || preview.guest_links_replaced > 0) && (
          <p role="note" className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
            {[
              preview.links_replaced > 0 && `${plural(preview.links_replaced, "Household")} already ${preview.links_replaced === 1 ? "has" : "have"} a Household Link`,
              preview.guest_links_replaced > 0 && `${plural(preview.guest_links_replaced, "Guest")} already ${preview.guest_links_replaced === 1 ? "has" : "have"} a Guest Link`,
            ].filter(Boolean).join(" and ")}. Sending makes a new one and the earlier link stops working
            {sendAgain ? ", including the one in the email sent before" : ""}.
          </p>
        )}
        {(preview.already_sent > 0 || preview.already_waiting > 0 || preview.addresses_already_sent > 0) && (
          <p className="text-sm text-stone-600">
            Left out: {[
              preview.already_sent > 0 && `${preview.already_sent} already sent`,
              preview.addresses_already_sent > 0 && `${preview.addresses_already_sent} other ${preview.addresses_already_sent === 1 ? "address" : "addresses"} already sent or covered by an earlier link`,
              preview.already_waiting > 0 && `${preview.already_waiting} with an email still waiting`,
            ].filter(Boolean).join(", ")}.
          </p>
        )}
      </div>
      {preview.sample && <SampleCard title={`Sample: ${preview.sample.household_name}`} sample={preview.sample} testId="sample" />}
      {preview.personal_sample && (
        <SampleCard title={`Personal sample: ${preview.personal_sample.guest_name}`} sample={preview.personal_sample} testId="personal-sample" />
      )}
      {preview.no_email.length > 0 && (
        <NotSent title={`No email address (${preview.no_email.length})`} hint="Hand these to their Inviter to send from their phone."
          rows={preview.no_email.map((h) => ({ key: h.household_id, name: h.name, detail: h.inviter_name ? `Inviter: ${h.inviter_name}` : "No Inviter" }))} />
      )}
      {preview.bouncing.length > 0 && (
        <NotSent title={`Bouncing, complained or unsubscribed (${preview.bouncing.length})`} hint="Not emailed. Ask their Inviter for a better address."
          rows={preview.bouncing.map((h) => ({ key: `${h.household_id}-${h.address}`, name: h.name, detail: `${h.address} · ${h.state === "complained" ? "Complained" : BOUNCE_WORDS[h.state]}${h.inviter_name ? ` · Inviter: ${h.inviter_name}` : ""}` }))} />
      )}
      {preview.recipients.length > 0 && (
        <details className={card}>
          <summary className="text-base font-semibold text-stone-900">Who gets it ({preview.recipients.length})</summary>
          <ul aria-label="Recipients" className="divide-y divide-stone-200">
            {preview.recipients.map((r) => (
              <li key={r.household_id} className="py-2 text-sm text-stone-700">
                <span className="block font-medium text-stone-900">{r.name}</span>
                {r.emails.map((e) => (
                  <span key={e.address} className="block break-all">{e.address} · {e.guest ? `${e.guest.name}'s Guest Link` : "Household Link"}</span>
                ))}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

function SampleCard({ title, sample, testId }: { title: string; sample: Sample; testId: string }) {
  return (
    <div className={card}>
      <h3 className="text-base font-semibold text-stone-900">{title} ({LANGUAGE_LABELS[sample.language]})</h3>
      <p className="text-sm font-medium text-stone-800">{sample.subject}</p>
      <p data-testid={testId} className="whitespace-pre-wrap break-words text-sm text-stone-700">{sample.text}</p>
    </div>
  );
}

function NotSent({ title, hint, rows }: { title: string; hint: string; rows: { key: string; name: string; detail: string }[] }) {
  return (
    <details className={card}>
      <summary className="text-base font-semibold text-stone-900">{title}</summary>
      <p className="text-sm text-stone-600">{hint}</p>
      <ul className="divide-y divide-stone-200">
        {rows.map((r) => (
          <li key={r.key} className="py-2 text-sm text-stone-700">
            <span className="block font-medium text-stone-900">{r.name}</span>
            <span className="break-all">{r.detail}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function Runs() {
  const { data } = useRead<{ runs: Run[] }>("/bulk-runs");
  return (
    <Page eyebrow="Messages" title="Bulk Runs" back={{ to: "/bulk-send", label: "Bulk send" }}>
      {data && data.runs.length === 0 && <p className="text-sm text-stone-600">Nothing has been sent in bulk yet.</p>}
      <ul aria-label="Bulk Runs" className="flex flex-col gap-3">
        {data?.runs.map((r) => (
          <li key={r.id} data-testid="bulk-run">
            <Go to={`/bulk-send/runs/${r.id}`} className={`${card} gap-1`}>
              <span className="font-semibold text-stone-900">{when(r.started_at)} · {r.started_by.name}</span>
              <span className="text-sm text-stone-600">{described(r)}</span>
              <span className="text-sm text-stone-700">{plural(r.emails, "email")} to {plural(r.households, "Household")}</span>
              <span className="text-sm font-medium text-stone-800">{countsText(r)}</span>
            </Go>
          </li>
        ))}
      </ul>
    </Page>
  );
}

function RunScreen({ id }: { id: string }) {
  const [reloads, setReloads] = useState(0);
  const { data: run, missing } = useRead<RunDetail>(`/bulk-runs/${encodeURIComponent(id)}`, reloads);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);

  async function cancel() {
    setBusy(true);
    try {
      const response = await apiFetch(`/bulk-runs/${encodeURIComponent(id)}/cancel`, { method: "POST" });
      if (response.ok) {
        const { cancelled } = (await response.json()) as { cancelled: number };
        setMessage({ kind: "status", text: `${plural(cancelled, "email")} cancelled.` });
      } else setMessage({ kind: "alert", text: "That didn't work. Try again." });
      setConfirming(false);
      setReloads((n) => n + 1);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Page eyebrow="Messages" title="Bulk Run" back={{ to: "/bulk-send/runs", label: "Bulk Runs" }}>
      {missing && <p role="alert" className="text-sm text-stone-700">That Bulk Run isn't there.</p>}
      {message && <p role={message.kind} className="rounded-lg bg-stone-100 px-3 py-2 text-sm font-medium text-stone-800">{message.text}</p>}
      {run && (
        <>
          <div className={card}>
            <h2 className="text-lg font-semibold text-stone-900">{when(run.started_at)} · {run.started_by.name}</h2>
            <p className="text-sm text-stone-600">{described(run)}</p>
            <p className="text-sm text-stone-700">{plural(run.emails, "email")} from {ACCOUNTS[run.sending_account]}</p>
            <p className="text-sm font-medium text-stone-800" data-testid="counts">{countsText(run)}</p>
            {run.sending_account === "gmail" && (
              <p className="text-sm text-stone-600">Gmail reports no delivery or bounces: the status stops at "Handed over to Gmail", or "Failed" if Google refused the email.</p>
            )}
            {run.counts.bounced + run.counts.complained > 0 && (
              <p className="text-sm text-amber-800">Send the bounced or complained Households their Invitation personally.</p>
            )}
            {run.counts.queued > 0 && !confirming && (
              <button type="button" onClick={() => setConfirming(true)} className={secondary}>Cancel the waiting emails</button>
            )}
            {confirming && (
              <>
                <p className="text-sm text-stone-700">
                  Cancel {plural(run.counts.queued, "waiting email")}? Emails already handed over can't be taken back.
                </p>
                <button type="button" onClick={cancel} disabled={busy} className={primary}>Yes, cancel them</button>
                <button type="button" onClick={() => setConfirming(false)} className={secondary}>Keep them</button>
              </>
            )}
            {run.counts.queued > 0 && (
              <button type="button" onClick={() => setReloads((n) => n + 1)} className={secondary}>Refresh</button>
            )}
          </div>
          <ul aria-label="Households" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
            {run.households.map((h) => (
              <li key={h.household_id} data-testid="run-household" className="flex flex-col gap-1 px-4 py-3 text-sm text-stone-700">
                <span className="font-medium text-stone-900">{h.name}</span>
                {h.emails.map((e, i) => (
                  <span key={i} className="flex flex-col gap-1">
                    <span className="break-all">
                      {e.address ?? "Address removed"}{e.guest ? ` · for ${e.guest}` : ""} · {e.status === "cancelled" ? cancelledText(e.reason, !!e.guest) : statusWord(e.status, run.sending_account)}
                    </span>
                    {e.bounce_state && e.bounce_state !== "none" && <BounceBadge>{BOUNCE_WORDS[e.bounce_state]}</BounceBadge>}
                  </span>
                ))}
              </li>
            ))}
          </ul>
        </>
      )}
    </Page>
  );
}
