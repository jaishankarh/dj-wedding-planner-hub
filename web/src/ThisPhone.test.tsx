import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

// This phone (Spec 8.2, #259): is the app ready offline, will the phone keep its data, and how to install.

const ANDROID = "Mozilla/5.0 (Linux; Android 15; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36";
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1";

function phone({ ua = ANDROID, active = true, persisted = false, permissions = ["view_day_view"] } = {}) {
  const persist = vi.fn(async () => true);
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url === "/config.json") return new Response(JSON.stringify({ environment: "dev", release: "x", apiBase: "/api" }));
    if (url === "/api/my-access") return new Response(JSON.stringify({ role: "coordinator", permissions }));
    return new Response("{}", { status: 404 });
  }));
  vi.stubGlobal("navigator", {
    ...window.navigator,
    userAgent: ua,
    maxTouchPoints: 5,
    serviceWorker: { getRegistration: async () => (active ? { active: {} } : undefined) },
    storage: { persisted: async () => persisted, persist },
  });
  return { persist };
}

describe("This phone", () => {
  beforeEach(() => window.history.replaceState(null, "", "/this-phone"));

  it("says the app is ready offline and opened in the browser", async () => {
    phone();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "This phone" })).toBeInTheDocument();
    expect(await screen.findByTestId("offline-ready")).toHaveTextContent("Yes");
    expect(screen.getByTestId("opened-in")).toHaveTextContent("Browser");
  });

  it("says when the app isn't ready offline yet", async () => {
    phone({ active: false });
    render(<App />);
    expect(await screen.findByTestId("offline-ready")).toHaveTextContent("Not yet");
  });

  it("warns when the browser hasn't agreed to keep the app's data, with what to do", async () => {
    phone({ persisted: false });
    render(<App />);
    expect(await screen.findByTestId("storage-kept")).toHaveTextContent("No");
    expect(screen.getByRole("alert")).toHaveTextContent("Add the app to your home screen");
  });

  it("tells an iPhone in the browser to use Share, then Add to Home Screen", async () => {
    phone({ ua: IPHONE });
    render(<App />);
    expect(await screen.findByText(/Share/)).toHaveTextContent("Share, then Add to Home Screen");
  });

  it("asks the browser to keep the data once the person can record Ops Events", async () => {
    const { persist } = phone({ permissions: ["view_day_view", "record_ops_events"] });
    render(<App />);
    await vi.waitFor(() => expect(persist).toHaveBeenCalledTimes(1));
    expect(await screen.findByTestId("storage-kept")).toHaveTextContent("Yes");
  });

  it("doesn't ask for persistent storage for someone who can't record Ops Events", async () => {
    const { persist } = phone({ permissions: ["manage_households"] });
    render(<App />);
    await screen.findByTestId("storage-kept");
    expect(persist).not.toHaveBeenCalled();
  });
});
