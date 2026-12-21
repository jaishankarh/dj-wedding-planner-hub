import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { AccessPanel } from "./Access";
import { AddPerson, PersonActions, type Person } from "./PeopleManage";
import { ROLE_LABELS } from "./roles";
import { NoPermission } from "./NoPermission";
import { navigate } from "./router";
import { CirclesPanel, useCirclePeople } from "./CirclesAdmin";

// People: the Super Admin sees who is on the staff and adds, changes and deactivates people (PeopleManage.tsx);
// Admins and the Super Admin (Manage Circles) also get the Inviters' Circles panel (CirclesAdmin.tsx, #131).

export function People() {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [refused, setRefused] = useState(false);
  const circles = useCirclePeople();

  async function load(live: () => boolean = () => true) {
    const response = await apiFetch("/people");
    if (!live()) return;
    if (response.status === 403) return setRefused(true);
    if (response.ok) setPeople((await response.json()).people);
  }

  useEffect(() => {
    let live = true;
    (async () => load(() => live))().catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }} className="text-sm text-rose-700">← Home</a>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">People</h1>
      </header>

      {refused && circles === false ? (
        <NoPermission />
      ) : (
        <>
          {!refused && <AddPerson people={people ?? []} onAdded={() => load()} />}
          {circles && <CirclesPanel people={circles} />}

          {!refused && <ul aria-label="Staff" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
            {(people ?? []).map((p) => (
              <li key={p.id} data-testid="person" className="px-4 py-3">
                <p className="flex items-center justify-between gap-3 text-base font-medium text-stone-900">
                  {p.name}
                  <span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">{ROLE_LABELS[p.role] ?? p.role}</span>
                </p>
                <p className="break-all text-sm text-stone-500">{p.email}</p>
                {p.role === "inviter" && p.reports_to && (
                  <p className="text-sm text-stone-500">Reports to {(people ?? []).find((a) => a.id === p.reports_to)?.name ?? "an Admin"}</p>
                )}
                {!p.active && <p className="text-sm text-stone-500">Deactivated</p>}
                <PersonActions key={`${p.id}-${p.role}-${p.active}-${p.reports_to}`} person={p} people={people ?? []} onChanged={() => load()} />
              </li>
            ))}
          </ul>}

          {!refused && <AccessPanel />}
        </>
      )}
    </main>
  );
}
