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

const VIEW = {
  id: "h1", name: "Aiyar family, Delhi", default_side: "groom", preferred_language: "kn", preferred_channel: "whatsapp",
  reasons: ["accepted_under_you"],
  guests: [{ id: "g1", name: "Ramesh Aiyar", side: "groom" }],
  contacts: [{ id: "c1", kind: "phone", value: "+919845012345", apps: ["whatsapp"], address_lines: null, city: null, postal_code: null, country: null, owner_guest_id: null, shared_with: [] }],
};

describe("My Circle", () => {
  beforeEach(() => window.history.replaceState(null, "", "/circle"));

  it("lists each Household in reach with why it is there", async () => {
    serve({
      "/api/circle": {
        body: { households: [{ id: "h1", name: "Aiyar family, Delhi", default_side: "groom", guest_count: 2, reasons: ["accepted_under_you"] }] },
      },
    });
    render(<App />);

    const item = await screen.findByTestId("circle-household");
    expect(item).toHaveTextContent("Aiyar family, Delhi");
    expect(item).toHaveTextContent("2 Guests");
    expect(screen.getByTestId("reason")).toHaveTextContent("Accepted under you");
  });

  it("badges a Household with a bouncing email address and a bounced Invitation", async () => {
    serve({
      "/api/circle": {
        body: { households: [{ id: "h1", name: "Aiyar family, Delhi", default_side: "groom", guest_count: 2, reasons: [], bouncing_email: true, invitation_status: { status: "bounced", mode: "bulk" } }] },
      },
    });
    render(<App />);

    const item = await screen.findByTestId("circle-household");
    expect(within(item).getByTestId("bounce-badge")).toHaveTextContent("Bouncing email");
    expect(within(item).getByTestId("invitation-status")).toHaveTextContent("Bounced or complained · send personally");
  });

  it("says so when nobody has been accepted under the Inviter yet", async () => {
    serve({ "/api/circle": { body: { households: [] } } });
    render(<App />);

    expect(await screen.findByText(/No Household is in your Circle yet/)).toBeInTheDocument();
  });

  it("shows the fixed refusal to someone without Fix Contacts", async () => {
    serve({ "/api/circle": { status: 403, body: { error: "forbidden" } } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have permission");
  });
});

describe("A Circle Household", () => {
  beforeEach(() => window.history.replaceState(null, "", "/circle/h1"));

  it("shows its Contacts, Preferred Channel and Language and Guests' names and Sides, nothing else", async () => {
    serve({ "/api/circle/h1": { body: VIEW } });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Aiyar family, Delhi" })).toBeInTheDocument();
    expect(screen.getByText("+91 98450 12345")).toBeInTheDocument();
    expect(screen.getByText("WhatsApp", { selector: "dd" })).toBeInTheDocument();
    expect(screen.getByText("Kannada")).toBeInTheDocument();
    expect(screen.getByTestId("circle-guest")).toHaveTextContent("Ramesh Aiyar");
    expect(screen.getByTestId("circle-guest")).toHaveTextContent("Groom's Side");
    expect(screen.queryByText(/cost|booking|ID Proof/i)).toBeNull();
  });

  it("fixes a Contact through the Circle's own route and shows the corrected value", async () => {
    const fixed = { ...VIEW, contacts: [{ ...VIEW.contacts[0], id: "c2", value: "+919845077123" }] };
    const calls = serve({
      "/api/circle/h1/contacts/c1": () => ({ body: fixed }),
      "/api/circle/h1": { body: VIEW },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Correct" }));
    const form = within(screen.getByRole("form", { name: "Correct Phone" }));
    const field = form.getByLabelText("Phone number");
    await userEvent.clear(field);
    await userEvent.type(field, "98450 77123");
    await userEvent.click(form.getByRole("button", { name: "Save" }));

    const call = await sent(calls, (c) => c.path === "/api/circle/h1/contacts/c1" && c.init?.method === "PATCH");
    expect(JSON.parse(String(call.init?.body)).value).toBe("98450 77123");
    expect(await screen.findByText("+91 98450 77123")).toBeInTheDocument();
  });

  it("says the Household isn't in the Circle when the API answers not found", async () => {
    serve({ "/api/circle/h1": { status: 404, body: { error: "not_found" } } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("isn't in your Circle");
  });
});
