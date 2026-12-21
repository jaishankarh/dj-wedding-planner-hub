import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent } from "./test-calls";

type Reply = { status?: number; body?: unknown };

function serve(routes: Record<string, Reply>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ path: url, init });
      const found = routes[url.split("?")[0]];
      if (!found) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(found.body ?? {}), { status: found.status ?? 200 });
    }),
  );
  return calls;
}

const detail = {
  id: "h1", name: "Iyer family", status: "proposed", default_side: "groom", preferred_language: "kn", preferred_channel: "whatsapp",
  contacts: [{ id: "c", kind: "phone", value: "+919845012345", added_by: { name: "Nikhil Fakename" } }],
  guests: [{ id: "g", name: "Ramesh Iyer", side: "groom", added_by: { name: "Nikhil Fakename" } }],
  proposers: [{ id: "u1", name: "Nikhil Fakename", note: "College friend's family", proposed_at: "2027-01-04T09:00:00Z" }],
  earlier_rejections: [{ at: "2026-12-01T09:00:00Z", note: "Too many", by: { name: "Arvind Seedwell" } }],
  history: [{ event: "proposed", at: "2027-01-04T09:00:00Z", note: null, actor: { name: "Nikhil Fakename" } }],
};

describe("Acceptance Queue", () => {
  beforeEach(() => window.history.replaceState(null, "", "/acceptance-queue"));

  it("lists the waiting proposals with who proposed them", async () => {
    serve({ "/api/acceptance-queue": { body: { queue: [{ id: "h1", name: "Iyer family", proposed_at: "2027-01-04T09:00:00Z", guest_count: 2, proposers: [{ id: "u1", name: "Nikhil Fakename" }] }] } } });
    render(<App />);

    const item = await screen.findByTestId("queued");
    expect(item).toHaveTextContent("Iyer family");
    expect(item).toHaveTextContent("2 Guests · proposed by Nikhil Fakename");
  });

  it("shows the fixed refusal to an Inviter", async () => {
    serve({ "/api/acceptance-queue": { status: 403, body: {} } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have permission");
  });

  it("opens a proposal with its note and an earlier Rejection, and accepts it under its proposer in one tap", async () => {
    window.history.replaceState(null, "", "/acceptance-queue/h1");
    const calls = serve({ "/api/acceptance-queue/h1": { body: detail }, "/api/acceptance-queue/h1/accept": { body: { id: "h1", status: "accepted" } }, "/api/acceptance-queue": { body: { queue: [] } } });
    render(<App />);

    expect(await screen.findByText("College friend's family")).toBeInTheDocument();
    expect(screen.getByLabelText("Earlier Rejection")).toHaveTextContent("rejected on");
    await userEvent.click(screen.getByRole("button", { name: "Accept" }));

    const call = await sent(calls, (c) => c.path === "/api/acceptance-queue/h1/accept");
    expect(JSON.parse(String(call.init?.body))).toEqual({ proposer_id: "u1" });
    expect(await screen.findByText("Nothing is waiting for you.")).toBeInTheDocument();
  });

  it("rejects with a note the proposers read", async () => {
    window.history.replaceState(null, "", "/acceptance-queue/h1");
    const calls = serve({ "/api/acceptance-queue/h1": { body: detail }, "/api/acceptance-queue/h1/reject": { body: { id: "h1", status: "rejected" } }, "/api/acceptance-queue": { body: { queue: [] } } });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Reject" }));
    await userEvent.type(screen.getByLabelText(/Note for the proposer/), "Second list");
    await userEvent.click(screen.getByRole("button", { name: "Confirm Reject" }));

    const call = await sent(calls, (c) => c.path === "/api/acceptance-queue/h1/reject");
    expect(JSON.parse(String(call.init?.body))).toEqual({ note: "Second list" });
  });
});
