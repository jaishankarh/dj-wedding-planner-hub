import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

// The Household Size Cap (Spec 2.1, #141): the refusal message, the over-cap warning and its list filter.

type Reply = { status?: number; body?: unknown };

function serve(routes: Record<string, Reply | ((init?: RequestInit) => Reply)>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, init });
      const key = Object.keys(routes).find((k) => url === k || url.startsWith(`${k}?`));
      const found = key ? routes[key] : undefined;
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const guest = (n: number) => ({ id: `g${n}`, name: `Guest ${n}`, side: "bride", diet: null, food_needs: [], access_needs: [], staff_note: null, origin: "staff", birth_date: null, stated_age: null, age_group: null });
const household = {
  id: "h1", name: "Rao family, Mysuru", default_side: "bride", preferred_language: "kn", preferred_channel: null, home_city: "Mysuru",
  home_location: null, created_at: "2027-01-04T09:00:00+00:00", removed: false, guests: [1, 2, 3].map(guest), contacts: [], warnings: [],
};

describe("The Household Size Cap", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households/h1"));

  it("says this Household already has 8 Guests, the most allowed, when an add is refused at the cap", async () => {
    serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/guests": { status: 409, body: { error: "household_full", size_cap: 8, guest_count: 8 } },
    });
    render(<App />);
    await userEvent.type(await screen.findByLabelText("Guest name"), "Ninth Person");
    await userEvent.click(screen.getByRole("button", { name: "Add Guest" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This Household already has 8 Guests, the most allowed.");
  });

  it("uses the real numbers when the cap was lowered below the Household's size", async () => {
    serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/guests": { status: 409, body: { error: "household_full", size_cap: 5, guest_count: 6 } },
    });
    render(<App />);
    await userEvent.type(await screen.findByLabelText("Guest name"), "Another");
    await userEvent.click(screen.getByRole("button", { name: "Add Guest" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This Household already has 6 Guests, more than the 5 now allowed.");
  });

  it("shows the over-cap warning on the Household screen", async () => {
    serve({ "/api/households/h1": { body: { ...household, warnings: ["over_size_cap"] } } });
    render(<App />);

    expect(await screen.findByRole("status")).toHaveTextContent("This Household has 3 Guests, more than the Size Cap now allows. Nobody is removed");
  });
});

describe("The Households list and the Size Cap", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households"));

  it("marks over-cap Households and filters on them", async () => {
    const row = { id: "h1", name: "Rao family, Mysuru", default_side: "bride", preferred_language: "kn", preferred_channel: null, home_city: "Mysuru", guest_count: 6, sides: { bride: 6, groom: 0 }, warnings: ["over_size_cap"] };
    const calls = serve({ "/api/households": { body: { households: [row], total: 1 } } });
    render(<App />);

    expect(await screen.findByTestId("household")).toHaveTextContent("Over the Size Cap");
    await userEvent.click(screen.getByLabelText("Only those over the Size Cap"));
    await vi.waitFor(() => expect(calls.some((c) => c.url.includes("over_cap=true"))).toBe(true));
  });
});
