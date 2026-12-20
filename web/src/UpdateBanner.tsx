import { applyUpdate, forgetUpdate, useUpdateWaiting } from "./appUpdate";

// Staff chrome (English): shown on every staff screen when a new version is waiting (#259).
// Guest pages never show it; their new version takes over the next time they open the link.

export function UpdateBanner() {
  const waiting = useUpdateWaiting();
  if (!waiting) return null;
  return (
    <div role="status" className="sticky top-0 z-20 flex items-center gap-3 bg-stone-900 px-4 py-3 text-sm text-white">
      <p className="flex-1">A new version of the app is ready.</p>
      <button type="button" onClick={forgetUpdate} className="rounded-lg px-3 py-2 text-stone-300">
        Later
      </button>
      <button type="button" onClick={() => void applyUpdate()} className="rounded-lg bg-white px-3 py-2 font-medium text-stone-900">
        Update
      </button>
    </div>
  );
}
