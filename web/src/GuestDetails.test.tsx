import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

// Guest details on the Household screen: Diet, Food and Access Needs, the Staff Note, who last
// entered them, and removing a Guest (Spec 2.1, #138).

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

const entered = { by: { id: "u1", name: "Arvind Seedwell" }, how: "phone", at: "2027-01-04T09:00:00+00:00" };
const padma = {
  id: "g2", name: "Padma Rao", side: "bride", diet: "jain", food_needs: ["no_sugar"], access_needs: ["wheelchair"],
  staff_note: "Travels with a helper", origin: "staff", details_entered: entered,
};
const suresh = { id: "g1", name: "Suresh Rao", side: "bride", diet: null, food_needs: [], access_needs: [], staff_note: null, origin: "staff", details_entered: { ...entered, how: "app" } };
const household = {
  id: "h1", name: "Rao family, Mysuru", default_side: "bride", preferred_language: "kn", preferred_channel: null, home_city: "Mysuru",
  created_at: "2027-01-04T09:00:00+00:00", removed: false, guests: [padma, suresh], contacts: [], warnings: [],
};

describe("Guest details", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households/h1"));

  it("shows each Guest's Diet, needs, Staff Note and who last entered them, when and how", async () => {
    serve({ "/api/households/h1": { body: household } });
    render(<App />);

    const [first, second] = await screen.findAllByTestId("guest");
    expect(first).toHaveTextContent("Jain · No sugar · Wheelchair");
    expect(first).toHaveTextContent("Staff Note: Travels with a helper");
    expect(first).toHaveTextContent("Last entered by Arvind Seedwell · By phone · 4 Jan 2027");
    expect(second).toHaveTextContent("Diet not answered");
    expect(second).not.toHaveTextContent("Staff Note");
  });

  it("edits the details, saying Staff Notes are not for diagnoses", async () => {
    const calls = serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/guests/g1": { body: { ...household, guests: [padma, { ...suresh, diet: "veg" }] } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Suresh Rao" }));
    const form = screen.getByRole("form", { name: "Edit Suresh Rao" });

    expect(form).toHaveTextContent("Not for diagnoses or medical details: those belong in a Health Note.");
    await userEvent.selectOptions(within(form).getByLabelText("Diet"), "veg");
    await userEvent.click(within(form).getByLabelText("Low salt"));
    await userEvent.click(within(form).getByLabelText("Can't manage stairs"));
    await userEvent.type(within(form).getByLabelText("Staff Note"), "Prefers lower berth");
    await userEvent.selectOptions(within(form).getByLabelText("How was this given?"), "in_person");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));

    const patch = await vi.waitFor(() => calls.find((c) => c.init?.method === "PATCH") ?? Promise.reject(new Error("no PATCH yet")));
    expect(JSON.parse(String(patch.init?.body))).toEqual({
      name: "Suresh Rao", side: "bride", diet: "veg", food_needs: ["low_salt"], access_needs: ["no_stairs"],
      staff_note: "Prefers lower berth", how: "in_person",
    });
  });

  it("sends a not-answered Diet as null, never as Veg", async () => {
    const calls = serve({ "/api/households/h1": { body: household }, "/api/households/h1/guests/g2": { body: household } });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Padma Rao" }));
    const form = screen.getByRole("form", { name: "Edit Padma Rao" });
    await userEvent.selectOptions(within(form).getByLabelText("Diet"), "");
    await vi.waitFor(() => expect(within(form).getByLabelText("Diet")).toHaveValue(""));
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));

    const patch = await vi.waitFor(() => calls.find((c) => c.init?.method === "PATCH") ?? Promise.reject(new Error("no PATCH yet")));
    expect(JSON.parse(String(patch.init?.body)).diet).toBeNull();
  });

  it("removes a Guest after asking, and the Guest leaves the list", async () => {
    const calls = serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/guests/g1/remove": { body: { ...household, guests: [padma] } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Suresh Rao" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove Guest" }));
    expect(screen.getByText(/disappear from this Household and its counts/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Yes, remove Suresh Rao" }));

    await waitFor(() => expect(screen.getAllByTestId("guest")).toHaveLength(1));
    expect(calls.some((c) => c.url === "/api/households/h1/guests/g1/remove" && c.init?.method === "POST")).toBe(true);
  });
});
