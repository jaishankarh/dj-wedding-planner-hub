import { useSyncExternalStore } from "react";

// A new version of the app waits for the person (Spec 8.2, #259). The service worker's
// registration (registerServiceWorker.ts) says when one is waiting; the Update banner
// applies it only when tapped, so a deploy never reloads a screen in the middle of a pickup.

let apply: (() => Promise<void>) | null = null;
const listeners = new Set<() => void>();
const changed = () => listeners.forEach((l) => l());

/** A new version is installed and waiting; `applyIt` activates it and reloads the page. */
export function updateReady(applyIt: () => Promise<void>) {
  apply = applyIt;
  changed();
}

/** Hides the banner until the next new version (Later), and resets between tests. */
export function forgetUpdate() {
  apply = null;
  changed();
}

export async function applyUpdate() {
  await apply?.();
}

export function useUpdateWaiting(): boolean {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => apply !== null,
  );
}
