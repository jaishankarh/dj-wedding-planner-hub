import { registerSW } from "virtual:pwa-register";
import { updateReady } from "./appUpdate";

// Registers the service worker of the Installable Web App (Spec 8.2, #259). Only the production
// build has one (vite-plugin-pwa); `vite` dev and the unit tests never register it.
// A new version is installed in the background and waits; the Update banner activates it.
// The app checks for one every hour while open, and whenever the phone comes back to it.

const HOURLY = 60 * 60 * 1000;

export function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  const update = registerSW({
    onNeedRefresh: () => updateReady(() => update(true)),
    onRegisteredSW: (_url, registration) => {
      if (!registration) return;
      const check = () => void registration.update().catch(() => undefined);
      setInterval(check, HOURLY);
      document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && check());
    },
  });
}
