import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

type Reply = { status?: number; body?: unknown };

function serve(routes: Record<string, Reply>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const key = Object.keys(routes).find((k) => url === k || url.startsWith(`${k}?`));
      const r = key ? routes[key] : undefined;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
}

const mine = (quota: object) => ({ "/api/proposals/mine": { body: { notice: "Nothing sent.", proposals: [], quota } } });

describe("Used X of Y", () => {
  it("shows a proposer how much of their Quota is used on My proposals", async () => {
    window.history.replaceState(null, "", "/proposals");
    serve(mine({ quota: 40, used: 9, proposed: 1, accepted: 8, source: "own" }));
    render(<App />);

    const line = await screen.findByTestId("quota-used");
    expect(line).toHaveTextContent("Used 9 of 40 Households");
    expect(line).toHaveTextContent("1 Proposed, 8 Accepted");
    expect(line).toHaveTextContent("31 left");
  });

  it("says plainly when no places are left, on Propose a Household too", async () => {
    window.history.replaceState(null, "", "/proposals/new");
    serve(mine({ quota: 5, used: 5, proposed: 2, accepted: 3, source: "own" }));
    render(<App />);

    expect(await screen.findByTestId("quota-used")).toHaveTextContent("No places left");
  });

  it("shows the API's over-quota message when a proposal is refused", async () => {
    window.history.replaceState(null, "", "/proposals/new");
    serve({
      ...mine({ quota: 5, used: 4, proposed: 2, accepted: 2, source: "own" }),
      "/api/proposals": { status: 409, body: { error: "over_quota", quota: 5, used: 5, message: "This would take you over your Invitation Quota (5 of 5 Households used)." } },
    });
    render(<App />);
    await userEvent.type(await screen.findByLabelText("Household name"), "Rao family");
    await userEvent.type(screen.getByLabelText("Phone number"), "98450 12345");
    await userEvent.click(screen.getByRole("button", { name: /^(save|propose)/i }));

    expect(await screen.findByText(/over your Invitation Quota/)).toBeInTheDocument();
  });
});

describe("Quota usage", () => {
  beforeEach(() => window.history.replaceState(null, "", "/quota-usage"));

  const people = [
    { id: "a", name: "Arvind Seedwell", role: "admin", active: true, quota: 20, source: "role_default", proposed: 1, accepted: 7, used: 8 },
    { id: "b", name: "Shruti Pretendia", role: "inviter", active: true, quota: 16, source: "own", proposed: 1, accepted: 14, used: 15 },
  ];

  it("lists each proposer with Quota, Proposed and Accepted, and the worst-case headcount for the Super Admin", async () => {
    serve({
      "/api/quota-usage": {
        body: {
          scope: "everyone", people, totals: { quota: 36, proposed: 2, accepted: 21, used: 23 },
          worst_case: { quotas: 36, size_cap: 8, guests: 288 },
        },
      },
    });
    render(<App />);

    const rows = await screen.findAllByTestId("usage-row");
    expect(rows[1]).toHaveTextContent("Shruti Pretendia");
    expect(rows[1]).toHaveTextContent("15 of 16");
    expect(rows[1]).toHaveTextContent("1 Proposed · 14 Accepted");
    expect(screen.getByTestId("worst-case")).toHaveTextContent("288 Guests");
    expect(screen.getByTestId("usage-totals")).toHaveTextContent("23 of 36");
  });

  it("shows no worst-case line to an Admin", async () => {
    serve({ "/api/quota-usage": { body: { scope: "mine", people, totals: { quota: 36, proposed: 2, accepted: 21, used: 23 } } } });
    render(<App />);

    await screen.findAllByTestId("usage-row");
    expect(screen.queryByTestId("worst-case")).not.toBeInTheDocument();
  });

  it("shows the no-permission page when refused", async () => {
    serve({ "/api/quota-usage": { status: 403, body: { error: "forbidden" } } });
    render(<App />);

    expect(await screen.findByText(/permission/i)).toBeInTheDocument();
  });
});
