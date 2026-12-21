import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent } from "./test-calls";

type Reply = { status?: number; body?: unknown };

function serve(routes: Record<string, Reply | ((init?: RequestInit) => Reply)>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ path: url, init });
      const key = Object.keys(routes).find((k) => url === k || url.startsWith(`${k}?`));
      const found = key ? routes[key] : undefined;
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

describe("My proposals", () => {
  beforeEach(() => window.history.replaceState(null, "", "/proposals"));

  it("lists each proposal with its status and says nothing has been sent", async () => {
    serve({
      "/api/proposals/mine": {
        body: {
          notice: "Nothing has been sent to these families yet.",
          proposals: [
            { id: "a", name: "Iyer family", status: "proposed", changed_at: "2027-01-04T09:00:00Z" },
            { id: "b", name: "Bhat family", status: "rejected", changed_at: "2027-01-05T09:00:00Z", rejection_note: "Second list" },
          ],
        },
      },
    });
    render(<App />);

    const items = await screen.findAllByTestId("proposal");
    expect(items[0]).toHaveTextContent("Iyer family");
    expect(items[0]).toHaveTextContent("Proposed");
    expect(items[1]).toHaveTextContent("Rejected");
    expect(items[1]).toHaveTextContent("Note: Second list");
    expect(screen.getByRole("note")).toHaveTextContent("Nothing has been sent");
  });

  it("shows the fixed refusal to someone who may not propose", async () => {
    serve({ "/api/proposals/mine": { status: 403, body: { error: "forbidden" } } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have permission");
  });
});

describe("Propose a Household", () => {
  beforeEach(() => window.history.replaceState(null, "", "/proposals/new"));

  it("warns, while a phone number is typed, who already proposed or invited that family", async () => {
    serve({
      "/api/proposals/contact-check": {
        body: {
          matches: [
            { status: "proposed", by: { id: "u", name: "Ravi" }, on: "2027-01-12T09:00:00Z", household_name: "Iyer family" },
            { status: "accepted", by: { id: "v", name: "Lakshmi" }, on: "2027-01-02T09:00:00Z", household_name: "Iyer family" },
          ],
        },
      },
    });
    render(<App />);
    await userEvent.type(screen.getByLabelText("Phone number"), "98450 12345");

    const warning = await screen.findByTestId("contact-warning");
    expect(warning).toHaveTextContent("Already proposed by Ravi on 12 Jan");
    expect(warning).toHaveTextContent("Already invited (accepted under Lakshmi)");
    expect(warning).toHaveTextContent("counts against your Quota");
  });

  it("sends the proposal with its Contacts, Guests and note, then opens it", async () => {
    const calls = serve({
      "/api/proposals/contact-check": { body: { matches: [] } },
      "/api/proposals": (init) => (init?.method === "POST" ? { status: 201, body: { id: "new-1" } } : {}),
      "/api/proposals/new-1": { body: { id: "new-1", name: "Rao family", status: "proposed", notice: "Nothing sent.", contacts: [], guests: [] } },
    });
    render(<App />);
    await userEvent.type(screen.getByLabelText("Household name"), "Rao family");
    await userEvent.type(screen.getByLabelText("Phone number"), "98450 12345");
    await userEvent.type(screen.getByLabelText(/Guests you know of/), "Ramesh Rao");
    await userEvent.type(screen.getByLabelText("Note for your Admin"), "Pune friends");
    await userEvent.click(screen.getByRole("button", { name: "Propose Household" }));

    const post = await sent(calls, (c) => c.path === "/api/proposals" && c.init?.method === "POST");
    expect(JSON.parse(String(post.init?.body))).toMatchObject({
      name: "Rao family", contacts: [{ kind: "phone", value: "98450 12345" }], guests: [{ name: "Ramesh Rao" }], note: "Pune friends",
    });
    expect(await screen.findByText("Rao family")).toBeInTheDocument();
  });

  it("says in plain words what is missing", async () => {
    serve({
      "/api/proposals": () => ({ status: 422, body: { error: "invalid_request", fields: { contacts: "required" } } }),
    });
    render(<App />);
    await userEvent.type(screen.getByLabelText("Household name"), "Rao family");
    await userEvent.click(screen.getByRole("button", { name: "Propose Household" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("A Contact is needed.");
  });
});

describe("A proposal", () => {
  beforeEach(() => window.history.replaceState(null, "", "/proposals/a"));

  it("can be withdrawn while Proposed", async () => {
    const calls = serve({
      "/api/proposals/a/withdraw": { body: { id: "a", name: "Iyer family", status: "withdrawn", changed_at: "2027-01-05T09:00:00Z", notice: "Nothing sent." } },
      "/api/proposals/a": { body: { id: "a", name: "Iyer family", status: "proposed", notice: "Nothing sent.", contacts: [{ id: "c", kind: "phone", value: "+919845012345" }], guests: [{ id: "g", name: "Ramesh Iyer" }] } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Withdraw this proposal" }));

    await sent(calls, (c) => c.path === "/api/proposals/a/withdraw");
    expect(await screen.findByText(/Withdrawn/, { selector: "p" })).toBeInTheDocument();
  });

  it("says it was merged and names the other proposers", async () => {
    serve({
      "/api/proposals/a": {
        body: {
          id: "a", name: "Iyer family", status: "proposed", notice: "Nothing sent.", merged: true,
          proposers: [{ id: "u1", name: "Nikhil Fakename", you: false }, { id: "u2", name: "Shruti Pretendia", you: true }],
          contacts: [], guests: [{ id: "g", name: "Sundar Iyer" }],
        },
      },
    });
    render(<App />);

    expect(await screen.findByText(/your proposal was merged with it. Also proposed by Nikhil Fakename\./)).toBeInTheDocument();
  });

  it("marks a merged proposal in My proposals with the other proposers' names", async () => {
    window.history.replaceState(null, "", "/proposals");
    serve({ "/api/proposals/mine": { body: { notice: "n", proposals: [{ id: "a", name: "Rao family", status: "proposed", merged: true, other_proposers: ["Nikhil Fakename"], changed_at: null }] } } });
    render(<App />);

    expect(await screen.findByText("Merged: also proposed by Nikhil Fakename")).toBeInTheDocument();
  });
});
