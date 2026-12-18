import { useEffect, useState } from "react";

// Staff/system chrome: English only. The environment comes from /config.json (written by
// the deploy), never from the build, so one bundle serves staging and production.

/** "staging" -> the TEST banner, "dev" -> a small DEV marker, anything else (production) -> nothing. */
export function EnvBanner() {
  const [environment, setEnvironment] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    (async () => {
      const res = await fetch("/config.json", { cache: "no-store" });
      const body = res.ok ? await res.json().catch(() => null) : null;
      if (live && body && typeof body.environment === "string") setEnvironment(body.environment);
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  if (environment === "staging")
    return (
      <div
        role="note"
        aria-label="Environment"
        className="sticky top-0 z-50 bg-amber-400 px-4 py-2 text-center text-sm font-semibold text-stone-900"
      >
        TEST <span className="font-normal">· test site, nothing here is real</span>
      </div>
    );
  if (environment === "dev")
    return (
      <div
        role="note"
        aria-label="Environment"
        className="sticky top-0 z-50 bg-stone-200 px-4 py-0.5 text-center text-xs font-medium tracking-widest text-stone-600"
      >
        DEV
      </div>
    );
  return null;
}
