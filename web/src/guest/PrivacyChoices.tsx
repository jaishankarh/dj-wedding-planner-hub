import { useEffect, useState } from "react";
import { linkFetch, linkToken } from "../api";
import { HealthNotes } from "./HealthNotes";
import type { LinkConsent, LinkHomeData } from "./linkTypes";
import { useT } from "./useT";
import { YourConsents } from "./YourConsents";

// Health Notes and Your consents on a link page (Spec 4.1, #210). Both come from the Consents this link
// may see: a live Health Note consent means a note is saved. A Guest Link acts for its own Guest only.

export function PrivacyChoices({ home, onStale }: { home: LinkHomeData; onStale: () => void }) {
  const t = useT();
  const [consents, setConsents] = useState<LinkConsent[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [reads, setReads] = useState(0);
  const token = linkToken(window.location.hash) ?? "";
  const reload = () => setReads((n) => n + 1);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const response = await linkFetch("/link/consents", token);
        const found = response.ok ? (await response.json()).consents : null;
        if (!live) return;
        setFailed(!Array.isArray(found));
        if (Array.isArray(found)) setConsents(found as LinkConsent[]);
      } catch {
        if (live) setFailed(true);
      }
    })();
    return () => {
      live = false;
    };
  }, [token, reads]);

  if (failed) {
    return (
      <div role="alert" className="flex flex-col items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-4">
        <p className="text-base text-stone-800">{t("guest.fallback.error")}</p>
        <button type="button" onClick={reload} className="min-h-11 rounded-lg bg-stone-900 px-4 text-base font-semibold text-white">
          {t("guest.fallback.retry")}
        </button>
      </div>
    );
  }

  // A Guest Link acts for its own Guest and the children, who have no link of their own.
  const self = home.guests.find((g) => g.id === home.opens_on) ?? null;
  const guests = self ? home.guests.filter((g) => g === self || g.age_group !== "adult") : home.guests;
  const adults = home.guests.filter((g) => g.age_group === "adult");
  const live = consents?.filter((c) => !c.withdrawn_at && c.guest) ?? [];
  const saved = consents && new Set(live.filter((c) => c.kind === "health_note").map((c) => c.guest!.id));
  const agreed = new Set(live.filter((c) => c.kind === "guardian" && c.current).map((c) => c.guest!.id));
  return (
    <>
      <HealthNotes guests={guests} adults={adults} self={self} agreed={agreed} saved={saved} token={token} onChanged={reload} onStale={onStale} />
      <YourConsents consents={consents} token={token} onChanged={reload} onStale={onStale} />
    </>
  );
}
