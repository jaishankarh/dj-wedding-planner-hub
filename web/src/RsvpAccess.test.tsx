import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const mineOf = (extra: object) => ({ may_ask: false, in_rules: true, holds: false, request: null, ...extra });
const request = (extra: object) => ({ id: "r1", status: "requested", status_label: "Requested", reason: "Phones", requested_at: "2027-01-04T09:00:00Z", decision_note: null, ...extra });

function serve(routes: Record<string, { status?: number; body?: unknown }>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const r = routes[String(input)];
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}
const myAccess = { "/api/my-access": { body: { role: "inviter", role_label: "Inviter", permissions: [], held: [] } } };

describe("asking for Enter RSVPs on My access", () => {
  beforeEach(() => window.history.replaceState(null, "", "/my-access"));

  it("lets an allowed person ask with a reason", async () => {
    const calls = serve({ ...config, ...myAccess, "/api/rsvp-access/mine": { body: mineOf({ may_ask: true }) }, "/api/rsvp-access/requests": { status: 201, body: request({}) } });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Why do you need it?"), "Phones");
    await userEvent.click(screen.getByRole("button", { name: "Ask for Enter RSVPs" }));

    const post = await vi.waitFor(() => calls.find((c) => c.path === "/api/rsvp-access/requests") ?? Promise.reject(new Error("the request was not sent yet")));
    expect(JSON.parse(String(post?.init?.body))).toEqual({ reason: "Phones" });
  });

  it("shows Requested without a form while a request waits", async () => {
    serve({ ...config, ...myAccess, "/api/rsvp-access/mine": { body: mineOf({ request: request({}) }) } });
    render(<App />);

    expect(await screen.findByTestId("rsvp-status")).toHaveTextContent("Requested");
    expect(screen.queryByLabelText("Why do you need it?")).not.toBeInTheDocument();
  });

  it("shows Declined with the note and offers to ask again", async () => {
    serve({ ...config, ...myAccess, "/api/rsvp-access/mine": { body: mineOf({ may_ask: true, request: request({ status: "declined", status_label: "Declined", decision_note: "Not yet" }) }) } });
    render(<App />);

    expect(await screen.findByText(/Not yet/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask again" })).toBeInTheDocument();
  });

  it("shows nothing to a person outside the rules", async () => {
    serve({ ...config, ...myAccess, "/api/rsvp-access/mine": { body: mineOf({ in_rules: false }) } });
    render(<App />);

    await screen.findByText("You don't hold any Permissions yet.");
    expect(screen.queryByTestId("rsvp-request")).not.toBeInTheDocument();
  });
});

describe("the Super Admin screen reached by a stale link", () => {
  beforeEach(() => window.history.replaceState(null, "", "/rsvp-access"));

  it("shows the shared no-permission message, not an inline error, when the API answers 403", async () => {
    const forbidden = { status: 403, body: { error: "forbidden", message: "You don't have permission to do this." } };
    serve({
      ...config,
      "/api/rsvp-access/rules": forbidden, "/api/rsvp-access/requests": forbidden,
      "/api/access/holders?permission=enter_rsvps": forbidden, "/api/access/people": forbidden,
    });
    render(<App />);

    expect(await screen.findByText(/You don't have permission to do this\. If you think you should/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See what you can do" })).toBeInTheDocument();
    expect(screen.queryByText("Requests (0)")).not.toBeInTheDocument();
  });
});
