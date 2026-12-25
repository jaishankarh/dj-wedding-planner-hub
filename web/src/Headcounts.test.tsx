import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HeadcountItems, HeadcountProposal, HeadcountRates } from "./Headcounts";
import { type Call, sent } from "./test-calls";

const lunch = { id: "i1", ceremony_id: "c1", name: "Muhurtham lunch", kind: "meals", include_infants: false, vendor_id: null };
const chairs = { id: "i2", ceremony_id: "c1", name: "Chairs", kind: "seats", include_infants: true, vendor_id: null };
const cell = (confirmed: number, expected: number, maximum: number) => ({ confirmed, expected, maximum });
const proposed = {
  item: lunch,
  ...cell(5, 7, 9),
  by_diet: { veg: cell(2, 3, 4), non_veg: cell(2, 3, 3), jain: cell(1, 2, 2) },
  by_food_need: { no_sugar: cell(1, 2, 2), low_salt: cell(1, 1, 1), satvik: cell(0, 0, 0), vegan: cell(0, 0, 0) },
  by_side: { bride: cell(4, 5, 5), groom: cell(1, 3, 4) },
  plates: { adult: cell(4, 6, 8), child: cell(1, 1, 1), infant: cell(1, 1, 1) },
  explanation: {
    added: 2,
    unanswered: 4,
    groups: [
      { rule: "answered_elsewhere", households: 1, guests: 1, rate: 90, blended_households: 0, likely: 0.9 },
      { rule: "out_of_town_silent", households: 2, guests: 3, rate: 35, blended_households: 1, likely: 1.1 },
    ],
  },
  ai: null,
};

function serve(routes: Record<string, { status?: number; body: unknown }>, permissions = ["manage_headcounts"], role = "admin") {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ path: `${method} ${url}`, init });
    if (url.includes("/my-access")) return new Response(JSON.stringify({ role, permissions }), { status: 200 });
    const key = `${method} ${url.replace(/^\/api/, "")}`;
    // The page asks for the numbers first (?ai=false), then for the AI suggestion.
    const next = routes[key] ?? routes[key.replace("?ai=false", "")] ?? { status: 404, body: { error: "not_found" } };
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
    expect(JSON.parse(String(call.init?.body))).toEqual({ name: "Chairs", kind: "seats", include_infants: true, vendor_id: null });
    expect(await screen.findByTestId("headcount-item")).toHaveTextContent("Chairs");
  });

  it("shows the Ceremony's Vendors with their sheets, and links a new Item to one", async () => {
    const calls = serve({
      "GET /ceremonies/c1/headcount-items": {
        body: { items: [{ ...lunch, vendor_id: "v1" }], vendors: [{ id: "v1", name: "Seed Kitchen", kind: "caterer", active: true }] },
      },
      "POST /ceremonies/c1/headcount-items": { status: 201, body: { ...chairs, vendor_id: "v1" } },
    });
    render(<HeadcountItems ceremonyId="c1" />);

    expect(await screen.findByTestId("headcount-item")).toHaveTextContent("Seed Kitchen");
    expect(screen.getByRole("link", { name: "Vendor sheet for Seed Kitchen" })).toHaveAttribute("href", "/ceremonies/c1/vendor-sheet/v1");
    fireEvent.click(screen.getByRole("button", { name: "Add an Item" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Chairs" } });
    fireEvent.change(screen.getByLabelText("Vendor"), { target: { value: "v1" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    const call = await sent(calls, (c) => c.path.startsWith("POST"));
    expect(JSON.parse(String(call.init?.body))).toMatchObject({ name: "Chairs", vendor_id: "v1" });
  });

  it("says so without Manage Headcounts", async () => {
    serve({}, []);
    render(<HeadcountItems ceremonyId="c1" />);
    expect(await screen.findByText(/You don't have permission/)).toBeInTheDocument();
  });
});

describe("A Headcount Item's proposal", () => {
  it("shows Confirmed, Expected, Maximum, the splits and plates", async () => {
    serve({ "GET /headcount-items/i1/proposal": { body: proposed } });
    render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);

    const totals = await screen.findByTestId("totals");
    expect(within(totals).getByTestId("confirmed")).toHaveTextContent("5");
    expect(within(totals).getByTestId("maximum")).toHaveTextContent("9");
    expect(within(totals).getByTestId("expected")).toHaveTextContent("7");
    expect(screen.getByRole("row", { name: "Veg 2 3 4" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "No sugar 1 2 2" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Groom's Side 1 3 4" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Adult plates 4 6 8" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Child plates 1 1 1" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Infants (no plate) 1 1 1" })).toBeInTheDocument();
  });

  it("explains Expected in plain words, group by group", async () => {
    serve({ "GET /headcount-items/i1/proposal": { body: proposed } });
    render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);

    const why = await screen.findByTestId("explanation");
    expect(why).toHaveTextContent("+2 likely from 4 unanswered Guests");
    const groups = within(why).getAllByRole("listitem");
    expect(groups[0]).toHaveTextContent("Attending another Ceremony");
    expect(groups[0]).toHaveTextContent("1 Household · 1 Guest · 90% · about 0.9 coming");
    expect(groups[0]).not.toHaveTextContent("averaged");
    expect(groups[1]).toHaveTextContent("Out of town, no answer yet");
    expect(groups[1]).toHaveTextContent("2 Households · 3 Guests · 35% · about 1.1 coming");
    expect(groups[1]).toHaveTextContent("1 Household averaged with how similar Households answered");
  });

  const asked = (ai: unknown) => ({
    "GET /headcount-items/i1/proposal?ai=false": { body: proposed },
    "GET /headcount-items/i1/proposal": { body: { ...proposed, ai } },
  });

  it("shows the AI suggestion and its explanation as text beside the baseline", async () => {
    serve(asked({ number: 8, explanation: "Most <b>local</b> Households tend to come." }));
    render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);

    const card = await screen.findByTestId("ai");
    await vi.waitFor(() => expect(card).toHaveTextContent("8"));
    expect(card).toHaveTextContent("Most <b>local</b> Households tend to come.");
    expect(within(screen.getByTestId("totals")).getByTestId("expected")).toHaveTextContent("7");
  });

  it("says when the AI suggestion is unavailable, and why", async () => {
    serve(asked({ unavailable: "timeout" }));
    render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);

    const card = await screen.findByTestId("ai");
    await vi.waitFor(() => expect(card).toHaveTextContent("AI suggestion unavailable: the model took too long."));
  });

  it("shows only the baseline with no model set up", async () => {
    const calls = serve(asked(null));
    render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);

    await screen.findByTestId("totals");
    await sent(calls, (c) => c.path === "GET /api/headcount-items/i1/proposal");
    await vi.waitFor(() => expect(screen.queryByTestId("ai")).not.toBeInTheDocument());
  });

  it("says when nobody is left to answer", async () => {
    const all = { ...proposed, explanation: { added: 0, unanswered: 0, groups: [] } };
    serve({ "GET /headcount-items/i1/proposal": { body: all } });
    render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);
    expect(await screen.findByTestId("explanation")).toHaveTextContent("Everyone counted has answered");
  });

  it("renames and removes the Item", async () => {
    const calls = serve({
      "GET /headcount-items/i1/proposal": { body: proposed },
      "PATCH /headcount-items/i1": { body: { ...lunch, name: "Lunch" } },
      "DELETE /headcount-items/i1": { status: 204, body: null },
    });
    render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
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

describe("The Headcount rates", () => {
  const defaults = { answered_elsewhere: 90, local_silent: 60, out_of_town_silent: 35 };
  const settings = { ...defaults, ai_fallback: false };

  it("shows the rates and saves a change", async () => {
    const calls = serve({
      "GET /settings/headcounts": { body: defaults },
      "PUT /settings/headcounts": { body: { ...defaults, local_silent: 50 } },
    });
    render(<HeadcountRates />);

    const local = await screen.findByLabelText(/Local, no answer yet/);
    await vi.waitFor(() => expect(local).toHaveValue(60));
    fireEvent.change(local, { target: { value: "50" } });
    fireEvent.click(screen.getByRole("button", { name: "Save rates" }));

    const call = await sent(calls, (c) => c.path.startsWith("PUT"));
    expect(JSON.parse(String(call.init?.body))).toEqual({ ...defaults, local_silent: 50 });
    expect(await screen.findByRole("status")).toHaveTextContent("Saved");
  });

  it("offers the fallback outside India to the Super Admin only", async () => {
    const calls = serve(
      { "GET /settings/headcounts": { body: settings }, "PUT /settings/headcounts": { body: { ...settings, ai_fallback: true } } },
      ["manage_headcounts"],
      "super_admin",
    );
    render(<HeadcountRates />);

    const box = await screen.findByRole("checkbox", { name: /outside India/ });
    await vi.waitFor(() => expect(box).toBeEnabled());
    expect(box).not.toBeChecked();
    fireEvent.click(box);

    const call = await sent(calls, (c) => c.path.startsWith("PUT"));
    expect(JSON.parse(String(call.init?.body))).toEqual({ ai_fallback: true });
    await vi.waitFor(() => expect(box).toBeChecked());
  });

  it("shows an Admin no fallback switch", async () => {
    serve({ "GET /settings/headcounts": { body: settings } });
    render(<HeadcountRates />);

    await vi.waitFor(() => expect(screen.getByLabelText(/Local, no answer yet/)).toHaveValue(60));
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("says when a rate is refused", async () => {
    serve({ "GET /settings/headcounts": { body: defaults }, "PUT /settings/headcounts": { status: 422, body: { error: "invalid_request" } } });
    render(<HeadcountRates />);
    fireEvent.submit((await screen.findByRole("button", { name: "Save rates" })).closest("form")!);
    expect(await screen.findByRole("alert")).toHaveTextContent("0 to 100");
  });

  it("says so without Manage Headcounts", async () => {
    serve({}, []);
    render(<HeadcountRates />);
    expect(await screen.findByText(/You don't have permission/)).toBeInTheDocument();
  });
});
