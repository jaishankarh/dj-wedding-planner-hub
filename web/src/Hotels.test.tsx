import { render, screen, within } from "@testing-library/react";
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
const room = (over: Record<string, unknown> = {}) => ({
  id: "r1", hotel_id: "h1", name: "Deluxe Double", sleeps: 2, max_occupancy: 3, features: ["ac", "extra_bed_allowed"], active: true, ...over,
});
const hotel = (over: Record<string, unknown> = {}) => ({
  id: "h1", place_id: "p1", name: "Promenade Heritage Hotel", city: "Puducherry", address: null, unpinned: false,
  vendor_id: null, vendor_name: null, id_required_at_check_in: true, check_in_time: "14:00", check_out_time: "11:00", note: null, active_room_types: 1, ...over,
});
const vendorList = { "/api/vendors?active=true": { body: { vendors: [{ id: "v1", name: "Lotus Hotels Group" }] } } };
const list = { "/api/hotels": { body: { hotels: [hotel()] } } };
const detail = (rooms = [room()]) => ({ "/api/hotels/h1": { body: { ...hotel(), room_types: rooms } } });
const blocks = { "/api/room-types/r1/blocks": { body: { blocks: [{ night: "2027-02-11", rooms_held: 12, release_date: "2027-01-20" }, { night: "2027-02-12", rooms_held: 12, release_date: "2027-01-20" }] } } };

describe("the Hotels screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/hotels"));

  it("lists Hotels by city with ID at check-in, and opens one to show Room Types without prices", async () => {
    serve({ ...config, ...access(["manage_setup"]), ...list, ...detail() });
    render(<App />);

    const card = await screen.findByTestId("hotel");
    expect(card).toHaveTextContent("Promenade Heritage Hotel");
    expect(within(card).getByText("ID at check-in")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Puducherry" })).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Open Promenade Heritage Hotel" }));

    const rt = await screen.findByTestId("room-type");
    expect(rt).toHaveTextContent("Deluxe Double");
    expect(rt).toHaveTextContent("Sleeps 2, up to 3");
    expect(rt).toHaveTextContent("AC · Extra bed allowed");
    expect(rt).not.toHaveTextContent("₹");
    await userEvent.click(within(rt).getByRole("button", { name: "Edit Deluxe Double" }));
    expect(screen.queryByLabelText(/Usual price per night/)).not.toBeInTheDocument();
  });

  it("adds a Hotel from a picked Place", async () => {
    const calls = serve({
      ...config, ...access(["manage_setup"]), ...list,
      "/api/hotels": (init) => (init?.method === "POST" ? { status: 201, body: hotel({ id: "h2" }) } : { body: { hotels: [hotel()] } }),
    });
    const place = { id: "pl9", name: "Seaside", address: null, city: "Puducherry", kind: "hotel", lat: 1, lng: 2, pin_source: "google", unpinned: false, unpinned_reason: null, google_place_id: "g", scope: "shared", merged_into: null };
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ path: url, init });
      if (url === "/config.json") return new Response(JSON.stringify({ environment: "dev", release: "x", apiBase: "/api" }));
      if (url === "/api/my-access") return new Response(JSON.stringify({ role: "admin", role_label: "Admin", permissions: ["manage_setup"], held: [] }));
      if (url.startsWith("/api/places/search")) return new Response(JSON.stringify({ suggestions: [{ place_ref: "fake:x", name: "Seaside", secondary: "Puducherry", city: "Puducherry" }] }));
      if (url === "/api/places") return new Response(JSON.stringify(place), { status: 201 });
      if (url === "/api/hotels" && init?.method === "POST") return new Response(JSON.stringify(hotel({ id: "h2" })), { status: 201 });
      if (url === "/api/hotels") return new Response(JSON.stringify({ hotels: [hotel()] }));
      return new Response(JSON.stringify({ ...hotel({ id: "h2" }), room_types: [] }));
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Add a Hotel" }));
    await userEvent.type(screen.getByLabelText("Search for the Hotel's Place"), "sea");
    await userEvent.click(await screen.findByRole("button", { name: /^Seaside/ }));

    const made = await sent(calls, (c) => c.path === "/api/hotels" && c.init?.method === "POST");
    expect(JSON.parse(String(made.init?.body))).toEqual({ place_id: "pl9" });
  });

  it("edits ID required, times and the note", async () => {
    const calls = serve({ ...config, ...access(["manage_setup"]), ...list, ...vendorList, ...detail(), "/api/hotels/h1": () => ({ body: { ...hotel(), room_types: [room()] } }) });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Open Promenade Heritage Hotel" }));

    await userEvent.click(await screen.findByLabelText("ID required at check-in"));
    await userEvent.selectOptions(await screen.findByLabelText("Vendor (optional)"), "Lotus Hotels Group");
    await userEvent.type(screen.getByLabelText("Note"), "Ask for Rao");
    await userEvent.click(screen.getByRole("button", { name: "Save Hotel" }));

    const patch = await sent(calls, (c) => c.init?.method === "PATCH");
    expect(patch.path).toBe("/api/hotels/h1");
    expect(JSON.parse(String(patch.init?.body))).toEqual({ vendor_id: "v1", id_required_at_check_in: false, check_in_time: "14:00", check_out_time: "11:00", note: "Ask for Rao" });
  });

  it("with View Costs shows and sets prices, and says why a refused Room Type was refused", async () => {
    let answer: Route = { status: 422, body: { error: "max_below_sleeps" } };
    const calls = serve({
      ...config, ...access(["manage_setup", "view_costs"]), ...list,
      "/api/hotels/h1": { body: { ...hotel(), room_types: [room({ usual_price_per_night: 6500, extra_bed_price: 1200 })] } },
      "/api/room-types/r1": () => answer,
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Open Promenade Heritage Hotel" }));
    const rt = await screen.findByTestId("room-type");
    expect(rt).toHaveTextContent("₹6,500 a night, extra bed ₹1,200");

    await userEvent.click(within(rt).getByRole("button", { name: "Edit Deluxe Double" }));
    await userEvent.clear(screen.getByLabelText("Usual price per night (₹)"));
    await userEvent.type(screen.getByLabelText("Usual price per night (₹)"), "7000");
    await userEvent.click(screen.getByRole("button", { name: "Save Room Type" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Max occupancy can't be lower than how many it sleeps");

    answer = { body: room() };
    await userEvent.click(screen.getByRole("button", { name: "Save Room Type" }));
    await vi.waitFor(() => expect(calls.filter((c) => c.init?.method === "PATCH")).toHaveLength(2));
    expect(JSON.parse(String(calls.find((c) => c.init?.method === "PATCH")!.init?.body))).toMatchObject({ usual_price_per_night: 7000, extra_bed_price: 1200, sleeps: 2, max_occupancy: 3 });
  });

  it("enters a run of nights and edits one night", async () => {
    const calls = serve({ ...config, ...access(["manage_setup"]), ...list, ...detail(), ...blocks, "/api/room-types/r1/blocks/2027-02-11": { body: {} } });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Open Promenade Heritage Hotel" }));
    await userEvent.click(await screen.findByRole("button", { name: "Room Block for Deluxe Double" }));

    const nights = await screen.findAllByTestId("block-night");
    expect(nights).toHaveLength(2);
    expect(nights[0]).toHaveTextContent("12 rooms");

    await userEvent.click(within(nights[0]).getByRole("button", { name: /^Edit / }));
    await userEvent.clear(screen.getByLabelText("Rooms held this night"));
    await userEvent.type(screen.getByLabelText("Rooms held this night"), "6");
    await userEvent.click(screen.getByRole("button", { name: "Save this night" }));
    const one = await sent(calls, (c) => c.path === "/api/room-types/r1/blocks/2027-02-11");
    expect(JSON.parse(String(one.init?.body))).toEqual({ rooms_held: 6, release_date: "2027-01-20" });

    await userEvent.type(screen.getByLabelText("First night"), "2027-02-13");
    await userEvent.type(screen.getByLabelText("Last night"), "2027-02-14");
    await userEvent.type(screen.getByLabelText("Rooms held each night"), "8");
    await userEvent.type(screen.getByLabelText("Release date"), "2027-01-25");
    await userEvent.click(screen.getByRole("button", { name: "Hold these nights" }));
    const run = await sent(calls, (c) => c.path === "/api/room-types/r1/blocks" && c.init?.method === "POST");
    expect(JSON.parse(String(run.init?.body))).toEqual({ first_night: "2027-02-13", last_night: "2027-02-14", rooms_held: 8, release_date: "2027-01-25" });
  });

  it("shows a Manage Bookings holder everything read only", async () => {
    serve({ ...config, ...access(["manage_bookings"]), ...list, ...detail(), ...blocks });
    render(<App />);
    expect(await screen.findByText(/Manage Setup is needed to change them/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add a Hotel" })).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Open Promenade Heritage Hotel" }));
    expect(await screen.findByText("ID is required at check-in.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add a Room Type" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Edit Deluxe/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Room Block for Deluxe Double" }));
    expect(await screen.findAllByTestId("block-night")).toHaveLength(2);
    expect(screen.queryByLabelText("First night")).not.toBeInTheDocument();
  });

  it("refuses everyone else", async () => {
    serve({ ...config, ...access(["view_day"]), ...list });
    render(<App />);
    expect(await screen.findByText(/permission/i)).toBeInTheDocument();
  });
});
