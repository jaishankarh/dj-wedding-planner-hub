import { render, screen, within } from "@testing-library/react";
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

const COUNTS = { all: 2, unread: 1, resolved: 1, matched: 1, unmatched: 1 };
const ROWS = [
  {
    id: "r1", received_at: "2026-12-18T06:30:00+00:00", from: "priya@seed.invalid", subject: "Re: You're invited", match: "matched", state: "unread",
    household: { name: "Testwani family, Bengaluru", side: "groom", inviter: "Nikhil Fakename" },
  },
  { id: "r2", received_at: "2026-12-18T07:30:00+00:00", from: "son@work.seed.invalid", subject: "Please send address", match: "unmatched_none", state: "resolved", household: null },
];
const VIEW = {
  ...ROWS[0], state: "read", text: "We are 4, coming on 13th.", truncated: false, sent_at: "2026-12-18T06:30:00+00:00",
  household: { id: "h1", name: "Testwani family, Bengaluru", side: "groom", inviter: "Nikhil Fakename" }, resolved_by: null, resolved_at: null,
};

describe("Triage Inbox", () => {
  beforeEach(() => window.history.replaceState(null, "", "/triage"));

  it("lists replies with their Household or Unmatched, and the counts on the filters", async () => {
    serve({ "/api/replies": { body: { replies: ROWS, counts: COUNTS } } });
    render(<App />);

    const rows = await screen.findAllByTestId("reply-row");
    expect(rows[0]).toHaveTextContent("Testwani family, Bengaluru");
    expect(rows[0]).toHaveTextContent("Unread");
    expect(rows[1]).toHaveTextContent("Unmatched");
    expect(rows[1]).toHaveTextContent("son@work.seed.invalid");
    expect(screen.getByRole("button", { name: /Unread 1/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Unmatched 1/ })).toBeInTheDocument();
  });

  it("asks the API for the chosen filter", async () => {
    const calls = serve({ "/api/replies": { body: { replies: ROWS, counts: COUNTS } } });
    render(<App />);
    await screen.findAllByTestId("reply-row");

    await userEvent.click(screen.getByRole("button", { name: /Unmatched 1/ }));

    await sent(calls, (c) => c.path === "/api/replies?match=unmatched");
  });

  it("says where replies go while a Gmail account sends the email", async () => {
    serve({ "/api/replies": { body: { replies: ROWS, counts: COUNTS, gmail_inbox: "family@gmail.invalid" } } });
    render(<App />);

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Replies are going to family@gmail.invalid's Gmail inbox; no Auto-Replies are sent",
    );
  });

  it("shows the fixed refusal to someone without Handle Replies", async () => {
    serve({ "/api/replies": { status: 403, body: { error: "forbidden" } } });
    render(<App />);

    expect(await screen.findByText(/permission/i)).toBeInTheDocument();
  });
});

describe("A Reply", () => {
  beforeEach(() => window.history.replaceState(null, "", "/triage/r1"));

  it("shows the text, the sender and the Household with Open Household", async () => {
    serve({ "/api/replies/r1": { body: VIEW } });
    render(<App />);

    expect(await screen.findByText("We are 4, coming on 13th.")).toBeInTheDocument();
    const household = screen.getByRole("region", { name: "Household" });
    expect(household).toHaveTextContent("Testwani family, Bengaluru");
    expect(household).toHaveTextContent("Nikhil Fakename");
    expect(within(household).getByRole("link", { name: "Open Household" })).toHaveAttribute("href", "/households/h1");
  });

  it("names the Household without opening it when the caller doesn't reach it", async () => {
    const nameOnly = { name: VIEW.household.name, side: VIEW.household.side, inviter: VIEW.household.inviter };
    serve({ "/api/replies/r1": { body: { ...VIEW, household: nameOnly } } });
    render(<App />);

    const household = await screen.findByRole("region", { name: "Household" });
    expect(household).toHaveTextContent("Testwani family, Bengaluru");
    expect(within(household).queryByRole("link", { name: "Open Household" })).not.toBeInTheDocument();
    expect(household).toHaveTextContent(/ask an Admin/i);
  });

  it("resolves and marks Unread again", async () => {
    const calls = serve({
      "/api/replies/r1": { body: VIEW },
      "/api/replies/r1/resolve": { body: { ...VIEW, state: "resolved", resolved_by: { id: "u1", name: "Arvind Seedwell" } } },
      "/api/replies/r1/unresolve": { body: { ...VIEW, state: "unread" } },
    });
    render(<App />);
    await screen.findByText("We are 4, coming on 13th.");

    await userEvent.click(screen.getByRole("button", { name: "Mark Resolved" }));
    await sent(calls, (c) => c.path === "/api/replies/r1/resolve" && c.init?.method === "POST");
    expect(await screen.findByText(/Resolved by Arvind Seedwell/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Mark Unread" }));
    await sent(calls, (c) => c.path === "/api/replies/r1/unresolve");
    expect(await screen.findByRole("button", { name: "Mark Resolved" })).toBeInTheDocument();
  });

  it("says when a long reply was cut", async () => {
    serve({ "/api/replies/r1": { body: { ...VIEW, truncated: true } } });
    render(<App />);

    expect(await screen.findByText(/longer than 100 KB/)).toBeInTheDocument();
  });

  it("lists attachments: stored ones open by their short-lived link, others by name only", async () => {
    serve({
      "/api/replies/r1": {
        body: {
          ...VIEW,
          attachments: [
            { id: "a1", file_name: "ticket.jpg", content_type: "image/jpeg", size: 120_000, stored: true, url: "/api/dev/files/private/x?expires=1&signature=s" },
            { id: "a2", file_name: "itinerary.pdf", content_type: "application/pdf", size: 2_400_000, stored: true, url: "/api/dev/files/private/y?expires=1&signature=s" },
            { id: "a3", file_name: "letter.docx", content_type: "application/msword", size: 30_000, stored: false, url: null },
          ],
        },
      },
    });
    render(<App />);

    const list = await screen.findByRole("list", { name: "Attachments" });
    const image = within(list).getByRole("link", { name: /ticket\.jpg/ });
    expect(image).toHaveAttribute("href", "/api/dev/files/private/x?expires=1&signature=s");
    expect(image).toHaveAttribute("target", "_blank");
    expect(within(list).getByRole("link", { name: /itinerary\.pdf/ })).toHaveTextContent("PDF");
    expect(within(list).queryByRole("link", { name: /letter\.docx/ })).not.toBeInTheDocument();
    expect(list).toHaveTextContent("letter.docx");
    expect(list).toHaveTextContent(/not kept/i);
  });
});
