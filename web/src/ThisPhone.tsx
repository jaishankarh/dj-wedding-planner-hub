import { useEffect, useState, type ReactNode } from "react";
import { askToKeepStorage, readiness, type Readiness } from "./readiness";
import { navigate } from "./router";
import { useMyAccess } from "./useMyAccess";

// This phone (Spec 8.2, #259): any signed-in staff person checks, before the wedding days, that
// the app opens without signal and that the phone will keep what it saves. Works offline: it
// reads only the browser. Staff screen: English only.

const INSTALL_STEPS = {
  "ios-browser": "On iPhone or iPad, open this page in Safari, tap Share, then Add to Home Screen, and open the app from there.",
  "android-browser": "On Android, open the browser menu (⋮), tap Install app or Add to Home screen, and open the app from there.",
} as const;

export function ThisPhone() {
  const [state, setState] = useState<Readiness | null>(null);
  const access = useMyAccess();
  const canRecord = access?.permissions.includes("record_ops_events") ?? false;

  useEffect(() => {
    let live = true;
    readiness().then((r) => live && setState(r));
    return () => {
      live = false;
    };
  }, []);

  // Ask once the person holds Record Ops Events: their taps will wait on this phone (#261).
  const shouldAsk = canRecord && state !== null && state.storagePersisted === false;
  useEffect(() => {
    if (!shouldAsk) return;
    let live = true;
    askToKeepStorage().then((kept) => live && kept && setState((s) => (s ? { ...s, storagePersisted: true } : s)));
    return () => {
      live = false;
    };
  }, [shouldAsk]);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }} className="text-sm text-rose-700">← Home</a>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">This phone</h1>
        <p className="mt-1 text-base text-stone-600">Check these before the wedding days, where you have signal.</p>
      </header>

      <dl className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        <Row label="Opens without signal" testId="offline-ready">
          {state === null ? "…" : state.offlineReady ? "Yes" : "Not yet"}
        </Row>
        <Row label="Keeps the app's saved data" testId="storage-kept">
          {state === null ? "…" : state.storagePersisted === true ? "Yes" : state.storagePersisted === false ? "No" : "Can't tell"}
        </Row>
        <Row label="Opened from" testId="opened-in">
          {state === null ? "…" : state.standalone ? "Home screen" : "Browser"}
        </Row>
      </dl>

      {state && !state.offlineReady && (
        <p className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          The app is still saving itself to this phone. Keep it open for a minute where you have signal, then check again.
        </p>
      )}
      {state?.storagePersisted === false && (
        <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          This phone may clear the app's saved data when it runs low on space. Add the app to your home screen and open it from there.
        </p>
      )}
      {state?.platformHint && (
        <section aria-labelledby="install-heading" className="flex flex-col gap-2">
          <h2 id="install-heading" className="text-lg font-semibold text-stone-900">Add the app to your home screen</h2>
          <p className="text-base text-stone-700">{INSTALL_STEPS[state.platformHint]}</p>
        </section>
      )}
    </main>
  );
}

function Row({ label, testId, children }: { label: string; testId: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-3">
      <dt className="text-sm text-stone-500">{label}</dt>
      <dd data-testid={testId} className="text-right text-base font-medium text-stone-900">{children}</dd>
    </div>
  );
}
