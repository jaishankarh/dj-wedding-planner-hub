import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { type OverrideMark, OverrideMarker } from "./OverrideMarker";
import { useMyAccess } from "./useMyAccess";
import { dayText, TBA_DATE } from "./ceremonyText";
import { problemOf } from "./householdLabels";
import { primary, secondary } from "./ui";

// The Invitations section on the Admin's Household screen (Spec 3.3, #169): every Ceremony with
// whether this Household is invited, one tap to invite it, a confirmation before ending. Who in the
// Household is invited comes from the API's Invitation resolver, never worked out here. Under an
// invited Ceremony, a tick per Guest leaves them out (an Exclusion, #171), and a Guest added after an
// Invitation with Exclusions is flagged until an Admin has looked. One Guest can be invited alone (an
// Individual Invitation, #172). `readOnly` is the Inviter's view on their Circle Household (#175):
// who is invited, left out or invited alone, with nothing to change. A value the Super Admin
// overrode (#176) shows the shared marker and is read-only for everyone else; the Super Admin
// overrides or lifts a Household Invitation here. Staff screen, English only.

type Guest = {
  id: string; name: string; invited: boolean; source: "household" | "individual" | null; excluded: boolean; added_after_invitation: boolean;
  individually_invited: boolean; also_covered: boolean; exclusion_override?: OverrideMark; individual_override?: OverrideMark;
};
type Row = {
  ceremony: { id: string; name: string; date: string | null };
  invited: boolean;
  invitation: { how: string; at: string; by: { id: string; name: string } | null } | null;
  override?: OverrideMark;
  guests: Guest[];
};

function guestsText(row: Row): string {
  const invited = row.guests.filter((g) => g.invited).length;
  if (row.guests.length === 0) return "No Guests listed yet";
  if (!row.invited) return invited === 1 ? "1 Guest invited alone" : `${invited} Guests invited alone`;
  if (invited === row.guests.length) return invited === 1 ? "The 1 Guest" : `All ${invited} Guests`;
  return `${invited} of ${row.guests.length} Guests`;
}

function names(guests: Guest[]): string {
  return guests.map((g) => g.name).join(", ");
}

export function HouseholdInvitations({ householdId, readOnly = false }: { householdId: string; readOnly?: boolean }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [ending, setEnding] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [overriding, setOverriding] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [reloads, setReloads] = useState(0);
  const access = useMyAccess();
  const boss = access?.role === "super_admin";

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch(`/households/${householdId}/invitations`);
      if (live && response.ok) setRows((await response.json()).ceremonies ?? null);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, [householdId, reloads]);

  async function overrideTo(ceremonyId: string, invited: boolean) {
    setBusy(true);
    setProblem("");
    const body = { kind: "household_invitation", target: `${householdId}:${ceremonyId}`, value: { invited }, ...(reason.trim() ? { reason: reason.trim() } : {}) };
    const response = await apiFetch("/overrides", { method: "POST", body: JSON.stringify(body) });
    setBusy(false);
    if (response.ok) {
      setOverriding(null);
      setReason("");
      setReloads((n) => n + 1);
    } else setProblem(await problemOf(response));
  }

  async function lift(ceremonyId: string) {
    setBusy(true);
    const response = await apiFetch(`/overrides/household_invitation/${householdId}:${ceremonyId}/lift`, { method: "POST", body: "{}" });
    setBusy(false);
    if (response.ok) setReloads((n) => n + 1);
    else setProblem(await problemOf(response));
  }

  async function change(path: string, body: unknown) {
    setBusy(true);
    setProblem("");
    const response = await apiFetch(path, { method: "POST", body: JSON.stringify(body) });
    setBusy(false);
    if (response.ok) {
      setRows((await response.json()).ceremonies);
      setEnding(null);
    } else setProblem(await problemOf(response));
  }

  if (rows === null) return null;
  return (
    <section aria-labelledby="invitations-heading" className="flex flex-col gap-3">
      <h2 id="invitations-heading" className="text-lg font-semibold text-stone-900">
        Invitations <span className="text-sm font-normal text-stone-500">{rows.filter((r) => r.invited).length} of {rows.length}</span>
      </h2>
      {rows.length === 0 ? (
        <p className="text-base text-stone-600">{readOnly ? "No Ceremonies yet." : "No Ceremonies yet. Add them in Setup."}</p>
      ) : (
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {rows.map((row) => (
            <li key={row.ceremony.id} data-testid={`invitation-${row.ceremony.id}`} className="flex flex-col gap-2 px-4 py-3">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="break-words text-base font-medium text-stone-900">{row.ceremony.name}</p>
                  <p className="text-sm text-stone-500">{row.ceremony.date ? dayText(row.ceremony.date) : TBA_DATE}</p>
                </div>
                <span className={`shrink-0 rounded-full px-2 py-0.5 text-sm font-medium ${row.invited ? "bg-emerald-100 text-emerald-800" : "bg-stone-100 text-stone-600"}`}>
                  {row.invited ? "Invited" : "Not invited"}
                </span>
              </div>
              <OverrideMarker mark={row.override} />
              {row.invited && <p className="text-sm text-stone-700">{guestsText(row)}{row.invitation?.by ? ` · by ${row.invitation.by.name}` : ""}</p>}
              {!row.invited && row.guests.some((g) => g.individually_invited) && <p className="text-sm text-stone-700">{guestsText(row)}</p>}
              {readOnly && row.guests.some((g) => g.excluded) && (
                <p data-testid="left-out" className="break-words text-sm text-stone-700">Left out: {names(row.guests.filter((g) => g.excluded))}</p>
              )}
              {readOnly && row.guests.some((g) => g.individually_invited) && (
                <p data-testid="invited-alone" className="break-words text-sm text-stone-700">Invited alone: {names(row.guests.filter((g) => g.individually_invited))}</p>
              )}
              {!readOnly && (
              <>
              {row.invited && row.guests.length > 1 && (
                <fieldset className="flex flex-col gap-1">
                  <legend className="text-sm text-stone-500">Leave out (Exclusions)</legend>
                  {row.guests.map((g) => (
                    <div key={g.id} className="flex flex-col">
                      <label className="flex items-center gap-2 text-base text-stone-800">
                        <input
                          type="checkbox"
                          className="h-5 w-5"
                          checked={g.excluded}
                          disabled={busy || g.individually_invited || (!!g.exclusion_override && !boss)}
                          aria-label={`Leave ${g.name} out of ${row.ceremony.name}`}
                          onChange={() =>
                            g.excluded
                              ? change(`/households/${householdId}/invitations/${row.ceremony.id}/exclusions/${g.id}/end`, { how: "app" })
                              : change(`/households/${householdId}/invitations/${row.ceremony.id}/exclusions`, { guest_id: g.id, how: "app" })
                          }
                        />
                        <span className={g.excluded ? "text-stone-500 line-through" : ""}>{g.name}</span>
                      </label>
                      {g.exclusion_override && <span className="ml-7"><OverrideMarker mark={g.exclusion_override} /></span>}
                      {g.individually_invited && (
                        <p className="ml-7 text-sm text-stone-600">Invited alone · also covered by the Household Invitation</p>
                      )}
                      {g.added_after_invitation && (
                        <p data-testid="added-after" className="ml-7 flex flex-wrap items-center gap-2 text-sm text-amber-800">
                          Added after the Invitation
                          <button
                            type="button"
                            disabled={busy}
                            aria-label={`Mark ${g.name} as looked at for ${row.ceremony.name}`}
                            onClick={() => change(`/households/${householdId}/guests/${g.id}/invitation-review`, { ceremony_id: row.ceremony.id, how: "app" })}
                            className="font-medium text-rose-700"
                          >
                            Looked at it
                          </button>
                        </p>
                      )}
                    </div>
                  ))}
                </fieldset>
              )}
              {!row.invited && row.guests.length > 0 && (
                <details open={row.guests.some((g) => g.individually_invited)} className="text-sm">
                  <summary className="cursor-pointer text-stone-600">Invite someone alone</summary>
                  <ul className="mt-1 flex flex-col gap-1">
                    {row.guests.map((g) => (
                      <li key={g.id} className="flex items-center justify-between gap-2">
                        <span className="text-base text-stone-800">{g.name}{g.individually_invited ? " · invited alone" : ""}</span>
                        {g.individual_override && !boss ? (
                          <OverrideMarker mark={g.individual_override} />
                        ) : g.individually_invited ? (
                          <button type="button" disabled={busy} aria-label={`End ${g.name}'s own Invitation to ${row.ceremony.name}`} onClick={() => change(`/households/${householdId}/guests/${g.id}/individual-invitations/${row.ceremony.id}/end`, { how: "app" })} className="shrink-0 font-medium text-rose-700">
                            End
                          </button>
                        ) : (
                          <button type="button" disabled={busy} aria-label={`Invite ${g.name} alone to ${row.ceremony.name}`} onClick={() => change(`/households/${householdId}/guests/${g.id}/individual-invitations`, { ceremony_id: row.ceremony.id, how: "app" })} className="shrink-0 font-medium text-rose-700">
                            Invite alone
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {boss && (overriding === row.ceremony.id ? (
                <div className="flex flex-col gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3">
                  <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
                    Reason (only you see it)
                    <input className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
                  </label>
                  <button type="button" disabled={busy} onClick={() => overrideTo(row.ceremony.id, true)} className={secondary}>Set as Invited</button>
                  <button type="button" disabled={busy} onClick={() => overrideTo(row.ceremony.id, false)} className={secondary}>Set as Not invited</button>
                  <button type="button" onClick={() => setOverriding(null)} className="text-sm font-medium text-stone-600">Cancel</button>
                </div>
              ) : row.override ? (
                <button type="button" disabled={busy} aria-label={`Lift the override on ${row.ceremony.name}`} onClick={() => lift(row.ceremony.id)} className="self-start text-sm font-medium text-amber-800">Lift override</button>
              ) : (
                <button type="button" aria-label={`Override the Invitation to ${row.ceremony.name}`} onClick={() => setOverriding(row.ceremony.id)} className="self-start text-sm font-medium text-amber-800">Override</button>
              ))}
              {row.override && !boss ? (
                <p className="text-sm text-stone-600">Only the Super Admin can change this.</p>
              ) : ending === row.ceremony.id ? (
                <div className="flex flex-col gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3">
                  <p className="text-sm text-stone-800">End this Household's Invitation to {row.ceremony.name}? It may already have been sent to them. Its Exclusions end too. The change is kept in the history.</p>
                  <button type="button" disabled={busy} onClick={() => change(`/households/${householdId}/invitations/${row.ceremony.id}/end`, { how: "app" })} className={primary}>Yes, end it</button>
                  <button type="button" onClick={() => setEnding(null)} className={secondary}>Keep the Invitation</button>
                </div>
              ) : row.invited ? (
                <button type="button" aria-label={`End the Invitation to ${row.ceremony.name}`} onClick={() => setEnding(row.ceremony.id)} className="self-start text-sm font-medium text-rose-700">
                  End Invitation
                </button>
              ) : (
                <button type="button" aria-label={`Invite to ${row.ceremony.name}`} disabled={busy} onClick={() => change(`/households/${householdId}/invitations`, { ceremony_id: row.ceremony.id, how: "app" })} className={`${secondary} self-start py-2`}>
                  Invite
                </button>
              )}
              </>
              )}
            </li>
          ))}
        </ul>
      )}
      {readOnly && <p className="text-sm text-stone-500">Only an Admin can change who is invited. Ask your Reporting Admin.</p>}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </section>
  );
}
