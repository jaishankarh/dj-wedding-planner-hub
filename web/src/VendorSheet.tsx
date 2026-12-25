import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { dayText } from "./ceremonyText";
import { DIET_LABELS, FOOD_NEED_LABELS } from "./householdLabels";
import { NoPermission } from "./NoPermission";
import { card, Page, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// The Vendor sheet (Spec 6c.1, #325) at /ceremonies/<id>/vendor-sheet/<vendor>: what one Vendor is given,
// for staff to print or download and share themselves (the app sends Vendors nothing). Finalized numbers
// only; counts only, no names of people and no Side split.

type Split = { by_diet: Record<string, number>; by_food_need: Record<string, number>; plates: Record<string, number> | null };
type Sheet = {
  vendor: { id: string; name: string };
  ceremony: { name: string; date: string | null; city: string };
  items: { item_id: string; name: string; finalized: boolean; number: number | null; split: Split | null; finalized_at: string | null }[];
};

const PLATE_LABELS: Record<string, string> = { adult: "Adult plates", child: "Child plates", infant: "Infants (no plate)" };
const PARTS = [
  { key: "by_diet", title: "Diet", labels: DIET_LABELS as Record<string, string> },
  { key: "by_food_need", title: "Food Need", labels: FOOD_NEED_LABELS as Record<string, string> },
  { key: "plates", title: "Plates", labels: PLATE_LABELS },
] as const;

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });

function Counts({ split }: { split: Split }) {
  return (
    <>
      {PARTS.map(({ key, title, labels }) => {
        const counts = split[key] ?? {};
        const shown = Object.keys(labels).filter((name) => counts[name] > 0); // in the labels' order
        return shown.length === 0 ? null : (
          <div key={key}>
            <h3 className="text-xs font-medium uppercase tracking-wide text-stone-500">{title}</h3>
            <dl className="divide-y divide-stone-100">
              {shown.map((name) => (
                <div key={name} className="flex justify-between py-1 text-sm text-stone-900">
                  <dt>{labels[name]}</dt>
                  <dd className="tabular-nums">{counts[name]}</dd>
                </div>
              ))}
            </dl>
          </div>
        );
      })}
    </>
  );
}

export function VendorSheet({ ceremonyId, vendorId }: { ceremonyId: string; vendorId: string }) {
  const access = useMyAccess();
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [error, setError] = useState("");
  const path = `/vendors/${vendorId}/sheet?ceremony=${ceremonyId}`;
  const back = { to: `/ceremonies/${ceremonyId}/headcounts`, label: "Vendors and Headcounts" };

  useEffect(() => {
    let live = true;
    apiFetch(path)
      .then(async (r) => {
        if (!live) return;
        if (r.ok) return setSheet(await r.json());
        if (r.status !== 403) setError(r.status === 404 ? "That Vendor doesn't serve this Ceremony." : "That didn't work. Try again.");
      })
      .catch(() => live && setError("That didn't work. Try again."));
    return () => {
      live = false;
    };
  }, [path]);

  if (access && !access.permissions.includes("manage_headcounts")) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  if (!sheet)
    return (
      <Page eyebrow="Vendor sheet" title={error ? "Not found" : "…"} back={back}>
        {error ? <p role="alert">{error}</p> : null}
      </Page>
    );
  const { vendor, ceremony, items } = sheet;
  return (
    <Page eyebrow="Vendor sheet" title={vendor.name} back={back}>
      <p className="-mt-3 text-base text-stone-800">
        {ceremony.name} · {ceremony.date ? dayText(ceremony.date) : "Date to be announced"} · {ceremony.city}
      </p>
      {items.length === 0 && <p className="text-sm text-stone-500">No Headcount Item is linked to this Vendor yet.</p>}
      <ul className="flex flex-col gap-3">
        {items.map((item) => (
          <li key={item.item_id} data-testid="sheet-item" className={`${card} break-inside-avoid`}>
            <h2 className="text-base font-semibold text-stone-900">{item.name}</h2>
            {item.finalized && item.split && item.finalized_at ? (
              <>
                <p className="text-3xl font-semibold tabular-nums text-stone-900">{item.number}</p>
                <Counts split={item.split} />
                <p className="text-xs text-stone-500">Finalized {when(item.finalized_at)} IST</p>
              </>
            ) : (
              <p className="text-sm font-medium text-amber-900">Not final yet</p>
            )}
          </li>
        ))}
      </ul>
      <div className="flex gap-3 print:hidden">
        <button type="button" onClick={() => window.print()} className={`${primary} flex-1`}>Print</button>
        <a href={`/api${path}&format=csv`} download className={`${secondary} flex-1`}>Download CSV</a>
      </div>
      <p className="text-sm text-stone-500 print:hidden">Share it with the Vendor yourself: the app sends them nothing.</p>
    </Page>
  );
}
