import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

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

const row = { id: "h1", name: "Rao family, Mysuru", default_side: "bride", preferred_language: "kn", preferred_channel: "whatsapp", home_city: "Mysuru", guest_count: 3, sides: { bride: 2, groom: 1 }, warnings: [] };

describe("Households", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households"));

  it("lists each Household with its Guest count, Side mix, Channel and Language", async () => {
    serve({ "/api/households": { body: { households: [row], total: 1 } } });
    render(<App />);

    const item = await screen.findByTestId("household");
    expect(item).toHaveTextContent("Rao family, Mysuru");
    expect(item).toHaveTextContent("3 Guests · Bride's 2 · Groom's 1");
    expect(item).toHaveTextContent("Mysuru · WhatsApp · Kannada");
    expect(screen.getByText("1 Household")).toBeInTheDocument();
  });

  it("shows the Proposer each Household is accepted under (Spec 2.2)", async () => {
    serve({ "/api/households": { body: { households: [{ ...row, proposer: { id: "u1", name: "Nikhil Fakename" } }], total: 1 } } });
    render(<App />);

    expect(await screen.findByTestId("household-proposer")).toHaveTextContent("Proposer: Nikhil Fakename");
  });

  it("says why an add was refused, field by field, in plain words", async () => {
    serve({
      "/api/households": (init) =>
        init?.method === "POST"
          ? { status: 422, body: { error: "invalid_request", fields: { name: "required", "guests.1.name": "required" } } }
          : { body: { households: [], total: 0 } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Add a Household" }));
    await userEvent.type(screen.getByLabelText("Household name"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Save Household" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Household name is needed. Guest 2's name is needed.");
  });

  it("shows the no-permission message when the API refuses", async () => {
    serve({ "/api/households": { status: 403, body: { error: "forbidden" } } });
    render(<App />);
    expect(await screen.findByText(/You don't have permission/)).toBeInTheDocument();
  });

  it("offers Households on Home only to people holding Manage Households", async () => {
    window.history.replaceState(null, "", "/");
    serve({ "/api/auth/me": { body: { id: "u", name: "A", email: "a@x", role: "admin" } }, "/api/my-access": { body: { permissions: ["manage_households"] } } });
    const { unmount } = render(<App />);
    expect(await screen.findByRole("link", { name: "Households" })).toHaveAttribute("href", "/households");
    unmount();

    serve({ "/api/auth/me": { body: { id: "u", name: "C", email: "c@x", role: "coordinator" } }, "/api/my-access": { body: { permissions: ["view_day"] } } });
    render(<App />);
    expect(await screen.findByText("C")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Households" })).not.toBeInTheDocument();
  });

  it("takes a Home location from a pasted Maps link when adding a Household", async () => {
    const calls = serve({
      "/api/households": (init) =>
        init?.method === "POST" ? { status: 201, body: { id: "h9" } } : { body: { households: [], total: 0 } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Add a Household" }));
    await userEvent.type(screen.getByLabelText("Household name"), "Rao family");
    await userEvent.type(screen.getByLabelText("Home location"), "https://www.google.com/maps/@12.3051,76.6551,15z");
    await userEvent.click(screen.getByRole("button", { name: "Save Household" }));

    const post = await vi.waitFor(() => calls.find((c) => c.init?.method === "POST") ?? Promise.reject(new Error("no POST yet")));
    expect(JSON.parse(String(post?.init?.body)).home_location).toBe("https://www.google.com/maps/@12.3051,76.6551,15z");
  });

  it("asks for the long link or the coordinates when a short Maps link is pasted", async () => {
    serve({
      "/api/households": (init) =>
        init?.method === "POST"
          ? { status: 422, body: { error: "invalid_request", fields: { home_location: "maps_short_link" } } }
          : { body: { households: [], total: 0 } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Add a Household" }));
    await userEvent.type(screen.getByLabelText("Household name"), "Rao family");
    await userEvent.type(screen.getByLabelText("Home location"), "https://maps.app.goo.gl/x");
    await userEvent.click(screen.getByRole("button", { name: "Save Household" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Home location is a short link we can't read. Open it, then paste the long link from the address bar, or the coordinates (e.g. 12.9716, 77.5946).",
    );
  });
});

describe("A Household's Home location", () => {
  const household = {
    id: "h1", name: "Rao family, Mysuru", default_side: "bride", preferred_language: "kn", preferred_channel: null, home_city: "Mysuru",
    home_location: { lat: 12.3051, lng: 76.6551 }, guests: [], contacts: [], warnings: [],
  };
  beforeEach(() => window.history.replaceState(null, "", "/households/h1"));

  it("shows the pin as a link that opens Maps", async () => {
    serve({ "/api/households/h1": { body: household } });
    render(<App />);

    const link = await screen.findByRole("link", { name: /Open in Maps/ });
    expect(link).toHaveAttribute("href", "https://www.google.com/maps/search/?api=1&query=12.3051,76.6551");
    expect(screen.getByTestId("household-location")).toHaveTextContent("12.3051, 76.6551");
  });

  it("clears the Home location when its field is emptied", async () => {
    const calls = serve({
      "/api/households/h1": (init) => (init?.method === "PATCH" ? { body: { ...household, home_location: null } } : { body: household }),
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Household" }));
    expect(screen.getByLabelText("Home location")).toHaveValue("12.3051, 76.6551");
    await userEvent.clear(screen.getByLabelText("Home location"));
    await vi.waitFor(() => expect(screen.getByLabelText("Home location")).toHaveValue(""));
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    const patch = await vi.waitFor(() => calls.find((c) => c.init?.method === "PATCH") ?? Promise.reject(new Error("no PATCH yet")));
    expect(JSON.parse(String(patch?.init?.body)).home_location).toBeNull();
    expect(await screen.findByTestId("household-location")).toHaveTextContent("Not given");
  });
});

describe("Households by Invitation status", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households"));

  it("filters by every Invitation status, for people who may send", async () => {
    const calls = serve({ "/api/households": { body: { households: [], total: 0 } }, "/api/my-access": { body: { permissions: ["send_to_circle"] } } });
    render(<App />);

    const filter = await screen.findByLabelText("Invitation status");
    expect([...filter.querySelectorAll("option")].map((o) => o.textContent)).toEqual(["Any", "Not sent", "Some sent", "Queued", "Sent", "Delivered", "Bounced or complained"]);
    await userEvent.selectOptions(filter, "bounced");

    await vi.waitFor(() => expect(calls.some((c) => c.url.includes("invitation_status=bounced"))).toBe(true));
  });
});
