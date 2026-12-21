import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { dayText, TBA_DATE } from "./ceremonyText";
import { problemOf, SIDE_LABELS } from "./householdLabels";
import { NoPermission } from "./NoPermission";
import { type OverrideMark, OverrideMarker } from "./OverrideMarker";
import { card, Go, input, primary, secondary } from "./ui";

// A Ceremony's Invited screen at /ceremonies/<id>/invited (Spec 3.3, #173): invited counts (a
// ceiling, not a Headcount), the invited Households within the Admin's reach, and bulk invite or
// uninvite by filters with a preview, applied all or nothing. Every number comes from the API's
// Invitation resolver. The Default Invitation switch (#174) invites every Household accepted from
// then on, and can catch up the ones already accepted through the same preview. Staff screen, English only.

type Row = { id: string; name: string; default_side: string; guests_invited: number; guests_total: number; excluded: number; individual: number; override?: OverrideMark };
type Invited = {
  ceremony: { id: string; name: string; date: string | null };
  default_invitation?: { on: boolean; since: string | null };
  counts: { households: number; guests: number; by_side: { bride: number; groom: number }; excluded: number; individual: number };
  total: number;
  households: Row[];
};
type Preview = { action: "invite" | "end"; households: number; guests: number; skipped: { id: string; name: string; reason: string }[]; preview_token: string };

const PAGE = 50;
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export function previewText(p: Preview): string {
  const skipped = p.skipped.length ? `; ${p.skipped.length} ${p.action === "invite" ? "already invited" : "not invited"}` : "";
  return `${plural(p.households, "Household")}, ${plural(p.guests, "Guest")}${skipped}`;
}

export function CeremonyInvited({ ceremonyId }: { ceremonyId: string }) {
  const [data, setData] = useState<Invited | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "refused" | "missing">("loading");
  const [action, setAction] = useState<"invite" | "end">("invite");
  const [side, setSide] = useState("");
  const [city, setCity] = useState("");
  const [nowhere, setNowhere] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [turningOn, setTurningOn] = useState(false);

  const [reloads, setReloads] = useState(0);

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/ceremonies/${ceremonyId}/invited?limit=${PAGE}&offset=0`);
      if (!live) return;
      if (response.status === 403) return setState("refused");
      if (!response.ok) return setState("missing");
      setData(await response.json());
      setState("ready");
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [ceremonyId, reloads]);

  const reload = () => setReloads((n) => n + 1);

  async function more(offset: number) {
    const response = await apiFetch(`/ceremonies/${ceremonyId}/invited?limit=${PAGE}&offset=${offset}`);
    if (!response.ok) return;
    const body: Invited = await response.json();
    setData((before) => (before ? { ...body, households: [...before.households, ...body.households] } : body));
  }

  async function ask() {
    setBusy(true);
    setMessage(null);
    const body: Record<string, unknown> = { action };
    if (side) body.side = side;
    if (city.trim()) body.home_city = city.trim();
    if (nowhere) body.not_invited_anywhere = true;
    const response = await apiFetch(`/ceremonies/${ceremonyId}/invited/preview`, { method: "POST", body: JSON.stringify(body) });
    setBusy(false);
    if (response.ok) setPreview(await response.json());
    else setMessage({ kind: "alert", text: await problemOf(response, { home_city: "Home city" }) });
  }

  async function setDefault(on: boolean, inviteExisting = false) {
    setBusy(true);
    setMessage(null);
    const response = await apiFetch(`/ceremonies/${ceremonyId}/default-invitation`, { method: "PUT", body: JSON.stringify({ on, invite_existing: inviteExisting }) });
    setBusy(false);
    setTurningOn(false);
    if (!response.ok) return setMessage({ kind: "alert", text: await problemOf(response) });
    const body = await response.json();
    if (body.preview) {
      setAction("invite");
      setPreview(body.preview);
    }
    setMessage({ kind: "status", text: on ? "Default Invitation is on: every Household accepted from now on is invited." : "Default Invitation is off. Nobody was uninvited." });
    reload();
  }

  async function go() {
    if (!preview) return;
    setBusy(true);
    const response = await apiFetch(`/ceremonies/${ceremonyId}/invited/apply`, { method: "POST", body: JSON.stringify({ preview_token: preview.preview_token }) });
    setBusy(false);
    if (response.ok) {
      const done = await response.json();
      setPreview(null);
      setMessage({ kind: "status", text: `${done.action === "invite" ? "Invited" : "Uninvited"} ${plural(done.applied, "Household")}.` });
      reload();
    } else if (response.status === 409) {
      setPreview(null);
      setMessage({ kind: "alert", text: "Something changed since the preview, so nothing was done. Preview again." });
    } else setMessage({ kind: "alert", text: await problemOf(response) });
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-5 px-4 py-8">
      <header>
        <Go to={`/ceremonies/${ceremonyId}`} className="text-sm text-rose-700">← {data?.ceremony.name ?? "Ceremony"}</Go>
        <h1 className="mt-1 break-words text-2xl font-semibold text-stone-900">Invited{data ? ` to ${data.ceremony.name}` : ""}</h1>
        {data && <p className="text-sm text-stone-500">{data.ceremony.date ? dayText(data.ceremony.date) : TBA_DATE}</p>}
      </header>
      {state === "refused" && <NoPermission />}
      {state === "missing" && <p role="alert" className="text-base text-stone-700">That Ceremony isn't there.</p>}
      {data && (
        <>
          <section aria-label="Invited counts" data-testid="invited-counts" className={card}>
            <p className="text-lg font-semibold text-stone-900">{plural(data.counts.households, "Household")} · {plural(data.counts.guests, "Guest")}</p>
            <p className="text-sm text-stone-700">{SIDE_LABELS.bride}: {data.counts.by_side.bride} · {SIDE_LABELS.groom}: {data.counts.by_side.groom}</p>
            <p className="text-sm text-stone-700">{data.counts.excluded} left out · {data.counts.individual} invited alone</p>
            <p className="text-xs text-stone-500">A ceiling for the venue, not a Headcount: RSVPs aren't counted here. Only Households you can reach are counted.</p>
          </section>

          <section aria-labelledby="default-heading" className={card}>
            <h2 id="default-heading" className="text-lg font-semibold text-stone-900">Default Invitation</h2>
            <p data-testid="default-state" className="text-sm text-stone-700">
              {data.default_invitation?.on
                ? "On: every Household accepted from now on is invited automatically."
                : "Off: Households accepted from now on are not invited automatically."}
            </p>
            {data.default_invitation?.on ? (
              <button type="button" disabled={busy} onClick={() => setDefault(false)} className={secondary}>Turn off (nobody is uninvited)</button>
            ) : turningOn ? (
              <div className="flex flex-col gap-2">
                <p className="text-sm text-stone-800">Also invite the Households already accepted? You'll see a preview first.</p>
                <button type="button" disabled={busy} onClick={() => setDefault(true, true)} className={primary}>Turn on and preview the others</button>
                <button type="button" disabled={busy} onClick={() => setDefault(true)} className={secondary}>Turn on for new ones only</button>
                <button type="button" onClick={() => setTurningOn(false)} className="text-sm font-medium text-stone-600">Cancel</button>
              </div>
            ) : (
              <button type="button" onClick={() => setTurningOn(true)} className={secondary}>Turn on Default Invitation</button>
            )}
          </section>

          <section aria-labelledby="bulk-heading" className={card}>
            <h2 id="bulk-heading" className="text-lg font-semibold text-stone-900">Invite or uninvite many</h2>
            <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
              What to do
              <select className={input} value={action} onChange={(e) => { setAction(e.target.value as "invite" | "end"); setPreview(null); }}>
                <option value="invite">Invite</option>
                <option value="end">Uninvite</option>
              </select>
            </label>
            <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
              Side
              <select className={input} value={side} onChange={(e) => { setSide(e.target.value); setPreview(null); }}>
                <option value="">Both Sides</option>
                <option value="bride">{SIDE_LABELS.bride}</option>
                <option value="groom">{SIDE_LABELS.groom}</option>
              </select>
            </label>
            <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
              Home city
              <input className={input} value={city} maxLength={100} placeholder="Any city" onChange={(e) => { setCity(e.target.value); setPreview(null); }} />
            </label>
            <label className="flex items-center gap-2 text-sm text-stone-700">
              <input type="checkbox" checked={nowhere} onChange={(e) => { setNowhere(e.target.checked); setPreview(null); }} className="h-5 w-5 accent-rose-700" />
              Only Households invited to no Ceremony yet
            </label>
            {preview ? (
              <div data-testid="bulk-preview" className="flex flex-col gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3">
                <p className="text-base font-medium text-stone-900">{previewText(preview)}</p>
                {preview.skipped.length > 0 && (
                  <p className="break-words text-sm text-stone-700">Skipped: {preview.skipped.map((s) => s.name).join(", ")}</p>
                )}
                {preview.households > 0 ? (
                  <button type="button" disabled={busy} onClick={go} className={primary}>
                    {preview.action === "invite" ? "Invite" : "Uninvite"} {plural(preview.households, "Household")}
                  </button>
                ) : (
                  <p className="text-sm text-stone-700">Nothing to change.</p>
                )}
                <button type="button" onClick={() => setPreview(null)} className={secondary}>Cancel</button>
              </div>
            ) : (
              <button type="button" disabled={busy} onClick={ask} className={secondary}>Preview</button>
            )}
            {message && <p role={message.kind} className={message.kind === "alert" ? "text-sm text-rose-700" : "text-sm text-stone-800"}>{message.text}</p>}
          </section>

          <section aria-labelledby="invited-heading" className="flex flex-col gap-3">
            <h2 id="invited-heading" className="text-lg font-semibold text-stone-900">Invited Households <span className="text-sm font-normal text-stone-500">{data.total}</span></h2>
            {data.households.length === 0 ? (
              <p className="text-base text-stone-600">Nobody is invited yet.</p>
            ) : (
              <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
                {data.households.map((h) => (
                  <li key={h.id} data-testid="invited-household">
                    <Go to={`/households/${h.id}`} className="flex flex-col gap-0.5 px-4 py-3">
                      <span className="break-words text-base font-medium text-stone-900">{h.name}</span>
                      <span className="text-sm text-stone-600">
                        {h.guests_invited} of {h.guests_total} Guests{h.excluded ? ` · ${h.excluded} left out` : ""}{h.individual ? ` · ${h.individual} invited alone` : ""}
                      </span>
                      <OverrideMarker mark={h.override} />
                    </Go>
                  </li>
                ))}
              </ul>
            )}
            {data.households.length < data.total && (
              <button type="button" onClick={() => more(data.households.length)} className={secondary}>Show more</button>
            )}
          </section>
        </>
      )}
    </main>
  );
}
