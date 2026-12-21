import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent } from "./test-calls";
import { registerSetupSection } from "./setupSections";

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
const me = { "/api/auth/me": { body: { id: "1", name: "Lakshmi Testrao", email: "l@seed.invalid", role: "admin" } }, "/api/auth/sessions": { body: { sessions: [] } } };
const access = (permissions: string[]) => ({ "/api/my-access": { body: { role: "admin", role_label: "Admin", permissions, held: [] } } });
const haldi = { id: "c1", name: "Haldi", kind: "marriage", kind_label: "Marriage", city: "Bengaluru", date: null, start_time: null, venue: null, dated: false, has_proposed_change: false };
const muhurtham = { ...haldi, id: "c2", name: "Muhurtham", date: "2027-02-14", start_time: "09:30", venue: "Seed Palace Grounds", dated: true };
const programme = { ceremonies: [muhurtham, haldi], first_ceremony_date: "2027-02-14", undated_count: 1 };
const kinds = {
  kinds: [
    { key: "marriage", label: "Marriage", default_city: "Bengaluru" },
    { key: "reception_party", label: "Reception & Party", default_city: "Puducherry" },
  ],
  city_suggestions: ["Bengaluru", "Puducherry"],
};

describe("the Setup Panel", () => {
  beforeEach(() => window.history.replaceState(null, "", "/setup"));

  it("shows C, how many Ceremonies have no date, and the sections the person may use", async () => {
    serve({ ...config, ...access(["manage_setup"]), "/api/ceremonies": { body: programme } });
    render(<App />);

    expect(await screen.findByTestId("setup-c")).toHaveTextContent("Sun, 14 Feb 2027");
    expect(screen.getByTestId("setup-undated")).toHaveTextContent("1 Ceremony still has no date");
    expect(screen.getByRole("link", { name: /Ceremonies/ })).toHaveAttribute("href", "/ceremonies");
  });

  it("shows Date to be announced while no Ceremony has a date", async () => {
    serve({ ...config, ...access(["manage_setup"]), "/api/ceremonies": { body: { ceremonies: [haldi], first_ceremony_date: null, undated_count: 1 } } });
    render(<App />);

    expect(await screen.findByTestId("setup-c")).toHaveTextContent("Date to be announced");
  });

  it("lists a section another spec registers, and hides one the person can't use, with no change to the shell", async () => {
    registerSetupSection({ key: "test-places", title: "Test Places", description: "Where things happen.", permission: "manage_setup", path: "/test-places" });
    registerSetupSection({ key: "test-secret", title: "Test Secret", description: "Not for you.", permission: "view_costs", path: "/test-secret" });
    serve({ ...config, ...access(["manage_setup"]), "/api/ceremonies": { body: programme } });
    render(<App />);

    expect(await screen.findByRole("link", { name: /Test Places/ })).toHaveAttribute("href", "/test-places");
    expect(screen.queryByText("Test Secret")).not.toBeInTheDocument();
  });

  it("tells a person without Manage Setup they don't have permission", async () => {
    serve({ ...config, ...access(["manage_households"]), "/api/ceremonies": { body: programme } });
    render(<App />);

    expect(await screen.findByText(/You don't have permission to do this/)).toBeInTheDocument();
    expect(screen.queryByTestId("setup-c")).not.toBeInTheDocument();
  });

  it("lets a Manage Bookings holder in, showing only the sections they may use", async () => {
    serve({ ...config, ...access(["manage_bookings"]), "/api/ceremonies": { body: programme } });
    render(<App />);

    expect(await screen.findByRole("link", { name: /Unpinned queue/ })).toHaveAttribute("href", "/places/unpinned");
    expect(screen.queryByRole("link", { name: /Ceremony Kinds/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Places/ })).not.toBeInTheDocument();
  });

  it("registers Places for Manage Setup", async () => {
    serve({ ...config, ...access(["manage_setup"]), "/api/ceremonies": { body: programme } });
    render(<App />);
    expect(await screen.findByRole("link", { name: /^Places/ })).toHaveAttribute("href", "/places");
  });

  it("is on the home screen only for Manage Setup holders; Ceremonies is there for everyone", async () => {
    window.history.replaceState(null, "", "/");
    serve({ ...config, ...me, ...access(["manage_setup"]) });
    const { unmount } = render(<App />);
    expect(await screen.findByRole("link", { name: "Setup" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ceremonies" })).toBeInTheDocument();
    unmount();

    serve({ ...config, ...me, ...access(["manage_households"]) });
    render(<App />);
    expect(await screen.findByRole("link", { name: "Ceremonies" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Setup" })).not.toBeInTheDocument();
  });
});

describe("the Ceremonies screens", () => {
  beforeEach(() => window.history.replaceState(null, "", "/ceremonies"));

  it("shows the programme to every staff person, with what is still to be announced, and no Add without Manage Setup", async () => {
    serve({ ...config, ...access([]), "/api/ceremonies": { body: programme } });
    render(<App />);

    const items = await screen.findAllByTestId("ceremony");
    expect(items[0]).toHaveTextContent("Muhurtham");
    expect(items[0]).toHaveTextContent("Sun, 14 Feb 2027 · 9:30 am");
    expect(items[0]).toHaveTextContent("Seed Palace Grounds, Bengaluru");
    expect(items[1]).toHaveTextContent("Date to be announced");
    expect(items[1]).toHaveTextContent("Venue to be announced, Bengaluru");
    expect(items[1]).toHaveTextContent("Marriage");
    expect(screen.queryByRole("link", { name: "Add a Ceremony" })).not.toBeInTheDocument();
  });

  it("shows C and how many Ceremonies still have no date, or Date to be announced while none has", async () => {
    serve({ ...config, ...access([]), "/api/ceremonies": { body: { ...programme, ceremonies: [muhurtham, haldi, { ...haldi, id: "c3" }], undated_count: 2 } } });
    const { unmount } = render(<App />);

    expect(await screen.findByTestId("ceremonies-c")).toHaveTextContent("Sun, 14 Feb 2027");
    expect(screen.getByTestId("ceremonies-undated")).toHaveTextContent("2 Ceremonies still have no date.");
    unmount();

    serve({ ...config, ...access([]), "/api/ceremonies": { body: { ceremonies: [haldi], first_ceremony_date: null, undated_count: 1 } } });
    render(<App />);
    expect(await screen.findByTestId("ceremonies-c")).toHaveTextContent("Date to be announced");
    expect(screen.getByTestId("ceremonies-undated")).toHaveTextContent("1 Ceremony still has no date.");
  });

  it("lets a Manage Setup holder add a Ceremony by name and Kind, with the city from the Kind", async () => {
    window.history.replaceState(null, "", "/ceremonies/new");
    const calls = serve({
      ...config,
      ...access(["manage_setup"]),
      "/api/ceremony-kinds": { body: kinds },
      "/api/ceremonies": (init) => (init?.method === "POST" ? { status: 201, body: { ...haldi, id: "c9", name: "Sangeet", kind: "reception_party", city: "Puducherry" } } : { body: programme }),
      "/api/ceremonies/c9": { body: { ...haldi, id: "c9", name: "Sangeet", kind: "reception_party", kind_label: "Reception & Party", city: "Puducherry", history: [] } },
    });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Name"), "Sangeet");
    await userEvent.click(screen.getByLabelText(/Reception & Party/));
    expect(screen.getByTestId("new-city")).toHaveTextContent("Puducherry");
    await userEvent.click(screen.getByRole("button", { name: "Add Ceremony" }));

    const post = await sent(calls, (c) => c.init?.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ name: "Sangeet", kind: "reception_party" });
    expect(await screen.findByRole("heading", { name: "Sangeet" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/ceremonies/c9");
  });

  it("says plainly when a name is refused", async () => {
    window.history.replaceState(null, "", "/ceremonies/new");
    serve({ ...config, ...access(["manage_setup"]), "/api/ceremony-kinds": { body: kinds }, "/api/ceremonies": { status: 422, body: { error: "invalid_name" } } });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Name"), "   ");
    await userEvent.click(screen.getByRole("button", { name: "Add Ceremony" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("A name must be 1 to 80 characters.");
  });

  it("edits the name and Kind, and says the city stays when the new Kind's default differs", async () => {
    window.history.replaceState(null, "", "/ceremonies/c1");
    serve({
      ...config,
      ...access(["manage_setup"]),
      "/api/ceremony-kinds": { body: kinds },
      "/api/ceremonies/c1": (init) =>
        init?.method === "PATCH"
          ? { body: { ...haldi, name: "Haldi & Mehendi", kind: "reception_party", kind_label: "Reception & Party", kind_city_differs: true } }
          : { body: { ...haldi, history: [] } },
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Edit name and Kind" }));
    const name = screen.getByLabelText("Name");
    await userEvent.clear(name);
    await userEvent.type(name, "Haldi & Mehendi");
    await userEvent.click(screen.getByLabelText(/Reception & Party/));
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("heading", { name: "Haldi & Mehendi" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("still in Bengaluru");
    expect(screen.getByRole("status")).toHaveTextContent("Schedule Change");
  });

  it("shows the schedule read-only with no edit for someone without Manage Setup", async () => {
    window.history.replaceState(null, "", "/ceremonies/c2");
    serve({ ...config, ...access([]), "/api/ceremonies/c2": { body: { ...muhurtham, history: [] } } });
    render(<App />);

    const schedule = await screen.findByTestId("schedule");
    expect(within(schedule).getByText("Sun, 14 Feb 2027")).toBeInTheDocument();
    expect(within(schedule).getByText("9:30 am")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit name and Kind" })).not.toBeInTheDocument();
  });
});

describe("the Ceremony Kinds screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/ceremony-kinds"));

  it("lets the Super Admin change a default city, says nothing existing moves, and shows the history", async () => {
    const history = { changes: [{ kind: "reception_party", kind_label: "Reception & Party", old: "Puducherry", new: "Chennai", by: "Meera Seedwell", at: "2027-01-04T09:00:00Z" }] };
    const calls = serve({
      ...config,
      ...access(["manage_setup", "set_ceremony_kind_city"]),
      "/api/ceremony-kinds": { body: kinds },
      "/api/ceremony-kinds/history": { body: history },
      "/api/ceremony-kinds/reception_party": { body: { key: "reception_party", label: "Reception & Party", default_city: "Chennai" } },
    });
    render(<App />);

    const reception = (await screen.findAllByTestId("kind"))[1];
    expect(reception).toHaveTextContent("Puducherry");
    await userEvent.click(within(reception).getByRole("button", { name: "Change the default city for Reception & Party" }));
    const city = within(reception).getByLabelText("Default city for Reception & Party");
    await userEvent.clear(city);
    await userEvent.type(city, "Chennai");
    await userEvent.click(within(reception).getByRole("button", { name: "Save" }));

    const patch = await sent(calls, (c) => c.init?.method === "PATCH");
    expect(JSON.parse(String(patch?.init?.body))).toEqual({ default_city: "Chennai" });
    expect(await screen.findByRole("status")).toHaveTextContent("New Reception & Party Ceremonies will start in Chennai. Existing Ceremonies have not moved.");
    expect(screen.getAllByTestId("kind-change")[0]).toHaveTextContent("Reception & Party: Puducherry → Chennai");
  });

  it("shows the Kinds read-only, with whom to ask, to anyone else", async () => {
    serve({ ...config, ...access(["manage_setup"]), "/api/ceremony-kinds": { body: kinds } });
    render(<App />);

    expect((await screen.findAllByTestId("kind"))[0]).toHaveTextContent("Bengaluru");
    expect(screen.getByText(/Only the Super Admin changes a Kind's default city/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Change the default city/ })).not.toBeInTheDocument();
  });
});
