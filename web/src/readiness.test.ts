import { describe, expect, it, vi } from "vitest";
import { platformHint, readiness } from "./readiness";

// Device readiness (Spec 8.2, #259): what This phone shows, from the browser's own answers.

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1";
const IPAD_AS_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15";
const ANDROID = "Mozilla/5.0 (Linux; Android 15; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36";
const DESKTOP = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36";

describe("platformHint", () => {
  it("tells an iPhone or iPad in the browser to add the app to the home screen", () => {
    expect(platformHint(IPHONE, false, 5)).toBe("ios-browser");
    expect(platformHint(IPAD_AS_MAC, false, 5)).toBe("ios-browser"); // iPadOS says Macintosh, but has touch
  });

  it("tells an Android phone in the browser to install the app", () => {
    expect(platformHint(ANDROID, false, 5)).toBe("android-browser");
  });

  it("gives no hint once the app is opened from the home screen, or on a computer", () => {
    expect(platformHint(IPHONE, true, 5)).toBeNull();
    expect(platformHint(ANDROID, true, 5)).toBeNull();
    expect(platformHint(IPAD_AS_MAC, false, 0)).toBeNull(); // a real Mac
    expect(platformHint(DESKTOP, false, 0)).toBeNull();
  });
});

function device({ active = true, persisted = true as boolean | null, standalone = false, ua = ANDROID } = {}) {
  return {
    navigator: {
      userAgent: ua,
      maxTouchPoints: 5,
      serviceWorker: { getRegistration: vi.fn(async () => (active ? { active: {} } : undefined)) },
      storage: persisted === null ? undefined : { persisted: vi.fn(async () => persisted) },
    },
    matchMedia: (query: string) => ({ matches: standalone && query === "(display-mode: standalone)" }),
  };
}

describe("readiness", () => {
  it("is ready offline once a service worker is active, and reports kept storage", async () => {
    expect(await readiness(device())).toEqual({ offlineReady: true, storagePersisted: true, standalone: false, platformHint: "android-browser" });
  });

  it("is not ready offline before the service worker is active", async () => {
    expect((await readiness(device({ active: false }))).offlineReady).toBe(false);
  });

  it("says storage isn't kept when the browser hasn't agreed, and unknown when it can't say", async () => {
    expect((await readiness(device({ persisted: false }))).storagePersisted).toBe(false);
    expect((await readiness(device({ persisted: null }))).storagePersisted).toBeNull();
  });

  it("knows when it was opened from the home screen", async () => {
    expect(await readiness(device({ standalone: true, ua: IPHONE }))).toMatchObject({ standalone: true, platformHint: null });
  });
});
