import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

// Birth date or age and the Age Group beside every Guest (Spec 2.1, #140).

type Reply = { status?: number; body?: unknown };

function serve(routes: Record<string, Reply>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, init });
      const r = routes[url];
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const entered = { by: { id: "u1", name: "Arvind Seedwell" }, how: "phone", at: "2027-01-04T09:00:00+00:00" };
const base = { side: "bride", diet: "veg", food_needs: [], access_needs: [], staff_note: null, origin: "staff", details_entered: entered };
const suresh = { ...base, id: "g1", name: "Suresh Rao", birth_date: null, stated_age: null, age_group: "adult" };
const kid = { ...base, id: "g2", name: "Kid Rao", birth_date: "2020-02-02", stated_age: null, age_group: "child" };
const baby = { ...base, id: "g3", name: "Baby Rao", birth_date: null, stated_age: 1, age_group: "infant" };
const household = {
  id: "h1", name: "Rao family", default_side: "bride", preferred_language: "en", preferred_channel: null, home_city: null,
  created_at: "2027-01-04T09:00:00+00:00", removed: false, guests: [baby, kid, suresh], contacts: [], warnings: [],
};
const mine = (permissions: string[]) => ({ "/api/my-access": { body: { permissions } } });

describe("Ages and Age Groups", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households/h1"));

  it("shows the Age Group beside every Guest, and the age or birth date", async () => {
    serve({ "/api/households/h1": { body: household }, ...mine(["manage_households"]) });
    render(<App />);

    const [first, second, third] = await screen.findAllByTestId("guest");
    expect(within(first).getByTestId("age-group")).toHaveTextContent("Infant");
    expect(first).toHaveTextContent("Age 1");
    expect(within(second).getByTestId("age-group")).toHaveTextContent("Child");
    expect(second).toHaveTextContent("Born 2 Feb 2020");
    expect(within(third).getByTestId("age-group")).toHaveTextContent("Adult");
    expect(third).toHaveTextContent("Age not given");
  });

  it("shows the age fields read-only without Enter RSVPs, and locks a minor's details", async () => {
    serve({ "/api/households/h1": { body: household }, ...mine(["manage_households"]) });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Kid Rao" }));

    const form = screen.getByRole("form", { name: "Edit Kid Rao" });
    expect(within(form).getByLabelText("Birth date")).toBeDisabled();
    expect(within(form).getByLabelText("or Age in years")).toBeDisabled();
    expect(within(form).getByLabelText("Diet")).toBeDisabled();
    expect(form).toHaveTextContent("Only people who hold Enter RSVPs");
    expect(within(form).getByLabelText("Staff Note")).toBeEnabled();
  });

  it("leaves an adult's details open without Enter RSVPs and sends no age", async () => {
    const calls = serve({
      "/api/households/h1": { body: household }, "/api/households/h1/guests/g1": { body: household }, ...mine(["manage_households"]),
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Suresh Rao" }));
    const form = screen.getByRole("form", { name: "Edit Suresh Rao" });
    expect(within(form).getByLabelText("Diet")).toBeEnabled();
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));

    const patch = await vi.waitFor(() => calls.find((c) => c.init?.method === "PATCH") ?? Promise.reject(new Error("the request was not sent yet")));
    const sent = JSON.parse(String(patch.init?.body));
    expect(sent).not.toHaveProperty("birth_date");
    expect(sent).not.toHaveProperty("stated_age");
  });

  it("lets a holder of Enter RSVPs enter an age, one of the two", async () => {
    const calls = serve({
      "/api/households/h1": { body: household }, "/api/households/h1/guests/g1": { body: household },
      ...mine(["manage_households", "enter_rsvps"]),
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Suresh Rao" }));
    const form = screen.getByRole("form", { name: "Edit Suresh Rao" });
    await userEvent.type(within(form).getByLabelText("or Age in years"), "42");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));

    const patch = await vi.waitFor(() => calls.find((c) => c.init?.method === "PATCH") ?? Promise.reject(new Error("the request was not sent yet")));
    const sent = JSON.parse(String(patch.init?.body));
    expect(sent).toMatchObject({ birth_date: null, stated_age: 42 });
  });

  it("says why when the API refuses an age", async () => {
    serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/guests/g1": { status: 422, body: { error: "invalid_request", fields: { stated_age: "minor_cannot_own_contact" } } },
      ...mine(["manage_households", "enter_rsvps"]),
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Suresh Rao" }));
    const form = screen.getByRole("form", { name: "Edit Suresh Rao" });
    await userEvent.type(within(form).getByLabelText("or Age in years"), "9");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Move that Contact to the Household first");
  });
});
