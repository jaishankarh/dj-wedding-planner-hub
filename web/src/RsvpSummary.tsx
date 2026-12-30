import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { Link } from "./householdUi";
import { NoPermission } from "./NoPermission";
import { dateOf } from "./HealthNoteActions";
import { useMyAccess } from "./useMyAccess";

// The RSVP summary at /rsvp (Spec 4.3, #199): per Ceremony counts and each Household's status, over the
// Households in the person's reach. Record Attendance or Enter RSVPs; the API decides. English only.

type Summary = {
  ceremonies: { id: string; name: string; date: string | null; attending: number; not_attending: number; unanswered: number }[];
  households: { id: string; name: string; invited: number; answered: number; status: string }[];
};

const STATUS: Record<string, { text: string; style: string }> = {
  answered: { text: "All answered", style: "bg-emerald-50 text-emerald-800" },
  partly: { text: "Partly answered", style: "bg-amber-50 text-amber-800" },
  not_answered: { text: "Not answered", style: "bg-rose-50 text-rose-700" },
  not_invited: { text: "Not invited", style: "bg-stone-100 text-stone-700" },
};

export function RsvpSummary() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [state, setState] = useState<"loading" | "refused" | "failed">("loading");
  const held = useMyAccess()?.permissions ?? [];
  // The screen that shows a Household's RSVP: the Household for Admins, else the Circle view.
  const screen = held.includes("manage_households") ? "/households" : held.includes("fix_contacts") ? "/circle" : null;

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch("/rsvp/summary");
      if (!live) return;
      if (response.status === 403) return setState("refused");
      if (!response.ok) return setState("failed");
      setSummary(await response.json());
    })().catch(() => live && setState("failed"));
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/" className="text-sm text-rose-700">← Home</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">RSVP summary</h1>
        <p className="mt-1 text-sm text-stone-500">The Households you can see. Each Guest counts once for each Ceremony they are invited to.</p>
      </header>
      {state === "refused" && <NoPermission />}
      {state === "failed" && !summary && <p role="alert" className="text-base text-stone-700">That didn't work. Try again.</p>}
      {summary && (
        <>
          <section aria-label="By Ceremony" className="flex flex-col gap-3">
            {summary.ceremonies.length === 0 && <p className="text-base text-stone-600">No Household here is invited to a Ceremony yet.</p>}
            {summary.ceremonies.map((c) => (
              <div key={c.id} data-testid={`summary-${c.id}`} className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
                <h2 className="text-base font-semibold text-stone-900">{c.name}</h2>
                <p className="text-sm text-stone-500">{c.date ? dateOf(c.date) : "Date to be announced"}</p>
                <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
                  {([["Attending", c.attending], ["Not attending", c.not_attending], ["Not answered yet", c.unanswered]] as const).map(([term, count]) => (
                    <div key={term} className="flex flex-col-reverse justify-end">
                      <dt className="text-xs text-stone-500">{term}</dt>
                      <dd className="text-2xl font-semibold text-stone-900">{count}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            ))}
          </section>
          <section aria-labelledby="summary-households" className="flex flex-col gap-3">
            <h2 id="summary-households" className="text-lg font-semibold text-stone-900">
              Households <span className="text-sm font-normal text-stone-500">{summary.households.length}</span>
            </h2>
            <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm empty:hidden">
              {summary.households.map((h) => {
                const row = (
                  <span className="flex flex-col gap-1">
                    <span className="break-words text-base font-medium text-stone-900">{h.name}</span>
                    <span className="flex items-center justify-between gap-3 text-sm text-stone-600">
                      <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS[h.status]?.style}`}>{STATUS[h.status]?.text ?? h.status}</span>
                      {h.invited > 0 && <span>{h.answered} of {h.invited} answers</span>}
                    </span>
                  </span>
                );
                return (
                  <li key={h.id} data-testid="summary-household">
                    {screen ? <Link to={`${screen}/${h.id}`} className="block px-4 py-3">{row}</Link> : <div className="px-4 py-3">{row}</div>}
                  </li>
                );
              })}
            </ul>
          </section>
        </>
      )}
    </main>
  );
}
