import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { RsvpRequestCard } from "./RsvpAccess";
import { navigate } from "./router";
import { MyQuota } from "./Quotas";
import { PlanningRules } from "./Settings";

// My access: my Role and every Permission I hold, with where each came from. The Super Admin also
// sees each Role's default bundle. Descriptions come from the API's Permission registry.

type Held = { name: string; group: string; description: string; sources: string[]; scopes?: unknown[] };
type Mine = { role: string; role_label: string; permissions: string[]; held: Held[] };
type Bundle = { role: string; label: string; permissions: { name: string; group: string; description: string }[] };

const SOURCE_LABELS: Record<string, string> = {
  role: "Your Role",
  granted: "Given to you",
  via_request: "From a request",
};

export function MyAccess() {
  const [mine, setMine] = useState<Mine | null>(null);
  const [bundles, setBundles] = useState<Bundle[] | null>(null);

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch("/my-access");
      if (!live || !response.ok) return;
      const body: Mine = await response.json();
      setMine(body);
      if (!body.permissions?.includes("manage_people")) return; // the Role bundles are for whoever manages people
      const bundleResponse = await apiFetch("/role-bundles");
      if (live && bundleResponse.ok) setBundles((await bundleResponse.json()).roles);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }} className="text-sm text-rose-700">← Home</a>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">My access</h1>
        <p className="mt-1 text-base text-stone-600">
          Your Role: <span data-testid="my-role" className="font-medium text-stone-900">{mine?.role_label ?? "…"}</span>
        </p>
      </header>

      <section aria-labelledby="held-heading" className="flex flex-col gap-3">
        <h2 id="held-heading" className="text-lg font-semibold text-stone-900">What you can do</h2>
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {(mine?.held ?? []).map((h) => (
            <li key={h.name} data-testid="held" className="px-4 py-3">
              <p className="text-base text-stone-900">{h.description}</p>
              <p className="mt-1 flex flex-wrap gap-2 text-xs text-stone-500">
                <span>{h.group}</span>
                {h.sources.map((s) => (
                  <span key={s} className="rounded-full bg-rose-50 px-2 py-0.5 font-medium text-rose-700">{SOURCE_LABELS[s] ?? s}</span>
                ))}
              </p>
              {h.scopes && <p className="mt-1 text-xs text-stone-500">For: {h.scopes.map((s) => (Array.isArray(s) ? s.join(", ") : "everything")).join("; ")}</p>}
            </li>
          ))}
        </ul>
        {mine && mine.held.length === 0 && <p className="text-base text-stone-600">You don't hold any Permissions yet.</p>}
      </section>

      <RsvpRequestCard />

      <MyQuota />

      <PlanningRules />

      {bundles && (
        <section aria-labelledby="bundles-heading" className="flex flex-col gap-3">
          <h2 id="bundles-heading" className="text-lg font-semibold text-stone-900">Each Role's default bundle</h2>
          {bundles.map((b) => (
            <details key={b.role} data-testid="bundle" className="rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
              <summary className="text-base font-medium text-stone-900">{b.label} ({b.permissions.length})</summary>
              <ul className="mt-2 flex flex-col gap-2">
                {b.permissions.map((p) => (
                  <li key={p.name} className="text-sm text-stone-700">{p.description}</li>
                ))}
              </ul>
            </details>
          ))}
        </section>
      )}
    </main>
  );
}
