// Device readiness (Spec 8.2, #259): is this phone ready to work without signal? Read from the
// browser's own answers; shown on This phone. The Offline Action Queue's count joins it (#261).

export type PlatformHint = "ios-browser" | "android-browser" | null;

export type Readiness = {
  /** A service worker is active, so the app shell opens with no signal. */
  offlineReady: boolean;
  /** The browser agreed to keep the app's storage (null: it can't say). */
  storagePersisted: boolean | null;
  /** Opened from the home screen rather than in a browser tab. */
  standalone: boolean;
  platformHint: PlatformHint;
};

type Device = {
  navigator: {
    userAgent: string;
    maxTouchPoints: number;
    serviceWorker?: { getRegistration(): Promise<{ active?: unknown } | undefined> };
    storage?: { persisted?(): Promise<boolean> };
  };
  matchMedia(query: string): { matches: boolean };
};

/** How to install, for a phone in the browser: iPhones and iPads (iPadOS calls itself a Mac with touch) or Android. */
export function platformHint(userAgent: string, standalone: boolean, maxTouchPoints: number): PlatformHint {
  if (standalone) return null;
  if (/iPhone|iPad|iPod/.test(userAgent) || (/Macintosh/.test(userAgent) && maxTouchPoints > 1)) return "ios-browser";
  if (/Android/.test(userAgent)) return "android-browser";
  return null;
}

export async function readiness(device: Device = window): Promise<Readiness> {
  const { navigator } = device;
  const standalone = device.matchMedia("(display-mode: standalone)").matches;
  const registration = await navigator.serviceWorker?.getRegistration().catch(() => undefined);
  const persisted = navigator.storage?.persisted ? await navigator.storage.persisted().catch(() => null) : null;
  return {
    offlineReady: Boolean(registration?.active),
    storagePersisted: persisted,
    standalone,
    platformHint: platformHint(navigator.userAgent, standalone, navigator.maxTouchPoints),
  };
}

/** Asks the browser to keep the app's storage (once the person can record Ops Events). Chrome answers at once; Safari keeps it for home-screen apps. */
export async function askToKeepStorage(): Promise<boolean> {
  try {
    return (await navigator.storage?.persist?.()) ?? false;
  } catch {
    return false;
  }
}
