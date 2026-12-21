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

const PEOPLE = [
  { id: "p1", name: "Anita Inviter", role: "inviter", active: true, quota: 40, used: 14, circle_size: 3 },
  { id: "p2", name: "Vikram Formerly", role: "inviter", active: false, quota: 12, used: 2, circle_size: 2 },
];
const PANEL = {
  person: { id: "p1", name: "Anita Inviter", role: "inviter", active: true },
  households: [
    { id: "h1", name: "Rao family", default_side: "groom", guest_count: 2, reasons: ["accepted_under_you"], entry: null, proposer: { id: "p1", name: "Anita Inviter" } },
    { id: "h2", name: "Iyer family", default_side: "bride", guest_count: 3, reasons: ["added_by_admin"], entry: "added", proposer: { id: "a1", name: "Lakshmi Admin" } },
  ],
};
const ADMIN_ACCESS = { role: "admin", permissions: ["manage_circles", "manage_households"] };

describe("The Inviter's Circle panel on People", () => {
  beforeEach(() => window.history.replaceState(null, "", "/people"));

  it("lets an Admin open a Circle and see each Household with its reason", async () => {
    serve({ "/api/my-access": { body: ADMIN_ACCESS }, "/api/people": { status: 403 }, "/api/circles/p1": { body: PANEL }, "/api/circles": { body: { people: PEOPLE } } });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Anita Inviter/ }));

    const rows = await screen.findAllByTestId("circle-entry");
    expect(rows[0]).toHaveTextContent("Rao family");
    expect(within(rows[0]).getByTestId("reason")).toHaveTextContent("Accepted under them");
    expect(within(rows[1]).getByTestId("reason")).toHaveTextContent("Added by an Admin");
    expect(screen.queryByRole("list", { name: "Staff" })).toBeNull();
  });

  it("removes an entry and marks an Own Household through the API and shows the new Circle", async () => {
    const after = { ...PANEL, households: [PANEL.households[0]] };
    const calls = serve({
      "/api/my-access": { body: ADMIN_ACCESS }, "/api/people": { status: 403 },
      "/api/circles/p1/households/h2/remove": { body: after },
      "/api/circles/p1/own": { body: PANEL },
      "/api/circles/p1": { body: PANEL }, "/api/circles": { body: { people: PEOPLE } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Anita Inviter/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Make Rao family their Own Household" }));
    expect(JSON.parse(String((await sent(calls, (c) => c.path === "/api/circles/p1/own")).init?.body))).toEqual({ household_id: "h1" });
    await userEvent.click(screen.getByRole("button", { name: "Remove Iyer family from the Circle" }));

    await sent(calls, (c) => c.path === "/api/circles/p1/households/h2/remove" && c.init?.method === "POST");
    expect(await screen.findByText(/lose access on their next request/)).toBeInTheDocument();
    expect(screen.queryByText("Iyer family")).toBeNull();
  });

  it("adds a Household found by search", async () => {
    const calls = serve({
      "/api/my-access": { body: ADMIN_ACCESS }, "/api/people": { status: 403 },
      "/api/households": { body: { households: [{ id: "h9", name: "Nair family", default_side: "bride" }] } },
      "/api/circles/p1/households": { status: 201, body: PANEL },
      "/api/circles/p1": { body: PANEL }, "/api/circles": { body: { people: PEOPLE } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Anita Inviter/ }));
    await userEvent.type(await screen.findByLabelText("Add a Household"), "Nair");
    await userEvent.click(await screen.findByRole("button", { name: "Add Nair family" }));

    const call = await sent(calls, (c) => c.path === "/api/circles/p1/households" && c.init?.method === "POST");
    expect(JSON.parse(String(call.init?.body))).toEqual({ household_id: "h9" });
    expect(await screen.findByText(/They see it on their next request/)).toBeInTheDocument();
  });

  it("offers a deactivated Inviter's Circle for removal only, not adding", async () => {
    serve({
      "/api/my-access": { body: ADMIN_ACCESS }, "/api/people": { status: 403 },
      "/api/circles/p2": { body: { ...PANEL, person: { ...PANEL.person, id: "p2", active: false } } }, "/api/circles": { body: { people: PEOPLE } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Vikram Formerly/ }));

    expect(await screen.findByText(/Change the Proposer of their Households/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Add a Household")).toBeNull();
  });

  it("shows the fixed refusal to someone without Manage Circles or Manage People", async () => {
    serve({ "/api/my-access": { body: { role: "inviter", permissions: [] } }, "/api/people": { status: 403 } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have permission");
  });
});

describe("Change Proposer on the Admin Household screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households/h1"));
  const HOUSEHOLD = {
    id: "h1", name: "Rao family", default_side: "groom", preferred_language: "en", preferred_channel: null, home_city: null, home_location: null,
    warnings: [], guests: [], contacts: [], proposer: { id: "p1", name: "Anita Inviter" },
  };

  it("refuses with the Quota message and changes nothing when the new Proposer is full", async () => {
    const calls = serve({
      "/api/my-access": { body: ADMIN_ACCESS },
      "/api/households/h1": { body: HOUSEHOLD },
      "/api/circles/households/h1/proposer": {
        status: 409, body: { error: "over_quota", quota: 5, used: 5, message: "This would take the proposer over their Invitation Quota (5 of 5 Households used). The Super Admin can raise their Quota." },
      },
      "/api/circles": { body: { people: [...PEOPLE, { id: "p3", name: "Ravi Inviter", role: "inviter", active: true, quota: 5, used: 5, circle_size: 5 }] } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Change Proposer" }));
    const form = within(await screen.findByRole("form", { name: "Change Proposer" }));
    expect(form.queryByRole("option", { name: /Anita Inviter/ })).toBeNull(); // the current Proposer isn't offered
    expect(form.queryByRole("option", { name: /Vikram/ })).toBeNull(); // nor a deactivated person
    await userEvent.selectOptions(form.getByLabelText("New Proposer"), "p3");
    await userEvent.click(form.getByRole("button", { name: "Change Proposer" }));

    await sent(calls, (c) => c.path === "/api/circles/households/h1/proposer");
    expect(await screen.findByRole("alert")).toHaveTextContent("over their Invitation Quota");
    expect(screen.getByTestId("household-proposer")).toHaveTextContent("Anita Inviter");
  });

  it("changes the Proposer and shows the new name", async () => {
    serve({
      "/api/my-access": { body: ADMIN_ACCESS },
      "/api/households/h1": { body: HOUSEHOLD },
      "/api/circles/households/h1/proposer": { body: { proposer: { id: "p3", name: "Ravi Inviter" }, previous: "p1" } },
      "/api/circles": { body: { people: [...PEOPLE, { id: "p3", name: "Ravi Inviter", role: "inviter", active: true, quota: 40, used: 5, circle_size: 5 }] } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Change Proposer" }));
    const form = within(await screen.findByRole("form", { name: "Change Proposer" }));
    await userEvent.selectOptions(form.getByLabelText("New Proposer"), "p3");
    await userEvent.click(form.getByRole("button", { name: "Change Proposer" }));

    expect(await screen.findByText("Ravi Inviter", { selector: "dd" })).toBeInTheDocument();
  });

  it("is not offered without Manage Circles", async () => {
    serve({ "/api/my-access": { body: { role: "admin", permissions: ["manage_households"] } }, "/api/households/h1": { body: HOUSEHOLD } });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Rao family" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change Proposer" })).toBeNull();
  });
});
