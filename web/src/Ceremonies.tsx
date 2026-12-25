import { CeremonyInvited } from "./CeremonyInvited";
import { HeadcountItems, HeadcountProposal } from "./Headcounts";
import { VendorSheet } from "./VendorSheet";
import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { type Ceremony, type Programme, type Schedule, type ScheduleField, dayText, firstCeremonyText, mayPropose, timeText, TBA_DATE, TBA_VENUE, undatedText, whenDone, whenText, whereText } from "./ceremonyText";
import { CeremonyAssets } from "./CeremonyAssets";
import { NoPermission } from "./NoPermission";
import { ExternalLinks, mayReadLinks } from "./ExternalLinks";
import { ChangeLines, ProposeChange } from "./ScheduleChanges";
import { navigate } from "./router";
import { Go, Page, card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// Ceremonies (Spec 3.1): the programme every staff person reads, and for Manage Setup holders adding
// a Ceremony and editing its name and Kind. The schedule (date, time, venue, city) is never edited
// here: only a confirmed Schedule Change sets it.

type Kind = { key: string; label: string; default_city: string };
type HistoryEntry = { id: string; before: Schedule; after: Schedule; changed: ScheduleField[]; proposed_by: string; proposed_at: string; confirmed_by: string; confirmed_at: string; reason: string | null };
type Detail = Ceremony & { proposed_change_id: string | null; history: HistoryEntry[] };

const PROBLEMS: Record<string, string> = {
  invalid_name: "A name must be 1 to 80 characters.",
  unknown_kind: "Choose a Kind.",
  nothing_changes: "Nothing has changed.",
  schedule_change_required: "The date, time, venue and city change only through a Schedule Change.",
  not_found: "That Ceremony isn't there any more.",
};
const problem = (code: string | undefined) => PROBLEMS[code ?? ""] ?? "That didn't work. Try again.";

function useKinds(): Kind[] | null {
  const [kinds, setKinds] = useState<Kind[] | null>(null);
  useEffect(() => {
    let live = true;
    apiFetch("/ceremony-kinds")
      .then(async (r) => (live && r.ok ? setKinds((await r.json()).kinds) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  return kinds;
}

/** `/ceremonies`, `/ceremonies/new`, `/ceremonies/<id>` and, under one, `propose`, `invited`, `headcounts[/<item>]` and `vendor-sheet/<vendor>`. */
export function Ceremonies({ path }: { path: string }) {
  const rest = path.replace(/^\/ceremonies\/?/, "");
  if (rest === "") return <CeremonyList />;
  if (rest === "new") return <NewCeremony />;
  const [id, action, item] = rest.split("/");
  if (action === "propose") return <ProposeChange ceremonyId={id} />;
  if (action === "invited") return <CeremonyInvited ceremonyId={id} />;
  if (action === "headcounts") return item ? <HeadcountProposal ceremonyId={id} itemId={item} /> : <HeadcountItems ceremonyId={id} />;
  if (action === "vendor-sheet" && item) return <VendorSheet ceremonyId={id} vendorId={item} />;
  return <CeremonyDetail id={id} />;
}

function CeremonyList() {
  const access = useMyAccess();
  const [programme, setProgramme] = useState<Programme | null>(null);
  useEffect(() => {
    let live = true;
    apiFetch("/ceremonies")
      .then(async (r) => (live && r.ok ? setProgramme(await r.json()) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  const maySetUp = access?.permissions.includes("manage_setup");
  return (
    <Page eyebrow="The programme" title="Ceremonies" back={maySetUp ? { to: "/setup", label: "Setup" } : { to: "/", label: "Home" }}>
      {programme && (
        <section aria-label="The schedule" className="flex flex-col gap-0.5">
          <p className="text-sm text-stone-600">
            C, the first Ceremony:{" "}
            <span data-testid="ceremonies-c" className="font-medium text-stone-900">
              {firstCeremonyText(programme)}
            </span>
          </p>
          <p data-testid="ceremonies-undated" className="text-sm text-stone-600">
            {undatedText(programme.undated_count)}
          </p>
        </section>
      )}
      <ul className="flex flex-col gap-3">
        {(programme?.ceremonies ?? []).map((c) => (
          <li key={c.id}>
            <Go to={`/ceremonies/${c.id}`} className={`${card} gap-1`}>
              <span data-testid="ceremony" className="flex flex-col gap-1">
                <span className="flex items-center justify-between gap-3">
                  <span className="text-base font-semibold text-stone-900">{c.name}</span>
                  <span className="rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700">{c.kind_label}</span>
                </span>
                <span className={c.dated ? "text-sm text-stone-800" : "text-sm italic text-stone-500"}>{whenText(c)}</span>
                <span className="text-sm text-stone-600">{whereText(c)}</span>
                {c.has_proposed_change && <span className="text-xs font-medium text-amber-700">A Schedule Change is waiting</span>}
              </span>
            </Go>
          </li>
        ))}
      </ul>
      {programme && programme.ceremonies.length === 0 && <p className="text-sm text-stone-500">No Ceremonies yet.</p>}
      {maySetUp && <Go to="/ceremonies/new" className={secondary}>Add a Ceremony</Go>}
    </Page>
  );
}

function KindChoice({ kinds, value, onChange }: { kinds: Kind[]; value: string; onChange: (key: string) => void }) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-medium text-stone-700">Kind</legend>
      {kinds.map((k) => (
        <label key={k.key} className="flex items-center gap-3 rounded-lg border border-stone-200 px-3 py-2 text-base text-stone-900">
          <input type="radio" name="kind" value={k.key} checked={value === k.key} onChange={() => onChange(k.key)} />
          {k.label} <span className="text-sm text-stone-500">(default {k.default_city})</span>
        </label>
      ))}
    </fieldset>
  );
}

function NewCeremony() {
  const access = useMyAccess();
  const kinds = useKinds();
  const [name, setName] = useState("");
  const [kind, setKind] = useState("marriage");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (access && !access.permissions.includes("manage_setup")) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  const city = kinds?.find((k) => k.key === kind)?.default_city;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const response = await apiFetch("/ceremonies", { method: "POST", body: JSON.stringify({ name, kind }) });
    setBusy(false);
    if (response.status === 201) return navigate(`/ceremonies/${(await response.json()).id}`);
    setError(problem((await response.json().catch(() => ({}))).error));
  }

  return (
    <Page eyebrow="Setup · Ceremonies" title="Add a Ceremony" back={{ to: "/ceremonies", label: "Ceremonies" }}>
      <form onSubmit={submit} className={card}>
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
          Name
          <input className={input} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        </label>
        {kinds && <KindChoice kinds={kinds} value={kind} onChange={setKind} />}
        <p className="text-sm text-stone-600">
          City: <span data-testid="new-city" className="font-medium text-stone-900">{city ?? "…"}</span> (from the Kind). It starts as {TBA_DATE} and {TBA_VENUE}; propose a Schedule Change to set them.
        </p>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        <button type="submit" disabled={busy} className={primary}>Add Ceremony</button>
      </form>
    </Page>
  );
}

function ScheduleRow({ label, value, muted }: { label: string; value: string; muted: boolean }) {
  return (
    <div className="flex items-start justify-between gap-4 px-4 py-3">
      <dt className="text-sm text-stone-500">{label}</dt>
      <dd className={muted ? "text-right text-base italic text-stone-500" : "text-right text-base font-medium text-stone-900"}>{value}</dd>
    </div>
  );
}

function CeremonyDetail({ id }: { id: string }) {
  const access = useMyAccess();
  const kinds = useKinds();
  const [ceremony, setCeremony] = useState<Detail | null>(null);
  const [missing, setMissing] = useState(false);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [kind, setKind] = useState("");
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);

  useEffect(() => {
    let live = true;
    apiFetch(`/ceremonies/${id}`)
      .then(async (response) => {
        if (!live) return;
        if (response.status === 404) return setMissing(true);
        if (response.ok) setCeremony(await response.json());
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id]);

  if (missing) return <Page eyebrow="Ceremony" title="Not found" back={{ to: "/ceremonies", label: "Ceremonies" }}><p role="alert">{PROBLEMS.not_found}</p></Page>;
  if (!ceremony) return <Page eyebrow="Ceremony" title="…" back={{ to: "/ceremonies", label: "Ceremonies" }}>{null}</Page>;
  const maySetUp = access?.permissions.includes("manage_setup");
  const boss = access?.role === "super_admin";

  function startEditing() {
    setName(ceremony!.name);
    setKind(ceremony!.kind);
    setMessage(null);
    setEditing(true);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const changes: Record<string, string> = {};
    if (name !== ceremony!.name) changes.name = name;
    if (kind !== ceremony!.kind) changes.kind = kind;
    const response = await apiFetch(`/ceremonies/${id}`, { method: "PATCH", body: JSON.stringify(changes) });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) return setMessage({ kind: "alert", text: problem(body.error) });
    setCeremony((c) => (c ? { ...c, ...body } : c));
    setEditing(false);
    if (body.kind_city_differs) {
      const kindCity = kinds?.find((k) => k.key === body.kind)?.default_city;
      setMessage({ kind: "status", text: `Saved. ${body.name} is still in ${body.city}${kindCity ? `; ${body.kind_label} Ceremonies usually start in ${kindCity}` : ""}. If it should move, propose a Schedule Change.` });
    } else setMessage({ kind: "status", text: "Saved." });
  }

  return (
    <Page eyebrow={ceremony.kind_label} title={ceremony.name} back={{ to: "/ceremonies", label: "Ceremonies" }}>
      <dl data-testid="schedule" aria-label="Schedule" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        <ScheduleRow label="Date" value={ceremony.date ? dayText(ceremony.date) : TBA_DATE} muted={!ceremony.date} />
        <ScheduleRow label="Start time" value={ceremony.start_time ? timeText(ceremony.start_time) : "Not set"} muted={!ceremony.start_time} />
        <ScheduleRow label="Venue" value={ceremony.venue ?? TBA_VENUE} muted={!ceremony.venue} />
        <ScheduleRow label="City" value={ceremony.city} muted={false} />
      </dl>
      {message && <p role={message.kind} className={message.kind === "alert" ? "text-sm text-red-700" : "rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-800"}>{message.text}</p>}
      {ceremony.has_proposed_change && (
        <div className="flex flex-col gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3">
          <p className="text-sm text-amber-900">A Schedule Change is waiting for the Super Admin.</p>
          <Go to={boss && ceremony.proposed_change_id ? `/schedule-changes/${ceremony.proposed_change_id}` : "/schedule-changes"} className="text-sm font-medium text-rose-700">
            {boss ? "Check and confirm it" : "See it"}
          </Go>
        </div>
      )}
      {(boss || (mayPropose(access?.permissions) && !ceremony.has_proposed_change)) && (
        <Go to={`/ceremonies/${id}/propose`} className={secondary}>{boss ? "Change the schedule" : "Propose a Schedule Change"}</Go>
      )}
      {access?.permissions?.includes("manage_invitations") && <Go to={`/ceremonies/${id}/invited`} className={secondary}>Who is invited</Go>}
      {access?.permissions?.includes("manage_headcounts") && <Go to={`/ceremonies/${id}/headcounts`} className={secondary}>Vendors and Headcounts</Go>}
      {maySetUp && !editing && <button type="button" onClick={startEditing} className={secondary}>Edit name and Kind</button>}
      {editing && kinds && (
        <form onSubmit={save} className={card}>
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            Name
            <input className={input} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
          </label>
          <KindChoice kinds={kinds} value={kind} onChange={setKind} />
          <p className="text-sm text-stone-600">Changing the Kind never moves the Ceremony: its city stays {ceremony.city}.</p>
          <div className="flex gap-3">
            <button type="submit" className={`${primary} flex-1`}>Save</button>
            <button type="button" onClick={() => setEditing(false)} className={`${secondary} flex-1`}>Cancel</button>
          </div>
        </form>
      )}
      {mayReadLinks(access?.permissions) && (
        <section aria-labelledby="assets-heading" data-testid="assets-section" className="flex flex-col gap-3">
          <h2 id="assets-heading" className="text-lg font-semibold text-stone-900">Assets &amp; links</h2>
          <CeremonyAssets ceremonyId={id} />
          <ExternalLinks ceremonyId={id} permissions={access!.permissions} />
        </section>
      )}
      <section aria-labelledby="history-heading" className="flex flex-col gap-2">
        <h2 id="history-heading" className="text-lg font-semibold text-stone-900">Schedule history</h2>
        {ceremony.history.length === 0 && <p className="text-sm text-stone-500">No Schedule Change has been confirmed yet.</p>}
        {ceremony.history.map((h) => (
          <article key={h.id} data-testid="schedule-history" className={`${card} gap-1`}>
            <ChangeLines change={h} />
            <p className="text-sm text-stone-500">Proposed by {h.proposed_by} · Confirmed by {h.confirmed_by} · {whenDone(h.confirmed_at)}</p>
            {h.reason && <p className="text-sm text-stone-700">Reason: {h.reason}</p>}
          </article>
        ))}
      </section>
    </Page>
  );
}
