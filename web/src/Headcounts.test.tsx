import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HeadcountItems, HeadcountProposal } from "./Headcounts";
import { type Call, sent } from "./test-calls";

const lunch = { id: "i1", ceremony_id: "c1", name: "Muhurtham lunch", kind: "meals", include_infants: false };
const chairs = { id: "i2", ceremony_id: "c1", name: "Chairs", kind: "seats", include_infants: true };
const cell = (confirmed: number, maximum: number) => ({ confirmed, expected: null, maximum });
const proposed = {
  item: lunch,
  ...cell(5, 9),
  by_diet: { veg: cell(2, 4), non_veg: cell(2, 3), jain: cell(1, 2) },
  by_food_need: { no_sugar: cell(1, 2), low_salt: cell(1, 1), satvik: cell(0, 0), vegan: cell(0, 0) },
  by_side: { bride: cell(4, 5), groom: cell(1, 4) },
  plates: { adult: cell(4, 8), child: cell(1, 1), infant: cell(1, 1) },
  explanation: null,
  ai: null,
};

function serve(routes: Record<string, { status?: number; body: unknown }>, permissions = ["manage_headcounts"]) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ path: `${method} ${url}`, init });
    if (url.includes("/my-access")) return new Response(JSON.stringify({ role: "admin", permissions }), { status: 200 });
    const next = routes[`${method} ${url.replace(/^\/api/, "")}`] ?? { status: 404, body: { error: "not_found" } };
    return new Response(next.status === 204 ? null : JSON.stringify(next.body), { status: next.status ?? 200 });
  }));
  return calls;
}

describe("A Ceremony's Vendors and Headcounts", () => {
  it("lists the Items with their Kind", async () => {
    serve({ "GET /ceremonies/c1/headcount-items": { body: { items: [lunch, chairs] } } });
    render(<HeadcountItems ceremonyId="c1" />);

    const rows = await screen.findAllByTestId("headcount-item");
    expect(rows[0]).toHaveTextContent("Muhurtham lunch");
    expect(rows[0]).toHaveTextContent("Meals");
    expect(rows[1]).toHaveTextContent("Seats · Infants included");
  });

  it("adds an Item, offering Infants only where the Kind counts people", async () => {
    const calls = serve({
      "GET /ceremonies/c1/headcount-items": { body: { items: [] } },
      "POST /ceremonies/c1/headcount-items": { status: 201, body: chairs },
    });
    render(<HeadcountItems ceremonyId="c1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Add an Item" }));
    expect(screen.queryByLabelText("Count Infants too")).not.toBeInTheDocument(); // Meals
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Chairs" } });
    fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "seats" } });
    fireEvent.click(screen.getByLabelText("Count Infants too"));
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    const call = await sent(calls, (c) => c.path.startsWith("POST"));
    expect(JSON.parse(String(call.init?.body))).toEqual({ name: "Chairs", kind: "seats", include_infants: true });
    expect(await screen.findByTestId("headcount-item")).toHaveTextContent("Chairs");
  });

  it("says so without Manage Headcounts", async () => {
    serve({}, []);
    render(<HeadcountItems ceremonyId="c1" />);
    expect(await screen.findByText(/You don't have permission/)).toBeInTheDocument();
  });
});

describe("A Headcount Item's proposal", () => {
  it("shows Confirmed, Maximum, the splits and plates, with Expected still to come", async () => {
    serve({ "GET /headcount-items/i1/proposal": { body: proposed } });
    render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);

    const totals = await screen.findByTestId("totals");
    expect(within(totals).getByTestId("confirmed")).toHaveTextContent("5");
    expect(within(totals).getByTestId("maximum")).toHaveTextContent("9");
    expect(within(totals).getByTestId("expected")).toHaveTextContent("baseline coming");
    expect(screen.getByRole("row", { name: "Veg 2 4" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "No sugar 1 2" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Groom's Side 1 4" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Adult plates 4 8" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Child plates 1 1" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Infants (no plate) 1 1" })).toBeInTheDocument();
  });

  it("renames and removes the Item", async () => {
    const calls = serve({
      "GET /headcount-items/i1/proposal": { body: proposed },
      "PATCH /headcount-items/i1": { body: { ...lunch, name: "Lunch" } },
      "DELETE /headcount-items/i1": { status: 204, body: null },
    });
    render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Rename" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Lunch" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("heading", { name: "Lunch" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, remove it" }));
    await sent(calls, (c) => c.path.startsWith("DELETE"));
    await vi.waitFor(() => expect(window.location.pathname).toBe("/ceremonies/c1/headcounts"));
  });

  it("says when the Item is gone", async () => {
    serve({});
    render(<HeadcountProposal ceremonyId="c1" itemId="gone" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("isn't there any more");
  });
});
