import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent } from "./test-calls";

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route | ((init?: RequestInit) => Route)>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const found = routes[String(input)];
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const access = (permissions: string[]) => ({ "/api/my-access": { body: { role: "admin", role_label: "Admin", permissions, held: [] } } });
const caterer = { id: "v1", name: "Seed Kitchen Caterers", kind: "caterer", cities: ["Puducherry"], all_cities: false, contact_phone: "+91 90000 00001", contact_email: null, note: null, active: true, ceremony_ids: [] };
const suv = { id: "t1", name: "SUV", seats: 6, usual_price_per_trip: 4000, step_free: false, wheelchair_ready: false, cities: [], all_cities: true, active: true };

beforeEach(() => {
  history.pushState({}, "", "/");
});

describe("Vendors", () => {
  it("lists vendors and adds one", async () => {
    const calls = serve({ ...config, ...access(["manage_setup"]), "/api/vendors": (init) => (init?.method === "POST" ? { status: 201, body: caterer } : { body: { vendors: [caterer] } }) });
    history.pushState({}, "", "/vendors");
    render(<App />);
    expect(await screen.findByText("Seed Kitchen Caterers")).toBeInTheDocument();
    expect(screen.getByText(/Caterer · Puducherry/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Add a vendor" }));
    await userEvent.type(screen.getByLabelText("Name"), "New Decor");
    await userEvent.type(screen.getByLabelText(/^Cities/), "Chennai, Hosur");
    await userEvent.click(screen.getByRole("button", { name: "Add vendor" }));

    const post = await sent(calls, (c) => c.init?.method === "POST");
    expect(JSON.parse(String(post.init?.body))).toMatchObject({ name: "New Decor", kind: "caterer", cities: ["Chennai", "Hosur"], all_cities: false });
  });

  it("deactivates a vendor with a PATCH, never a delete", async () => {
    const calls = serve({ ...config, ...access(["manage_setup"]), "/api/vendors": { body: { vendors: [caterer] } }, "/api/vendors/v1": { body: { ...caterer, active: false } } });
    history.pushState({}, "", "/vendors");
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Seed Kitchen Caterers" }));
    await userEvent.click(screen.getByRole("button", { name: "Deactivate" }));
    const patch = await sent(calls, (c) => c.init?.method === "PATCH");
    expect(JSON.parse(String(patch.init?.body))).toEqual({ active: false });
  });

  it("marks the Ceremonies a vendor serves", async () => {
    const programme = { ceremonies: [{ id: "c1", name: "Muhurtham" }, { id: "c2", name: "Reception" }] };
    const calls = serve({
      ...config, ...access(["manage_setup"]), "/api/ceremonies": { body: programme },
      "/api/vendors": { body: { vendors: [{ ...caterer, ceremony_ids: ["c1"] }] } },
      "/api/vendors/v1/ceremonies": { body: caterer },
    });
    history.pushState({}, "", "/vendors");
    render(<App />);
    expect(await screen.findByText("Serves: Muhurtham")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ceremonies for Seed Kitchen Caterers" }));
    expect(screen.getByRole("checkbox", { name: "Muhurtham" })).toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: "Reception" }));
    await userEvent.click(screen.getByRole("button", { name: "Save Ceremonies" }));
    const put = await sent(calls, (c) => c.init?.method === "PUT");
    expect(JSON.parse(String(put.init?.body))).toEqual({ ceremony_ids: ["c1", "c2"] });
  });

  it("says Manage Setup is needed for someone without it", async () => {
    serve({ ...config, ...access(["manage_bookings"]) });
    history.pushState({}, "", "/vendors");
    render(<App />);
    expect(await screen.findByText(/You don't have permission to do this/)).toBeInTheDocument();
  });
});

describe("Vehicle Types", () => {
  it("shows and sends the price only for someone holding View Costs", async () => {
    const priceless = { ...suv };
    delete (priceless as Partial<typeof suv>).usual_price_per_trip;
    serve({ ...config, ...access(["manage_setup"]), "/api/vehicle-types": { body: { vehicle_types: [priceless] } } });
    history.pushState({}, "", "/vehicle-types");
    const first = render(<App />);
    expect(await screen.findByText(/6 seats · All cities/)).toBeInTheDocument();
    expect(screen.queryByText(/Usual price/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Add a vehicle type" }));
    expect(screen.queryByLabelText(/Usual price per trip/)).toBeNull();
    first.unmount();

    const calls = serve({ ...config, ...access(["manage_setup", "view_costs"]), "/api/vehicle-types": (init) => (init?.method === "POST" ? { status: 201, body: suv } : { body: { vehicle_types: [suv] } }) });
    render(<App />);
    expect(await screen.findByText(/Usual price ₹4,000 per trip/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add a vehicle type" }));
    await userEvent.type(screen.getByLabelText("Name"), "Minibus");
    await userEvent.type(screen.getByLabelText("Seats"), "8");
    await userEvent.type(screen.getByLabelText(/Usual price per trip/), "3200");
    await userEvent.click(screen.getByLabelText("Wheelchair-ready"));
    expect(screen.getByLabelText("Step-free")).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Add vehicle type" }));
    const post = await sent(calls, (c) => c.init?.method === "POST");
    expect(JSON.parse(String(post.init?.body))).toMatchObject({ name: "Minibus", seats: 8, usual_price_per_trip: 3200, step_free: true, wheelchair_ready: true });
  });

  it("reads a refused seat count kindly", async () => {
    serve({ ...config, ...access(["manage_setup"]), "/api/vehicle-types": (init) => (init?.method === "POST" ? { status: 422, body: { error: "seats_below_one" } } : { body: { vehicle_types: [] } }) });
    history.pushState({}, "", "/vehicle-types");
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Add a vehicle type" }));
    await userEvent.type(screen.getByLabelText("Name"), "Nothing");
    await userEvent.type(screen.getByLabelText("Seats"), "0");
    await userEvent.click(screen.getByRole("button", { name: "Add vehicle type" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("at least 1 seat");
  });
});
