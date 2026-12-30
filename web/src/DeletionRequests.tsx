import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "./api";
import { NoPermission } from "./NoPermission";
import { card, input, Page, primary, secondary } from "./ui";

// `/deletion-requests` (Handle Deletion Requests: the Super Admin only; Spec 4.1, #212): the Households
// that asked for their details to be deleted, logging one that came another way, and closing one
// without erasing. Nothing here erases anything.

type Household = { id: string; name: string; home_city: string | null };
type Request = {
  id: string;
  household: { id: string; name: string };
  via: string;
  requested_at: string;
  status: string;
  age_days: number;
  decided_at: string | null;
  decided_by: string | null;
  note: string | null;
};

const VIA: Record<string, string> = { household_link: "Household Link", phone: "By phone", family_mailbox: "Family mailbox", in_person: "In person" };
const LOGGED_VIA = ["phone", "family_mailbox", "in_person"];
const PROBLEMS: Record<string, string> = {
  already_requested: "That Household already has a request waiting.",
  not_open: "That request is no longer waiting.",
  not_found: "That Household or request is no longer there.",
};
const day = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" });
const days = (n: number) => (n === 1 ? "1 day" : `${n} days`);

function outcome(r: Request): string {
  if (r.status === "requested") return `Waiting ${days(r.age_days)}`;
  const on = r.decided_at ? ` on ${day(r.decided_at)}` : "";
  if (r.status === "cancelled") return `Cancelled by the Household${on}`;
  const by = r.decided_by ? ` by ${r.decided_by}` : "";
  return `${r.status === "closed" ? "Closed without erasing" : "Carried out"}${by}${on}`;
}

export function DeletionRequests() {
  const [requests, setRequests] = useState<Request[] | null>(null);
  const [denied, setDenied] = useState(false);
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");

  const load = useCallback(async () => {
    const response = await apiFetch("/deletion-requests");
    if (response.status === 403) return setDenied(true);
    if (!response.ok) return setProblem("Couldn't load the requests. Reload to try again.");
    setRequests((await response.json()).requests);
  }, []);
  useEffect(() => {
    (async () => load())().catch(() => setProblem("Couldn't load the requests. Reload to try again."));
  }, [load]);

  async function post(path: string, body: unknown, done: string): Promise<boolean> {
    setNotice("");
    setProblem("");
    const response = await apiFetch(path, { method: "POST", body: JSON.stringify(body) });
    if (response.ok) setNotice(done);
    else {
      const { error } = await response.json().catch(() => ({ error: "" }));
      setProblem(PROBLEMS[error] ?? "That didn't work. Try again.");
    }
    await load();
    return response.ok;
  }

  if (denied) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  return (
    <Page eyebrow="Guests" title="Deletion Requests" back={{ to: "/", label: "Home" }}>
      <p className="-mt-3 text-base text-stone-600">Households asking for their details to be deleted. Nothing is erased from this screen yet.</p>
      {notice && <p role="status" className="text-sm text-stone-700">{notice}</p>}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}

      <ul aria-label="Deletion Requests" className="flex flex-col gap-3">
        {requests?.map((r) => (
          <li key={r.id} data-testid="deletion-request" className={card}>
            <div className="flex flex-col gap-1">
              <p className="text-base font-semibold break-words text-stone-900">{r.household.name}</p>
              <p className={r.status === "requested" ? "text-sm font-medium text-rose-700" : "text-sm text-stone-700"}>{outcome(r)}</p>
              <p className="text-sm text-stone-500">Asked {day(r.requested_at)} · {VIA[r.via] ?? r.via}</p>
              {r.note && <p className="text-sm break-words text-stone-700">Note: {r.note}</p>}
            </div>
            {r.status === "requested" && (
              <Close name={r.household.name} onClose={(note) => post(`/deletion-requests/${r.id}/close`, { note }, "Closed the request. Nothing was erased.")} />
            )}
          </li>
        ))}
        {requests?.length === 0 && <li className="text-sm text-stone-500">No requests.</li>}
      </ul>

      <LogOne onLog={(body) => post("/deletion-requests", body, "Logged the request.")} />
    </Page>
  );
}

function Close({ name, onClose }: { name: string; onClose: (note: string) => void }) {
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState("");
  if (!asking) {
    return (
      <button type="button" aria-label={`Close ${name} without erasing`} onClick={() => setAsking(true)} className={secondary}>
        Close without erasing
      </button>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <label className="flex flex-col gap-1 text-sm text-stone-600">
        Note (staff only)
        <textarea value={note} maxLength={500} rows={3} onChange={(e) => setNote(e.target.value)} className={input} />
      </label>
      <button type="button" disabled={!note.trim()} onClick={() => onClose(note)} className={primary}>Close request</button>
      <button type="button" onClick={() => setAsking(false)} className={secondary}>Keep it waiting</button>
    </div>
  );
}

function LogOne({ onLog }: { onLog: (body: { household_id: string; via: string }) => Promise<boolean> }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Household[] | null>(null);
  const [chosen, setChosen] = useState("");
  const [via, setVia] = useState("phone");

  async function search(e: React.FormEvent) {
    e.preventDefault();
    setChosen("");
    const response = await apiFetch(`/deletion-requests/households?q=${encodeURIComponent(q.trim())}`);
    if (response.ok) setFound((await response.json()).households);
  }

  async function log() {
    if (await onLog({ household_id: chosen, via })) {
      setQ("");
      setFound(null);
      setChosen("");
    }
  }

  return (
    <section aria-labelledby="log-heading" className={card}>
      <h2 id="log-heading" className="text-lg font-semibold text-stone-900">Log a request</h2>
      <p className="text-sm text-stone-600">For one that reached you by phone, the family mailbox or in person.</p>
      <form onSubmit={search} className="flex flex-col gap-2">
        <label className="flex flex-col gap-1 text-sm text-stone-600">
          Find the Household
          <input value={q} maxLength={100} onChange={(e) => setQ(e.target.value)} className={input} />
        </label>
        <button type="submit" disabled={!q.trim()} className={secondary}>Search</button>
      </form>
      {found && (
        <fieldset className="flex flex-col gap-1">
          <legend className="sr-only">Households found</legend>
          {found.map((h) => (
            <label key={h.id} className="flex items-center gap-3 py-2 text-base text-stone-900">
              <input type="radio" name="household" checked={chosen === h.id} onChange={() => setChosen(h.id)} className="size-5 shrink-0" />
              <span className="break-words">{h.name}{h.home_city && <span className="text-sm text-stone-500"> · {h.home_city}</span>}</span>
            </label>
          ))}
          {found.length === 0 && <p className="text-sm text-stone-500">No Household by that name.</p>}
        </fieldset>
      )}
      <label className="flex flex-col gap-1 text-sm text-stone-600">
        How it reached you
        <select value={via} onChange={(e) => setVia(e.target.value)} className={input}>
          {LOGGED_VIA.map((v) => <option key={v} value={v}>{VIA[v]}</option>)}
        </select>
      </label>
      <button type="button" disabled={!chosen} onClick={log} className={primary}>Log request</button>
    </section>
  );
}
