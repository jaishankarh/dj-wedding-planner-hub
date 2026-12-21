import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { CONDITION_LABELS } from "./HealthNoteActions";
import { input, label, Link } from "./householdUi";
import { NoPermission } from "./NoPermission";

// Spec 2.4 (ADR-023): `/health-notes` lists every Health Note in reach (View Health Notes; opening
// it logs a view of each note shown) and `/health-notes/views` is the Super Admin's view log.
// Staff screens: English only, 390 px phone first.

type Note = {
  guest: { id: string; name: string };
  household: { id: string; name: string };
  conditions: string[];
  note: string;
  consent: { given_by: { name: string }; given_as: string };
};

export function HealthNotes() {
  const [notes, setNotes] = useState<Note[] | null>(null);
  const [refused, setRefused] = useState(false);
  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch("/health-notes");
      if (!live) return;
      if (response.status === 403) return setRefused(true);
      if (response.ok) setNotes((await response.json()).notes);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/" className="text-sm text-rose-700">← Home</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Health Notes</h1>
      </header>
      {refused ? <NoPermission /> : (
        <>
          <p role="note" className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">Opening this list records a view of every note shown.</p>
          {notes && notes.length === 0 && <p className="text-base text-stone-600">There are no Health Notes.</p>}
          <ul aria-label="Health Notes" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm empty:hidden">
            {(notes ?? []).map((n) => (
              <li key={n.guest.id} data-testid="health-note-row" className="flex flex-col gap-1 px-4 py-3">
                <span className="text-base font-medium text-stone-900">{n.guest.name}</span>
                <span className="text-sm text-stone-600">{n.household.name}</span>
                <span className="text-sm font-medium text-stone-800">{n.conditions.map((c) => CONDITION_LABELS[c] ?? c).join(", ") || "No conditions ticked"}</span>
                {n.note && <span className="whitespace-pre-line break-words text-sm text-stone-700">{n.note}</span>}
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}

type View = { viewer_id: string; viewer_name: string; guest_id: string; guest_name: string; household_name: string; via: string; viewed_at: string };
const VIA_LABELS: Record<string, string> = { guest_page: "Guest page", list: "List" };

function whenOf(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function HealthNoteViews() {
  const [views, setViews] = useState<View[] | null>(null);
  const [refused, setRefused] = useState(false);
  const [viewer, setViewer] = useState("");
  const [guest, setGuest] = useState("");
  const [viewers, setViewers] = useState<Record<string, string>>({});
  const [guests, setGuests] = useState<Record<string, string>>({});

  useEffect(() => {
    let live = true;
    const query = new URLSearchParams();
    if (viewer) query.set("viewer", viewer);
    if (guest) query.set("guest", guest);
    const suffix = query.toString() ? `?${query}` : "";
    (async () => {
      const response = await apiFetch(`/health-notes/views${suffix}`);
      if (!live) return;
      if (response.status === 403) return setRefused(true);
      if (!response.ok) return;
      const rows: View[] = (await response.json()).views;
      setViews(rows);
      // The filter choices are built from every row seen, so narrowing doesn't remove the way back.
      setViewers((old) => ({ ...old, ...Object.fromEntries(rows.map((r) => [r.viewer_id, r.viewer_name])) }));
      setGuests((old) => ({ ...old, ...Object.fromEntries(rows.map((r) => [r.guest_id, r.guest_name])) }));
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [viewer, guest]);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Link to="/" className="text-sm text-rose-700">← Home</Link>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Health Note views</h1>
        <p className="mt-1 text-sm text-stone-500">Every time someone looked at a Health Note. The notes themselves are not shown here.</p>
      </header>
      {refused ? <NoPermission /> : (
        <>
          <div className="grid grid-cols-2 gap-3">
            <label className={label}>
              Viewer
              <select value={viewer} onChange={(e) => setViewer(e.target.value)} className={input}>
                <option value="">Everyone</option>
                {Object.entries(viewers).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>
            </label>
            <label className={label}>
              Guest
              <select value={guest} onChange={(e) => setGuest(e.target.value)} className={input}>
                <option value="">Every Guest</option>
                {Object.entries(guests).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>
            </label>
          </div>
          {views && views.length === 0 && <p className="text-base text-stone-600">No views recorded.</p>}
          <ul aria-label="Views" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm empty:hidden">
            {(views ?? []).map((v, i) => (
              <li key={`${v.viewed_at}-${i}`} data-testid="health-note-view" className="flex flex-col gap-0.5 px-4 py-3">
                <span className="text-sm text-stone-500">{whenOf(v.viewed_at)} · {VIA_LABELS[v.via] ?? v.via}</span>
                <span className="text-base font-medium text-stone-900">{v.viewer_name} looked at {v.guest_name}</span>
                <span className="text-sm text-stone-600">{v.household_name}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}
