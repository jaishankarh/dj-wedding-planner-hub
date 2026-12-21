import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { leaveFor } from "./redirect";
import { sent } from "./test-calls";

vi.mock("./redirect", () => ({ leaveFor: vi.fn() }));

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

  it("shows the Email Queue summary and saves a new daily budget", async () => {
    let budget = 400;
    const summary = () => ({
      body: {
        account: "gmail", grant_state: "connected", daily_budget: budget, used_24h: 400, waiting: 3,
        oldest_queued_at: "2027-01-04T09:00:00Z", going_next_24h: 3, expected_empty_at: "2027-01-05T08:00:00Z",
      },
    });
    const calls = serve({
      ...config,
      "/api/settings/sending-account": () => ({ body: { ...CONNECTED, daily_budget: budget } }),
      "/api/email-queue/summary": summary,
      "/api/settings/email-budget": (init) => {
        budget = JSON.parse(String(init?.body)).daily_budget;
        return { body: {} };
      },
    });
    render(<App />);

    expect(await screen.findByTestId("queue-waiting")).toHaveTextContent("3");
    expect(screen.getByTestId("queue-summary")).toHaveTextContent("400 of 400");
    const field = screen.getByLabelText("Daily budget (recipients, 1 to 2000)");
    await userEvent.clear(field);
    await userEvent.type(field, "250");
    await userEvent.click(screen.getByRole("button", { name: "Save the daily budget" }));

    const put = await sent(calls, (c) => c.path === "/api/settings/email-budget" && c.init?.method === "PUT");
    expect(JSON.parse(String(put.init?.body))).toEqual({ daily_budget: 250 });
    expect(await screen.findByRole("status")).toHaveTextContent("daily budget applies");
    expect(await screen.findByTestId("queue-summary")).toHaveTextContent("400 of 250");
  });

  it("says the queue is held when Google refused the grant", async () => {
    serve({
      ...config,
      "/api/settings/sending-account": { body: CONNECTED },
      "/api/email-queue/summary": {
        body: { account: "gmail", grant_state: "grant_refused", daily_budget: 400, used_24h: 0, waiting: 2, oldest_queued_at: null, going_next_24h: 0, expected_empty_at: null },
      },
    });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("queue is held");
  });

  it("connects Gmail by sending the address and going to Google's page", async () => {
    const calls = serve({
      ...config,
      "/api/settings/sending-account": { body: NOT_CONNECTED },
      "/api/settings/sending-account/gmail/connect": { body: { authorization_url: "https://accounts.example/auth?x=1" } },
    });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Gmail address to connect"), "wedding.dev@gmail.invalid");
    await userEvent.click(screen.getByRole("button", { name: "Connect Gmail" }));

    const post = await sent(calls, (c) => c.path.endsWith("/gmail/connect"));
    expect(JSON.parse(String(post.init?.body))).toEqual({ address: "wedding.dev@gmail.invalid" });
    expect(leaveFor).toHaveBeenCalledWith("https://accounts.example/auth?x=1");
  });

  it("says plainly when Gmail can't be connected on this stack", async () => {
    serve({
      ...config,
      "/api/settings/sending-account": { body: NOT_CONNECTED },
      "/api/settings/sending-account/gmail/connect": { status: 409, body: { error: "gmail_not_configured" } },
    });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Gmail address to connect"), "a@gmail.com");
    await userEvent.click(screen.getByRole("button", { name: "Connect Gmail" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("hasn't been done for this stack");
  });

  it("shows what Google's return said, and then drops it from the address", async () => {
    window.history.replaceState(null, "", "/settings/email?gmail=denied");
    serve({ ...config, "/api/settings/sending-account": { body: NOT_CONNECTED } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("didn't give Google permission");
    expect(window.location.search).toBe("");
  });

  it("disconnects Gmail and says email goes out from the Wedding domain", async () => {
    let now: unknown = { ...CONNECTED, account: "gmail" };
    const calls = serve({
      ...config,
      "/api/settings/sending-account": () => ({ body: now }),
      "/api/settings/sending-account/gmail": () => {
        now = NOT_CONNECTED;
        return { body: NOT_CONNECTED };
      },
    });
    render(<App />);

    expect(await screen.findByTestId("gmail-caveat")).toHaveTextContent("no delivery or bounce status");
    await userEvent.click(screen.getByRole("button", { name: "Disconnect Gmail" }));

    await sent(calls, (c) => c.init?.method === "DELETE");
    expect(await screen.findByRole("status")).toHaveTextContent("Wedding domain");
    expect(screen.getByTestId("readiness-gmail")).toHaveTextContent("Not connected");
  });

  it("shows a refused grant on Gmail and offers to reconnect", async () => {
    const refused = { ...CONNECTED, accounts: [CONNECTED.accounts[0], { ...CONNECTED.accounts[1], ready: false, state: "grant_refused" }] };
    serve({ ...config, "/api/settings/sending-account": { body: refused } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Google refused the grant");
    expect(screen.getByRole("button", { name: "Reconnect Gmail" })).toBeDisabled();
  });
});
