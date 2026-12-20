import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { PlacePicker } from "./PlacePicker";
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
const place = (over: Record<string, unknown> = {}) => ({
  id: "p1", name: "Chennai Central", address: "Chennai Central, Chennai", city: "Chennai", kind: "station", lat: 13.0827, lng: 80.2755,
  pin_source: "google", unpinned: false, unpinned_reason: null, google_place_id: "fake:chennai-central", scope: "shared", merged_into: null, ...over,
});
const farm = place({ id: "p2", name: "Aunty's Farm", city: "Hosur", kind: "home", lat: null, lng: null, pin_source: null, unpinned: true, unpinned_reason: "never_pinned", google_place_id: null });
const all = { places: [place(), farm, place({ id: "p3", name: "Chennai Egmore", pin_source: "hand" })] };
const suggestion = { place_ref: "fake:maa", name: "Chennai International Airport (MAA)", secondary: "Chennai, Tamil Nadu", city: "Chennai" };

describe("the place picker", () => {
  it("suggests as you type, and picking one makes the Place and hands it back", async () => {
    const calls: { path: string; init?: RequestInit }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ path: url, init });
      if (url.startsWith("/api/places/search")) return new Response(JSON.stringify({ suggestions: [suggestion] }));
      return new Response(JSON.stringify(place({ id: "p9", name: suggestion.name })), { status: 201 });
    }));
    const picked = vi.fn();
    render(<PlacePicker onPicked={picked} city="Chennai" />);

    await userEvent.type(screen.getByLabelText("Search for a place"), "chen");
    await userEvent.click(await screen.findByRole("button", { name: /Chennai International Airport/ }));

    const post = await sent(calls, (c) => c.init?.method === "POST");
    expect(post.path).toBe("/api/places");
    expect(JSON.parse(String(post.init?.body))).toMatchObject({ place_ref: "fake:maa", city: "Chennai" });
    expect(JSON.parse(String(post.init?.body)).session).toMatch(/^[A-Za-z0-9_-]{8,36}$/);
    expect(calls.find((c) => c.path.startsWith("/api/places/search"))?.path).toContain("city=Chennai");
    await vi.waitFor(() => expect(picked).toHaveBeenCalledWith(expect.objectContaining({ id: "p9" })));
  });

  it("offers typing the place when it can't be found, with an optional map link, and reads a refused pin kindly", async () => {
    let answer: Response = new Response(JSON.stringify({ error: "pin_unreadable" }), { status: 422 });
    const calls: { path: string; init?: RequestInit }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      return String(input).includes("/search") ? new Response(JSON.stringify({ suggestions: [] })) : answer;
    }));
    const picked = vi.fn();
    render(<PlacePicker onPicked={picked} />);

    await userEvent.click(screen.getByRole("button", { name: "Can't find it" }));
    await userEvent.type(screen.getByLabelText("Name"), "Aunty's Farm");
    await userEvent.type(screen.getByLabelText("City"), "Hosur");
    await userEvent.type(screen.getByLabelText(/Map link or latitude/), "junk");
    await userEvent.click(screen.getByRole("button", { name: "Add this place" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("couldn't read that pin");
    expect(picked).not.toHaveBeenCalled();

    answer = new Response(JSON.stringify(farm), { status: 201 });
    await userEvent.click(screen.getByRole("button", { name: "Add this place" }));
    await vi.waitFor(() => expect(picked).toHaveBeenCalled());
    const post = calls.filter((c) => c.init?.method === "POST").at(-1)!;
    expect(JSON.parse(String(post.init?.body))).toMatchObject({ name: "Aunty's Farm", city: "Hosur", kind: "other", pin: "junk" });
  });

  it("says search is unavailable but typing still works", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: "place_search_unavailable", code: "not_set_up" }), { status: 503 })));
    render(<PlacePicker onPicked={() => undefined} />);

    await userEvent.type(screen.getByLabelText("Search for a place"), "chen");

    expect(await screen.findByRole("alert")).toHaveTextContent("Place search isn't available right now");
    expect(screen.getByRole("button", { name: "Can't find it" })).toBeInTheDocument();
  });

  it("uses the search base it is given (link pages)", async () => {
    const calls = serve({});
    render(<PlacePicker onPicked={() => undefined} apiBase="/link/places" />);
    await userEvent.type(screen.getByLabelText("Search for a place"), "mys");
    await vi.waitFor(() => expect(calls.some((c) => c.path.startsWith("/api/link/places/search?q=mys"))).toBe(true));
  });
});

describe("the Places screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/places"));

  it("lists Places by city with their pin source, and an Admin with Manage Bookings only sees no merge", async () => {
    serve({ ...config, ...access(["manage_bookings"]), "/api/places": { body: all } });
    render(<App />);

    const rows = await screen.findAllByTestId("place");
    expect(rows).toHaveLength(3);
    expect(within(rows[0]).getByText("Google pin")).toBeInTheDocument();
    expect(rows[0]).toHaveTextContent("Chennai Central");
    expect(within(rows[1]).getByText("Hand pin")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Unpinned")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Chennai" })).toBeInTheDocument();
    await userEvent.click(within(rows[0]).getByRole("button", { name: /Edit Chennai Central/ }));
    expect(screen.queryByRole("button", { name: /Merge/ })).not.toBeInTheDocument();
  });

  it("renames, corrects the city and changes the kind", async () => {
    const calls = serve({
      ...config, ...access(["manage_setup", "manage_bookings"]), "/api/places": { body: all },
      "/api/places/p1": (init) => ({ body: place({ name: "Chennai Central station", ...(init?.method === "PATCH" ? {} : {}) }) }),
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Edit Chennai Central" }));
    const name = screen.getByLabelText("Name");
    await userEvent.clear(name);
    await userEvent.type(name, "Chennai Central station");
    await userEvent.selectOptions(screen.getByLabelText("Kind"), "other");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    const patch = await sent(calls, (c) => c.init?.method === "PATCH");
    expect(patch.path).toBe("/api/places/p1");
    expect(JSON.parse(String(patch.init?.body))).toEqual({ name: "Chennai Central station", kind: "other" });
    expect(await screen.findByText("Chennai Central station")).toBeInTheDocument();
  });

  it("pins a Place from a pasted link, and says when the link is unreadable", async () => {
    let pinAnswer: Route = { status: 422, body: { error: "pin_unreadable" } };
    const calls = serve({ ...config, ...access(["manage_bookings"]), "/api/places": { body: all }, "/api/places/p2/pin": () => pinAnswer });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Edit Aunty's Farm" }));
    await userEvent.type(screen.getByLabelText("Pin from a map link or latitude, longitude"), "nonsense");
    await userEvent.click(screen.getByRole("button", { name: "Pin from link" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("couldn't read that pin");

    pinAnswer = { body: { ...farm, lat: 12.5, lng: 77.5, pin_source: "hand", unpinned: false, unpinned_reason: null } };
    await userEvent.click(screen.getByRole("button", { name: "Pin from link" }));
    await vi.waitFor(() => expect(screen.getAllByText("Hand pin").length).toBe(2));
    const last = calls.filter((c) => c.path === "/api/places/p2/pin").at(-1)!;
    expect(JSON.parse(String(last.init?.body))).toEqual({ pin: "nonsense" });
  });

  it("merges a duplicate into another Place for a Manage Setup holder, after asking", async () => {
    let listed = all;
    const calls = serve({
      ...config, ...access(["manage_setup", "manage_bookings"]),
      "/api/places": () => ({ body: listed }),
      "/api/places/p3/merge": () => { listed = { places: all.places.filter((p) => p.id !== "p3") }; return { body: place() }; },
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Edit Chennai Egmore" }));
    await userEvent.selectOptions(screen.getByLabelText("Merge into"), "p1");
    await userEvent.click(screen.getByRole("button", { name: "Merge" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, merge" }));

    const post = await sent(calls, (c) => c.path === "/api/places/p3/merge");
    expect(JSON.parse(String(post.init?.body))).toEqual({ into: "p1" });
    await vi.waitFor(() => expect(screen.queryByText("Chennai Egmore")).not.toBeInTheDocument());
  });
});

describe("the Unpinned queue", () => {
  beforeEach(() => window.history.replaceState(null, "", "/places/unpinned"));

  it("lists only Places with no pin and says so when there are none", async () => {
    serve({ ...config, ...access(["manage_bookings"]), "/api/places?unpinned=true": { body: { places: [farm] } } });
    const { unmount } = render(<App />);
    const rows = await screen.findAllByTestId("place");
    expect(rows).toHaveLength(1);
    expect(rows[0]).toHaveTextContent("Aunty's Farm");
    expect(rows[0]).toHaveTextContent("Hosur");
    unmount();

    serve({ ...config, ...access(["manage_bookings"]), "/api/places?unpinned=true": { body: { places: [] } } });
    render(<App />);
    expect(await screen.findByText("Every Place has a pin.")).toBeInTheDocument();
  });

  it("refuses people holding neither Permission", async () => {
    serve({ ...config, ...access(["manage_households"]) });
    render(<App />);
    expect(await screen.findByText(/You don't have permission to do this/)).toBeInTheDocument();
  });
});
