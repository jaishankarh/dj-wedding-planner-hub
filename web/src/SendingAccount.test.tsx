import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent } from "./test-calls";

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route | ((init?: RequestInit) => Route)>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const found = routes[String(input)];
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const NOT_CONNECTED = {
  account: "wedding_domain",
  accounts: [
    { id: "wedding_domain", label: "Wedding domain", ready: true },
    { id: "gmail", label: "Gmail account", ready: false, state: "not_connected", address: null },
  ],
};
const CONNECTED = {
  account: "wedding_domain",
  accounts: [
    { id: "wedding_domain", label: "Wedding domain", ready: true },
    { id: "gmail", label: "Gmail account", ready: true, state: "connected", address: "wedding.dev@gmail.invalid" },
  ],
};

describe("Settings → Email", () => {
  beforeEach(() => window.history.replaceState(null, "", "/settings/email"));

  it("shows each account's readiness, with the Gmail account unavailable until it is connected", async () => {
    serve({ ...config, "/api/settings/sending-account": { body: NOT_CONNECTED } });
    render(<App />);

    expect(await screen.findByTestId("readiness-wedding_domain")).toHaveTextContent("Ready");
    expect(screen.getByTestId("readiness-gmail")).toHaveTextContent("Not connected");
    expect(screen.getByTestId("account-wedding_domain")).toHaveTextContent("In use");
    expect(screen.getByRole("button", { name: "Use the Gmail account" })).toBeDisabled();
  });

  it("chooses the connected Gmail account and says so", async () => {
    let now = CONNECTED;
    const calls = serve({
      ...config,
      "/api/settings/sending-account": (init) => {
        if (init?.method === "PUT") now = { ...CONNECTED, account: "gmail" };
        return { body: now };
      },
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Use the Gmail account" }));

    const put = await sent(calls, (c) => c.path === "/api/settings/sending-account" && c.init?.method === "PUT");
    expect(JSON.parse(String(put.init?.body))).toEqual({ account: "gmail" });
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.");
    expect(await screen.findByTestId("account-gmail")).toHaveTextContent("In use");
  });

  it("names the rule when the API refuses", async () => {
    serve({
      ...config,
      "/api/settings/sending-account": (init) =>
        init?.method === "PUT" ? { status: 422, body: { error: "gmail_not_connected" } } : { body: CONNECTED },
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Use the Gmail account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("isn't connected");
  });

  it("shows no settings to anyone the API refuses", async () => {
    serve({ ...config, "/api/settings/sending-account": { status: 403, body: { error: "forbidden" } } });
    render(<App />);

    expect(await screen.findByText(/You don't have permission to do this/)).toBeVisible();
  });
});
