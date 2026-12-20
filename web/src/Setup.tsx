import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { dayText, TBA_DATE, type Programme } from "./ceremonyText";
import { NoPermission } from "./NoPermission";
import "./setupSectionList";
import { sectionsFor } from "./setupSections";
import { Go, Page, card } from "./ui";
import { useMyAccess } from "./useMyAccess";

// The Setup Panel home (Spec 3.1): C at the top, then each registered section the person may use.

export function Setup() {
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

  // Anyone holding the Permission of at least one section may come in (Manage Bookings: the Unpinned queue).
  if (access && sectionsFor(access.permissions).length === 0) {
    return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;
  }
  const undated = programme?.undated_count ?? 0;
  return (
    <Page eyebrow="Setup Panel" title="Setup" back={{ to: "/", label: "Home" }}>
      <section aria-label="The schedule" className={card}>
        <p className="text-sm text-stone-500">C, the first Ceremony</p>
        <p data-testid="setup-c" className="text-xl font-semibold text-stone-900">
          {programme ? (programme.first_ceremony_date ? dayText(programme.first_ceremony_date) : TBA_DATE) : "…"}
        </p>
        {programme && (
          <p data-testid="setup-undated" className="text-sm text-stone-600">
            {undated === 0 ? "Every Ceremony has a date." : undated === 1 ? "1 Ceremony still has no date." : `${undated} Ceremonies still have no date.`}
          </p>
        )}
      </section>
      <nav aria-label="Setup sections" className="flex flex-col gap-3">
        {access &&
          sectionsFor(access.permissions).map((s) => (
            <Go key={s.key} to={s.path} className={`${card} text-left`}>
              <span className="text-base font-semibold text-stone-900">{s.title}</span>
              <span className="text-sm text-stone-600">{s.description}</span>
            </Go>
          ))}
      </nav>
    </Page>
  );
}
